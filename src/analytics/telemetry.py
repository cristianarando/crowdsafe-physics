r"""Radial pressure and event-based evacuation statistics with censoring.

P_i = sum_j |f_ij^normal|/(2*pi*r_i), or
$P_i=\sum_j\|f_{ij}^{normal}\|/(2\pi r_i)$, has units N/m. The primary
metric includes social and elastic pair normal force, excludes friction,
and excludes walls. Boundary-inclusive pressure is exported separately.
The requested 1600 N/m indicator is not a validated asphyxiation threshold.
"""
from dataclasses import dataclass, field
import math
import numpy as np
from src.physics.geometry import neighbor_pairs


def radial_pressure(normal_load, radii, boundary_load=None):
    r"""Divide scalar inward loads by each body's circumference, returning (N,).

    Sum axis 1 of (N,N) magnitudes before dividing by 2*pi*r (meters).
    Opposite normal forces add instead of canceling. Optional (N,W) boundary
    magnitudes are included only when explicitly supplied by the caller.
    """
    load = np.sum(normal_load, axis=1)
    if boundary_load is not None:
        load = load + np.sum(boundary_load, axis=1)
    return load / (2.0 * np.pi * radii)


def rolling_flow(exit_times, time, window=2.0):
    r"""Count exits in (max(0,t-window),t] / observed window, in ped/s.

    This is a finite-window event rate: $Q=\Delta N/\Delta t$. The first
    window is shortened at t=0; rates are never divided by an unobserved time.
    """
    if time <= 0:
        return 0.0
    values = np.asarray(exit_times)
    start = max(0.0, time - window)
    return float(np.count_nonzero((values > start) & (values <= time)) / min(time, window))


def fruin_level_of_service(density_ped_m2: float) -> str:
    r"""Classify pedestrian density (ped/m²) on the Fruin (1971) LoS scale."""
    d = max(0.0, float(density_ped_m2)) if math.isfinite(density_ped_m2) else 0.0
    if d < 0.31:
        return "A"
    if d < 0.43:
        return "B"
    if d < 0.72:
        return "C"
    if d < 1.08:
        return "D"
    if d < 2.17:
        return "E"
    return "F"


def _first_quadrant_disk_rect_area(a: np.ndarray, b: np.ndarray, radius: float) -> np.ndarray:
    r"""Exact intersection area of ``[0, a] x [0, b]`` with disk ``x²+y² <= R²``.

    Supports arbitrary nonnegative arrays ``a, b`` via exact analytic integration
    of ``min(b, sqrt(R² - x²))`` over ``[0, min(a, R)]``.
    """
    a_c = np.clip(a, 0.0, radius)
    b_c = np.clip(b, 0.0, radius)
    r2 = radius * radius
    # x_flat is the portion [0, x_flat] where the circle lies above y = b_c.
    x_flat = np.minimum(a_c, np.sqrt(np.maximum(0.0, r2 - b_c * b_c)))
    flat_area = b_c * x_flat

    def antideriv(x: np.ndarray) -> np.ndarray:
        xc = np.clip(x, 0.0, radius)
        return 0.5 * (xc * np.sqrt(np.maximum(0.0, r2 - xc * xc)) + r2 * np.arcsin(np.clip(xc / radius, -1.0, 1.0)))

    curved_area = antideriv(a_c) - antideriv(x_flat)
    return np.maximum(0.0, flat_area + curved_area)


def _signed_quadrant_area(u: np.ndarray, v: np.ndarray, radius: float) -> np.ndarray:
    r"""Area of ``[0, u] x [0, v]`` (signed if u or v < 0) intersected with disk(R)."""
    sign = np.sign(u) * np.sign(v)
    return sign * _first_quadrant_disk_rect_area(np.abs(u), np.abs(v), radius)


def _circle_rectangle_area(px: np.ndarray, py: np.ndarray, w: float, h: float, radius: float) -> np.ndarray:
    r"""Exact intersection area of disk centered at ``(px, py)`` with ``[0, w] x [0, h]``.

    Handles interior, edge, corner (zero inclusion-exclusion error), and
    mid-exit agents outside ``[0, w] x [0, h]``.
    """
    x1, x2 = -px, w - px
    y1, y2 = -py, h - py
    return (
        _signed_quadrant_area(x2, y2, radius)
        - _signed_quadrant_area(x1, y2, radius)
        - _signed_quadrant_area(x2, y1, radius)
        + _signed_quadrant_area(x1, y1, radius)
    )


def local_crowd_densities(positions: np.ndarray, room_width: float, room_height: float,
                          kernel_radius: float = 1.0, *, spatial=None) -> np.ndarray:
    r"""Compute exact boundary-clipped kernel crowd density (ped/m²) around each agent.

    Uses a circular disk of radius ``kernel_radius`` centered on each agent,
    counting active agents (including self) inside the disk and dividing by
    the exact intersection area with ``[0, W] x [0, H]`` (bounded below to
    avoid singularities when an agent is mid-exit outside the room).
    Positions (N,2), room dimensions and radius are in meters. Set spatial
    to True or False to override automatic tree selection at N >= 256.
    """
    pos = np.asarray(positions, dtype=float)
    if len(pos) == 0:
        return np.zeros(0, dtype=float)
    r = max(float(kernel_radius), 1e-6)
    pairs = neighbor_pairs(pos, r, spatial)
    if pairs is None:
        diff = pos[:, None, :] - pos[None, :, :]
        dist_sq = np.sum(diff * diff, axis=2)
        counts = np.sum(dist_sq <= r * r, axis=1).astype(float)
    else:
        delta = pos[pairs[:, 0]] - pos[pairs[:, 1]]
        inside_disk = np.sum(delta * delta, axis=1) <= r * r
        # Each unordered pair contributes to both disks. Include self once.
        counts = 1 + np.bincount(pairs[inside_disk].ravel(), minlength=len(pos))
    full_area = math.pi * r * r
    area = _circle_rectangle_area(pos[:, 0], pos[:, 1], float(room_width), float(room_height), r)
    inside = (pos[:, 0] >= 0.0) & (pos[:, 0] <= room_width) & (pos[:, 1] >= 0.0) & (pos[:, 1] <= room_height)
    floor_area = np.where(inside, 0.25 * full_area, 0.1 * full_area)
    area = np.maximum(area, floor_area)
    return counts / area


