r"""Reproducible simulation lifecycle, crossing events and portable artifacts.

This module connects F=m*a to evacuation measurement. Bodies are removed only
when their rear edge clears the exit plane: x_center=W+r. Event time is
linearly interpolated across the last numerical step, not rounded to a frame.
Initial placement is independent of pillar design to support paired trials.
"""
from dataclasses import dataclass, replace
import csv
import json
import uuid
from pathlib import Path
import numpy as np
from src.config import SimulationConfig
from src.physics.geometry import segment_distances, wall_segments
from src.physics.forces import total_forces
from src.physics.integrator import semi_implicit_euler, velocity_verlet
from src.analytics.telemetry import Telemetry, radial_pressure, local_crowd_densities
from src.analytics.arch_detector import ArchTracker, detect_arch


def _valid_zone_lattice(room, physics, bounds=None):
    r"""Build separated lattice points inside ``bounds``=(x,y,w,h) or legacy region."""
    maximum = physics.radius + physics.radius_spread
    spacing = 2 * maximum + 0.09
    if bounds is not None:
        x, y, w, h = bounds
        xs = np.arange(x + maximum + 0.03, x + w - maximum - 0.03, spacing)
        ys = np.arange(y + maximum + 0.03, y + h - maximum - 0.03, spacing)
    elif room.spawn is not None:
        x, y, w, h = room.spawn
        xs = np.arange(x + maximum + 0.03, x + w - maximum - 0.03, spacing)
        ys = np.arange(y + maximum + 0.03, y + h - maximum - 0.03, spacing)
    else:
        xs = np.arange(maximum + 0.15, room.width - 3.1, spacing)
        ys = np.arange(maximum + 0.15, room.height - maximum - 0.1, spacing)
    if not len(xs) or not len(ys):
        return np.zeros((0, 2), dtype=float)
    lattice = np.array([(px, py) for px in xs for py in ys], dtype=float)
    if bounds is not None or room.spawn is not None or room.pillars or room.interior_segments:
        distance, _, _ = segment_distances(lattice, wall_segments(room))
        valid = (distance >= maximum + 0.03).all(axis=1)
        for pillar in room.pillars:
            valid &= np.linalg.norm(lattice - [pillar.x, pillar.y], axis=1) >= pillar.radius + maximum + 0.03
        lattice = lattice[valid]
    return lattice


def _valid_spawn_lattice(room, physics):
    r"""Build separated lattice points matching ``initial_state`` constraints."""
    if room.spawn_zones:
        parts = [_valid_zone_lattice(room, physics, (z.x, z.y, z.width, z.height)) for z in room.spawn_zones]
        nonempty = [p for p in parts if len(p)]
        return np.vstack(nonempty) if nonempty else np.zeros((0, 2), dtype=float)
    return _valid_zone_lattice(room, physics)


def compute_initial_capacity(room, physics) -> int:
    r"""Return exact maximum number of agents fitting the initial lattice."""
    return int(len(_valid_spawn_lattice(room, physics)))