@dataclass
class Telemetry:
    r"""Accumulate every-step pressure and exact interpolated exit events.

    mean_pressure = integral(sum_i P_i dt)/integral(N_active dt), an
    agent-time weighted mean. Exited pedestrians are excluded thereafter.
    Exposure is reported in agent-seconds, not as a medical risk probability.
    """
    initial_count: int
    threshold: float = 1600.0
    total_exit_width: float = 1.0
    exit_times: list = field(default_factory=list)
    peak_pressure: float = 0.0
    peak_boundary_inclusive_pressure: float = 0.0
    pressure_integral: float = 0.0
    active_agent_time: float = 0.0
    exposure_agent_seconds: float = 0.0
    peak_local_density: float = 0.0
    clamp_count: int = 0
    max_overlap: float = 0.0
    rows: list = field(default_factory=list)

    def observe(self, pressure, boundary_pressure, overlap, dt, clamp_count):
        r"""Integrate pressure with a left rectangle rule each physics step.

        P (N/m) times dt (s), summed over bodies, gives the numerator of the
        agent-time mean. Empty arrays are legal after complete evacuation.
        """
        self.peak_pressure = max(self.peak_pressure, float(np.max(pressure, initial=0)))
        self.peak_boundary_inclusive_pressure = max(self.peak_boundary_inclusive_pressure,
                                                  float(np.max(boundary_pressure, initial=0)))
        self.pressure_integral += float(pressure.sum()) * dt
        self.active_agent_time += len(pressure) * dt
        self.exposure_agent_seconds += int(np.count_nonzero(pressure > self.threshold)) * dt
        self.clamp_count += clamp_count
        self.max_overlap = max(self.max_overlap, float(np.max(overlap, initial=0)))

    def sample(self, time, pressure, active, arch_active, peak_density=0.0):
        r"""Record a decimated time series; event counts remain timestep-exact.

        The surviving fraction is active/N_initial, a dimensionless empirical
        evacuation curve. Flow is in pedestrians/s, specific flow in
        ped/(m·s), density in ped/m², and pressures in N/m.
        """
        density = max(0.0, float(peak_density)) if math.isfinite(peak_density) else 0.0
        self.peak_local_density = max(self.peak_local_density, density)
        flow = rolling_flow(self.exit_times, time)
        width = max(float(self.total_exit_width), 1e-12)
        self.rows.append(dict(time=float(time), remaining=int(active), evacuated=len(self.exit_times),
                              mean_pressure=float(np.mean(pressure)) if len(pressure) else 0.0,
                              peak_pressure=float(np.max(pressure, initial=0)),
                              flow_rate=flow, specific_flow_rate=float(flow / width),
                              peak_density=density, arch_active=bool(arch_active)))

    def summary(self, time):
        r"""Return finite JSON metrics; unobserved T50/T90/T95 and completion are null.

        T50/T90/T95 are the ceil(q*N)-th ordered exits. Average flow is
        N_exit/t_end; specific flow divides by total exit width. Restricted
        mean evacuation time integrates the survival curve using min(T_i,t_end);
        censored bodies contribute t_end without fake exits.
        """
        ordered = sorted(self.exit_times)
        r50 = math.ceil(0.50 * self.initial_count)
        r90 = math.ceil(0.90 * self.initial_count)
        r95 = math.ceil(0.95 * self.initial_count)
        restricted = (sum(ordered) + (self.initial_count - len(ordered)) * time) / self.initial_count
        mean_flow = len(ordered) / max(time, 1e-12)
        width = max(float(self.total_exit_width), 1e-12)
        return dict(n_agents=self.initial_count, evacuated=len(ordered), observed_time=float(time),
                    t50=float(ordered[r50-1]) if len(ordered) >= r50 else None,
                    t90=float(ordered[r90-1]) if len(ordered) >= r90 else None,
                    t95=float(ordered[r95-1]) if len(ordered) >= r95 else None,
                    total_evacuation_time=float(ordered[-1]) if len(ordered) == self.initial_count else None,
                    censored=len(ordered) < self.initial_count, restricted_mean_evacuation_time=restricted,
                    peak_pressure=self.peak_pressure,
                    mean_pressure=self.pressure_integral / max(self.active_agent_time, 1e-12),
                    peak_boundary_inclusive_pressure=self.peak_boundary_inclusive_pressure,
                    exposure_agent_seconds=self.exposure_agent_seconds,
                    mean_flow_rate=mean_flow,
                    total_exit_width=float(self.total_exit_width),
                    specific_flow_rate=float(mean_flow / width),
                    peak_density=float(self.peak_local_density),
                    fruin_los=fruin_level_of_service(self.peak_local_density),
                    velocity_clamp_count=self.clamp_count, max_pair_overlap=self.max_overlap)