def _allocate_zone_counts(zones, total_n: int) -> list[int]:
    r"""Distribute ``total_n`` occupants across SpawnZones respecting fixed counts."""
    counts: list[int | None] = [z.count for z in zones]
    fixed_total = sum(c for c in counts if c is not None)
    free_indices = [i for i, c in enumerate(counts) if c is None]
    if not free_indices or fixed_total > total_n:
        if fixed_total != total_n:
            # Scale fixed counts proportionally when they disagree with total_n
            if fixed_total <= 0:
                return [total_n // len(zones) + (1 if i < total_n % len(zones) else 0) for i in range(len(zones))]
            fixed_indices = [i for i, c in enumerate(counts) if c is not None]
            scaled = [total_n * (counts[i] or 0) / fixed_total for i in fixed_indices]
            floors = [int(s) for s in scaled]
            rem = total_n - sum(floors)
            order = sorted(range(len(fixed_indices)), key=lambda k: scaled[k] - floors[k], reverse=True)
            for k in order[:rem]:
                floors[k] += 1
            out = [0] * len(zones)
            for idx, val in zip(fixed_indices, floors):
                out[idx] = val
            return out
        return [c or 0 for c in counts]
    remaining = max(0, total_n - fixed_total)
    weights = np.array([zones[i].weight * zones[i].width * zones[i].height for i in free_indices], dtype=float)
    weights /= max(float(weights.sum()), 1e-12)
    raw = remaining * weights
    floors = [int(v) for v in raw]
    rem = remaining - sum(floors)
    order = sorted(range(len(free_indices)), key=lambda k: raw[k] - floors[k], reverse=True)
    for k in order[:rem]:
        floors[k] += 1
    out = [c or 0 for c in counts]
    for idx, val in zip(free_indices, floors):
        out[idx] = val
    return out


def _sample_poisson_zone(rng, bounds, radii_slice, walls, pillars, existing_pos, existing_rad):
    r"""Blue-noise dart-throwing placement with adaptive clearance relaxation."""
    x, y, w, h = bounds
    placed: list[np.ndarray] = []
    placed_r: list[float] = []
    gaps = (0.18, 0.10, 0.05, 0.02, 0.005)
    for i, r in enumerate(radii_slice):
        lo_x, hi_x = x + r + 0.03, x + w - r - 0.03
        lo_y, hi_y = y + r + 0.03, y + h - r - 0.03
        if lo_x >= hi_x or lo_y >= hi_y:
            return None
        found = None
        for gap in gaps:
            for _ in range(90):
                cand = np.array([rng.uniform(lo_x, hi_x), rng.uniform(lo_y, hi_y)], dtype=float)
                if len(walls):
                    d_wall, _, _ = segment_distances(cand[None, :], walls)
                    if np.any(d_wall < r + 0.03):
                        continue
                if any(np.hypot(cand[0] - pl.x, cand[1] - pl.y) < pl.radius + r + 0.03 for pl in pillars):
                    continue
                if existing_pos:
                    ex = np.asarray(existing_pos)
                    er = np.asarray(existing_rad)
                    if np.any(np.linalg.norm(ex - cand, axis=1) < er + r + gap):
                        continue
                if placed:
                    pl_arr = np.asarray(placed)
                    pr_arr = np.asarray(placed_r)
                    if np.any(np.linalg.norm(pl_arr - cand, axis=1) < pr_arr + r + gap):
                        continue
                found = cand
                break
            if found is not None:
                break
        if found is None:
            return None
        placed.append(found)
        placed_r.append(float(r))
    return np.asarray(placed, dtype=float) if placed else np.zeros((0, 2), dtype=float)


def initial_state(config: SimulationConfig):
    r"""Sample initial positions (lattice or blue-noise Poisson across spawn zones)."""
    rng = np.random.default_rng(config.seed)
    p, room = config.physics, config.room
    maximum = p.radius + p.radius_spread
    walls = wall_segments(room)

    if not room.spawn_zones and room.spawn_distribution == "lattice":
        lattice = _valid_zone_lattice(room, p)
        if len(lattice) < config.n_agents:
            raise ValueError(f"Upstream lattice holds {len(lattice)} agents; reduce crowd size or enlarge the room.")
        chosen = rng.permutation(len(lattice))[:config.n_agents]
        positions = lattice[chosen] + rng.uniform(-0.025, 0.025, (config.n_agents, 2))
        radii = rng.uniform(p.radius - p.radius_spread, maximum, config.n_agents)
    else:
        radii = rng.uniform(p.radius - p.radius_spread, maximum, config.n_agents)
        if room.spawn_zones:
            zone_bounds = [(z.x, z.y, z.width, z.height) for z in room.spawn_zones]
            zone_counts = _allocate_zone_counts(room.spawn_zones, config.n_agents)
        elif room.spawn is not None:
            zone_bounds = [tuple(room.spawn)]
            zone_counts = [config.n_agents]
        else:
            zone_bounds = [(0.0, 0.0, max(0.5, room.width - 3.0), room.height)]
            zone_counts = [config.n_agents]

        all_pos: list[np.ndarray] = []
        all_rad: list[float] = []
        cursor = 0
        for bounds, count in zip(zone_bounds, zone_counts):
            if count <= 0:
                continue
            r_slice = radii[cursor:cursor + count]
            cursor += count
            pts = None
            if room.spawn_distribution == "poisson":
                pts = _sample_poisson_zone(rng, bounds, r_slice, walls, room.pillars, all_pos, all_rad)
            if pts is None:
                lattice = _valid_zone_lattice(room, p, bounds)
                if all_pos and len(lattice):
                    ex = np.asarray(all_pos)
                    er = np.asarray(all_rad)
                    d_ex = np.linalg.norm(lattice[:, None, :] - ex[None, :, :], axis=2)
                    min_sep = maximum + er[None, :] + 0.04
                    lattice = lattice[np.all(d_ex >= min_sep, axis=1)]
                if len(lattice) < count:
                    raise ValueError(f"Spawn zone holds {len(lattice)} agents (requested {count}); enlarge zone or reduce crowd.")
                chosen = rng.permutation(len(lattice))[:count]
                pts = lattice[chosen] + rng.uniform(-0.015, 0.015, (count, 2))
            for pt_i, r_i in zip(pts, r_slice):
                all_pos.append(pt_i)
                all_rad.append(float(r_i))
        positions = np.asarray(all_pos, dtype=float)

    if len(positions) > 1:
        pair_dist = np.linalg.norm(positions[:, None, :] - positions[None, :, :], axis=2)
        np.fill_diagonal(pair_dist, np.inf)
        if np.any(pair_dist < radii[:, None] + radii[None, :]):
            raise ValueError("Initial bodies overlap; separate overlapping spawn zones or reduce crowd size.")
    distance, _, _ = segment_distances(positions, walls)
    if np.any(distance < radii[:, None]):
        raise ValueError("An initial body intersects a wall; revise geometry or seed.")
    for pillar in room.pillars:
        if np.any(np.linalg.norm(positions - [pillar.x, pillar.y], axis=1) < radii + pillar.radius):
            raise ValueError("An initial body intersects a pillar; preserve the upstream design clearance.")
    return positions, np.zeros_like(positions), radii


@dataclass
class SimulationResult:
    r"""Serializable summary, sampled trajectory and peak-pressure snapshot."""
    config: dict
    metrics: dict
    telemetry: list
    exit_times: list
    frames: list
    snapshot: dict

    def save(self, directory, name):
        r"""Write strict JSON plus a CSV time series under an explicit stem.

        allow_nan=False rejects nonfinite scientific output. CSV uses one
        sampled time per row; JSON also preserves configuration and trajectories.
        """
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        payload = dict(config=self.config, metrics=self.metrics, telemetry=self.telemetry,
                       exit_times=self.exit_times, frames=self.frames, snapshot=self.snapshot)
        (directory / f"{name}.json").write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        with (directory / f"{name}.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(self.telemetry[0]))
            writer.writeheader()
            writer.writerows(self.telemetry)


class Simulation:
    r"""Stateful engine shared by offline experiments and the web visualizer.

    active IDs retain stable identity despite deleting exited array rows.
    Each step computes left-end forces/pressure, advances motion, then detects
    complete-body crossing through the real opening. No exit timer is guessed.
    """
    def __init__(self, config: SimulationConfig, record=True):
        r"""Create deterministic SI arrays, telemetry and graph-duration state."""
        self.config, self.record = config, record
        self.positions, self.velocities, self.radii = initial_state(config)
        self.ids = np.arange(config.n_agents)
        self.run_id = uuid.uuid4().hex
        population_rng = np.random.default_rng(np.random.SeedSequence([config.seed, 991]))
        self.speed_factors = population_rng.uniform(1-config.speed_spread, 1+config.speed_spread, config.n_agents)
        self.start_times = population_rng.uniform(0, config.pre_movement_max, config.n_agents)
        self.time = 0.0
        total_exit_width = sum(e.width for e in config.room.openings)
        self.telemetry = Telemetry(config.n_agents, config.physics.risk_threshold, total_exit_width=total_exit_width)
        self.arch = ArchTracker()
        self.last_arch_active = False
        self.last_arch_members = []
        self.exit_counts = [0] * len(config.room.openings)
        # Virtual measurement gates (segment intersections) & ROI areas (Fundamental Diagram)
        self.gate_crossings: list[list[float]] = [[] for _ in config.room.measurement_lines]
        self.gate_signed_crossings: list[list[tuple[float, int]]] = [[] for _ in config.room.measurement_lines]
        self.gate_lengths = [float(np.hypot(ml.x2 - ml.x1, ml.y2 - ml.y1)) for ml in config.room.measurement_lines]
        if config.room.measurement_areas:
            self.survey_areas = [
                (ma.label or f"A{i+1}", float(ma.x), float(ma.y), float(ma.width), float(ma.height))
                for i, ma in enumerate(config.room.measurement_areas)
            ]
        else:
            e0 = config.room.openings[0]
            rw, rh = config.room.width, config.room.height
            box = 2.4
            if e0.side == "right":
                ax, ay, aw, ah = max(0.0, rw - box), max(0.0, min(rh - box, e0.center - box / 2)), min(box, rw), min(box, rh)
            elif e0.side == "left":
                ax, ay, aw, ah = 0.0, max(0.0, min(rh - box, e0.center - box / 2)), min(box, rw), min(box, rh)
            elif e0.side == "top":
                ax, ay, aw, ah = max(0.0, min(rw - box, e0.center - box / 2)), max(0.0, rh - box), min(box, rw), min(box, rh)
            else:
                ax, ay, aw, ah = max(0.0, min(rw - box, e0.center - box / 2)), 0.0, min(box, rw), min(box, rh)
            self.survey_areas = [("AutoROI", ax, ay, aw, ah)]
        self.last_area_stats: list[dict] = []
        self.fd_samples: list[dict] = []
        self.frames, self.snapshot = [], {}
        self.next_sample = 0.0
        self.peak_snapshot_pressure = -1.0
        self.done = False
        self.router = None
        self.route_time = -1
        self.route_directions = None
        self.exit_routers=[]
        self.exit_assignments=np.zeros(config.n_agents,dtype=int)
        self.group_force=np.zeros_like(self.positions)
        if config.room.exits or config.room.interior_segments or config.congestion_weight or config.cohesion:
            from src.physics.routing import Router
            self.router = Router(config.room, config.physics.radius+config.physics.radius_spread+.02)
            if any(self.router.waypoint(p) is None for p in self.positions):
                raise ValueError('Spawn contains agents without a clearance-safe route to an exit (routing grid: 0.25 m).')
            if config.congestion_weight and len(config.room.openings)>1:
                self.exit_routers=[Router(replace(config.room,exits=(e,)),config.physics.radius+config.physics.radius_spread+.02) for e in config.room.openings]

    def forces(self, positions, velocities):
        r"""Evaluate Newtons for the current active radii and fixed environment."""
        if self.router is not None and (self.route_directions is None or self.time-self.route_time >= .15):
            self.route_directions = self.router.directions(positions)
            if self.exit_routers:
                queues=[]
                for opening in self.config.room.openings:
                    axis=0 if opening.side in ('left','right') else 1
                    boundary=(self.config.room.width if axis==0 else self.config.room.height) if opening.side in ('right','top') else 0
                    near=(abs(positions[:,axis]-boundary)<2)&(abs(positions[:,1-axis]-opening.center)<opening.width/2+1)
                    queues.append(int(near.sum())/opening.width)
                for i,p in enumerate(positions):
                    scores=[router.cost(p)+self.config.congestion_weight*queue for router,queue in zip(self.exit_routers,queues)]
                    choice=int(np.argmin(scores))
                    # Small hysteresis reduces rapid switching between exits.
                    old=self.exit_assignments[i]
                    if scores[old]<=scores[choice]+.5:
                        choice=old
                    target=self.exit_routers[choice].waypoint(p)
                    if target is not None:
                        delta=target-p
                        self.route_directions[i]=delta/max(np.linalg.norm(delta),1e-12)
                        self.exit_assignments[i]=choice
            self.group_force=np.zeros_like(positions)
            if self.config.cohesion and self.config.group_size>1:
                groups=self.ids//self.config.group_size
                for group in np.unique(groups):
                    members=np.flatnonzero(groups==group)
                    center=positions[members].mean(axis=0)
                    for i in members:
                        delta=center-positions[i];length=np.linalg.norm(delta)
                        if length>.8 and self.router.visible(positions[i],center):
                            self.group_force[i]=delta/length*min(160,self.config.cohesion*(length-.8))
            self.route_time = self.time
        physics=self.config.physics if self.config.movement_model=='hfv' else replace(self.config.physics,k=0,kappa=0)
        result = total_forces(
            positions, velocities, self.radii, self.config.room, physics,
            self.config.desired_speed * self.speed_factors * (self.time >= self.start_times),
            self.route_directions, spatial=self.config.spatial,
        )
        result.total+=self.group_force*(self.time>=self.start_times)[:,None]
        return result

    def densities(self):
        """Return local density (ped/m²) for each active agent, shape (N,)."""
        room = self.config.room
        return local_crowd_densities(self.positions, room.width, room.height, spatial=self.config.spatial)

    def frame(self, pressure):
        r"""Return a JSON-ready sampled state with SI positions and N/m colors."""
        return dict(time=float(self.time), run_id=self.run_id, model_revision='population-grid-v3', ids=self.ids.tolist(), positions=self.positions.tolist(),
                    radii=self.radii.tolist(), pressure=pressure.tolist())

    def step(self):
        r"""Advance one bounded timestep and update pressure/event observables.

        Exit interpolation uses alpha=(W+r-x_old)/(x_new-x_old), unitless,
        and t_exit=t_old+alpha*dt. The interpolated y must lie in the opening.
        Arch duration is estimated only at recording times, unlike pressure
        maxima and crossing events, which are evaluated every physics step.
        """
        if self.done:
            return
        c = self.config
        dt = min(c.dt, c.duration - self.time)
        force = self.forces(self.positions, self.velocities)
        pressure = radial_pressure(force.pair_normal, self.radii)
        inclusive = radial_pressure(force.pair_normal, self.radii, force.boundary_normal)
        if self.time + 1e-10 >= self.next_sample:
            active, members, edges = detect_arch(self.positions, self.velocities, self.radii,
                                                 force.compression, c.room)
            self.last_arch_active = bool(active)
            self.last_arch_members = [int(self.ids[m]) for m in members] if members else []
            self.arch.update(self.time, active)
            densities = self.densities()
            peak_density = float(np.max(densities, initial=0.0))
            self.telemetry.sample(self.time, pressure, len(self.ids), active, peak_density=peak_density)
            self._sample_areas(pressure)
            if self.record:
                self.frames.append(self.frame(pressure))
            self.next_sample += c.sample_interval
        if self.record and float(np.max(pressure, initial=0)) > self.peak_snapshot_pressure:
            self.peak_snapshot_pressure = float(np.max(pressure, initial=0))
            self.snapshot = self.frame(pressure)
            edges = np.argwhere(np.triu(force.compression >= 100, 1))
            self.snapshot["edges"] = edges.tolist()
            self.snapshot["edge_loads"] = [float(force.compression[i, j]) for i, j in edges]
        if c.method == "euler":
            position, velocity, clamped = semi_implicit_euler(self.positions, self.velocities,
                                                            force.total, c.physics.mass, dt, c.physics.max_speed)
        else:
            position, velocity, clamped = velocity_verlet(self.positions, self.velocities,
                                                         lambda x, v: self.forces(x, v).total,
                                                         c.physics.mass, dt, c.physics.max_speed,
                                                         initial_force=force.total)
        if not np.isfinite(position).all() or not np.isfinite(velocity).all():
            raise FloatingPointError("Nonfinite trajectory; decrease the timestep.")
        self.telemetry.observe(pressure, inclusive, force.overlap, dt, clamped)
        if len(c.room.measurement_lines) and len(self.positions):
            self._observe_gates(self.positions, position, dt)
        crossed = np.zeros(len(self.ids), dtype=bool)
        for opening_idx, opening in enumerate(c.room.openings):
            axis = 0 if opening.side in ('left', 'right') else 1
            sign = 1 if opening.side in ('right', 'top') else -1
            boundary = (c.room.width if axis == 0 else c.room.height) if sign == 1 else 0
            plane = sign*boundary+self.radii
            old, new = sign*self.positions[:,axis], sign*position[:,axis]
            indices = np.flatnonzero((old < plane) & (new >= plane) & ~crossed)
            if len(indices):
                fraction = (plane[indices]-old[indices])/(new[indices]-old[indices])
                lateral = self.positions[indices,1-axis]+fraction*(position[indices,1-axis]-self.positions[indices,1-axis])
                valid = abs(lateral-opening.center) <= opening.width/2
                crossed[indices[valid]] = True
                self.exit_counts[opening_idx] += int(np.count_nonzero(valid))
                self.telemetry.exit_times.extend((self.time+dt*fraction[valid]).tolist())
        keep = ~crossed
        self.positions, self.velocities = position[keep], velocity[keep]
        self.radii, self.ids = self.radii[keep], self.ids[keep]
        self.speed_factors, self.start_times = self.speed_factors[keep], self.start_times[keep]
        self.exit_assignments,self.group_force=self.exit_assignments[keep],self.group_force[keep]
        if self.route_directions is not None:
            self.route_directions = self.route_directions[keep]
        self.time += dt
        self.done = len(self.ids) == 0 or self.time >= c.duration - 1e-10
        if self.done:
            # Evaluate final state honestly (censored runs may still hold an active arch).
            final = self.forces(self.positions, self.velocities)
            final_pressure = radial_pressure(final.pair_normal, self.radii)
            final_densities = self.densities()
            if len(self.ids) >= 2:
                final_active, final_members, _ = detect_arch(
                    self.positions, self.velocities, self.radii, final.compression, c.room
                )
                self.last_arch_active = bool(final_active)
                self.last_arch_members = [int(self.ids[m]) for m in final_members] if final_members else []
            else:
                final_active = False
                self.last_arch_active = False
                self.last_arch_members = []
            self.arch.update(self.time, final_active)
            self.telemetry.sample(self.time, final_pressure, len(self.ids), final_active,
                                  peak_density=float(np.max(final_densities, initial=0.0)))
            if self.record:
                self.frames.append(self.frame(final_pressure))

    def _observe_gates(self, old_pos, new_pos, dt):
        """Record exact interpolated crossing times across virtual measurement lines."""
        for g_idx, ml in enumerate(self.config.room.measurement_lines):
            cx, cy = ml.x1, ml.y1
            dx, dy = ml.x2 - ml.x1, ml.y2 - ml.y1
            vx = new_pos[:, 0] - old_pos[:, 0]
            vy = new_pos[:, 1] - old_pos[:, 1]
            denom = vx * dy - vy * dx
            valid_d = np.abs(denom) > 1e-12
            if not np.any(valid_d):
                continue
            rx = cx - old_pos[:, 0]
            ry = cy - old_pos[:, 1]
            t = np.where(valid_d, (rx * dy - ry * dx) / np.where(valid_d, denom, 1.0), -1.0)
            u = np.where(valid_d, (rx * vy - ry * vx) / np.where(valid_d, denom, 1.0), -1.0)
            hits = np.flatnonzero(valid_d & (t >= 0.0) & (t < 1.0) & (u >= 0.0) & (u <= 1.0))
            if len(hits):
                times_hit = (self.time + dt * t[hits]).tolist()
                signs_hit = [1 if float(d) > 0 else -1 for d in denom[hits]]
                self.gate_crossings[g_idx].extend(times_hit)
                self.gate_signed_crossings[g_idx].extend(zip(times_hit, signs_hit))

    def _sample_areas(self, pressure):
        """Measure macroscopic density, mean speed, and specific flow in ROI boxes."""
        stats = []
        pos = self.positions
        vel = self.velocities
        speeds = np.linalg.norm(vel, axis=1) if len(vel) else np.zeros(0)
        for label, ax, ay, aw, ah in self.survey_areas:
            area = max(aw * ah, 1e-9)
            if len(pos):
                inside = (pos[:, 0] >= ax) & (pos[:, 0] <= ax + aw) & (pos[:, 1] >= ay) & (pos[:, 1] <= ay + ah)
                cnt = int(np.count_nonzero(inside))
            else:
                inside = np.zeros(0, dtype=bool)
                cnt = 0
            rho = cnt / area
            mean_v = float(np.mean(speeds[inside])) if cnt > 0 else 0.0
            mean_p = float(np.mean(pressure[inside])) if cnt > 0 else 0.0
            j_s = float(rho * mean_v)
            stats.append(dict(label=label, x=ax, y=ay, width=aw, height=ah,
                              count=cnt, density=rho, mean_speed=mean_v,
                              specific_flow=j_s, mean_pressure=mean_p))
        self.last_area_stats = stats
        if stats and stats[0]["count"] > 0:
            s0 = stats[0]
            self.fd_samples.append(dict(time=float(self.time), density=float(s0["density"]),
                                        speed=float(s0["mean_speed"]), flow=float(s0["specific_flow"])))
            if len(self.fd_samples) > 400:
                self.fd_samples = self.fd_samples[-400:]

    def gate_metrics(self, window=2.0):
        """Return live counts, rolling flow (ped/s), and specific flow (ped/(m·s))."""
        from src.analytics.telemetry import rolling_flow
        out = []
        for idx, ml in enumerate(self.config.room.measurement_lines):
            times = self.gate_crossings[idx]
            net_count = sum(sign for _, sign in self.gate_signed_crossings[idx])
            length = max(self.gate_lengths[idx], 1e-6)
            flow = rolling_flow(times, self.time, window=window)
            out.append(dict(label=ml.label or f"G{idx+1}", x1=ml.x1, y1=ml.y1, x2=ml.x2, y2=ml.y2,
                            length=length, count=len(times), net_count=int(net_count),
                            flow=flow, specific_flow=flow / length))
        return out

    def result(self):
        r"""Collect current measurements and explicitly describe arch heuristics."""
        metrics = self.telemetry.summary(self.time)
        metrics.update(arch_duration=self.arch.duration, longest_arch=self.arch.longest,
                       arch_episodes=self.arch.episodes, exit_counts=list(self.exit_counts),
                       gate_summary=self.gate_metrics(), area_summary=list(self.last_area_stats),
                       fd_samples=list(self.fd_samples[-200:]))
        return SimulationResult(self.config.to_dict(), metrics, self.telemetry.rows,
                                sorted(self.telemetry.exit_times), self.frames, self.snapshot)


def simulate(config: SimulationConfig, record=True):
    r"""Run until every body exits or the observation horizon is reached.

    A horizon stops observation, not physical time to evacuation. The summary
    represents unfinished evacuation by null completion time and censored=True.
    """
    engine = Simulation(config, record=record)
    while not engine.done:
        engine.step()
    return engine.result()
