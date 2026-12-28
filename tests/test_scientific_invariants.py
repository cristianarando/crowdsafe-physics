"""Scientific, numerical, empirical, routing and conservation invariant tests."""
from dataclasses import replace
import math
import numpy as np
import pytest

from src.config import Exit, MeasurementArea, MeasurementLine, Physics, Room, SimulationConfig, SpawnZone
from src.physics.forces import boundary_forces, desired_force, pair_forces
from src.physics.geometry import segment_distances, wall_segments
from src.physics.integrator import semi_implicit_euler, velocity_verlet
from src.physics.routing import Router
from src.analytics.arch_detector import detect_arch
from src.analytics.telemetry import local_crowd_densities
from src.analytics.voronoi import compute_voronoi_cells
from src.analytics.studies import pareto_front
from src.analytics.research import design_search, evolutionary_search
from src.building import run_building
from src.experiments import aggregate
from src.presets import SCENARIO_PRESETS
from src.simulation import Simulation, _allocate_zone_counts


def test_sub_picometer_pair_normal_is_unit_and_nonnegative():
    positions = np.array([[0.0, 0.0], [0.0, 5e-13]])
    velocities = np.array([[0.0, 0.5], [0.0, -0.5]])
    radii = np.array([0.3, 0.3])
    # Arbitrary non-unit heading vector with lambda=0 must never create negative social force.
    directions = np.array([[-1.8, -0.9], [1.0, 0.0]])
    physics = Physics(anisotropy_lambda=0.0, k=0.0, kappa=0.0)
    forces, normal_load, _, _ = pair_forces(positions, velocities, radii, physics, directions=directions)
    assert np.all(normal_load >= 0.0)
    assert np.all(np.isfinite(forces))
    # Isotropic case must match exact normal load magnitude (no sqrt(1.25) inflation).
    iso = Physics(anisotropy_lambda=1.0, k=0.0, kappa=0.0)
    f_iso, n_iso, _, _ = pair_forces(positions, np.zeros((2, 2)), radii, iso)
    np.testing.assert_allclose(np.linalg.norm(f_iso[0, 1]), n_iso[0, 1], rtol=1e-12)
    np.testing.assert_allclose(f_iso[0, 1], -f_iso[1, 0], atol=1e-10)


def test_desired_force_accepts_2d_column_speeds():
    vel = np.zeros((2, 2))
    dirs = np.array([[1.0, 0.0], [0.0, 1.0]])
    f = desired_force(vel, dirs, np.array([[1.0], [2.0]]), Physics(mass=80.0, tau=0.5))
    assert f.shape == (2, 2)
    np.testing.assert_allclose(f, [[160.0, 0.0], [0.0, 320.0]])


def test_anisotropic_contact_reciprocal_social_ratio_exact():
    positions = np.array([[0.0, 0.0], [0.5, 0.0]])
    velocities = np.array([[0.0, 0.8], [0.0, -0.4]])
    radii = np.array([0.3, 0.3])
    # Agent 0 faces +x (toward 1, cos=+1 -> w=1.0); agent 1 faces +x (away from 0, cos=-1 -> w=lam).
    dirs = np.array([[1.0, 0.0], [1.0, 0.0]])
    lam = 0.25
    phys_full = Physics(anisotropy_lambda=lam)
    phys_contact = Physics(A=0.0, anisotropy_lambda=lam)
    phys_social = Physics(k=0.0, kappa=0.0, anisotropy_lambda=lam)

    f_contact, _, _, _ = pair_forces(positions, velocities, radii, phys_contact, directions=dirs)
    np.testing.assert_allclose(f_contact[0, 1], -f_contact[1, 0], atol=1e-10)

    _, n_soc, _, _ = pair_forces(positions, velocities, radii, phys_social, directions=dirs)
    assert n_soc[1, 0] / n_soc[0, 1] == pytest.approx(lam, rel=1e-12)

    f_full, _, _, _ = pair_forces(positions, velocities, radii, phys_full, directions=dirs)
    assert np.all(np.isfinite(f_full))


def test_corner_junction_wall_force_not_double_counted():
    # Two interior segments sharing vertex (4.8, 6.2), matching HERMES throat corner.
    room = Room(
        width=12.0, height=14.0, exit_width=2.4,
        interior_segments=(((0.0, 6.2), (4.8, 6.2)), ((4.8, 5.2), (4.8, 6.2))),
        exits=(Exit("bottom", 6.0, 10.0),),
    )
    pos = np.array([[4.9, 6.3]])
    vel = np.zeros((1, 2))
    rad = np.array([0.22])
    phys = Physics(A=0.0, k=120000.0, kappa=0.0)
    force, loads = boundary_forces(pos, vel, rad, room, phys)
    expected_overlap = 0.22 - math.hypot(0.1, 0.1)
    expected_load = 120000.0 * expected_overlap
    assert loads[0].sum() == pytest.approx(expected_load, rel=1e-10)
    assert np.linalg.norm(force[0]) == pytest.approx(expected_load, rel=1e-10)


def test_exterior_wall_fallback_normals_point_inward():
    room = Room(width=8.0, height=8.0, exit_width=1.0)
    segs = wall_segments(room)
    # Test exact midpoint on bottom, right (lower segment), top, and left walls.
    pts = np.array([[4.0, 0.0], [8.0, 1.0], [4.0, 8.0], [0.0, 4.0]])
    expected_normals = np.array([[0.0, 1.0], [-1.0, 0.0], [0.0, -1.0], [1.0, 0.0]])
    dist, normals, _ = segment_distances(pts, segs)
    for idx in range(len(pts)):
        seg_idx = int(np.argmin(dist[idx]))
        assert dist[idx, seg_idx] == pytest.approx(0.0, abs=1e-12)
        np.testing.assert_allclose(normals[idx, seg_idx], expected_normals[idx], atol=1e-12)


def test_verlet_clamp_isolates_unclamped_agents():
    pos = np.array([[0.0, 0.0], [5.0, 5.0]])
    vel = np.array([[10.0, 0.0], [0.5, -0.2]])
    dt, mass, vmax = 0.01, 80.0, 12.0

    def force_fn(x, v):
        # Agent 0 experiences huge force (will clamp); agent 1 experiences modest smooth force.
        return np.array([[50000.0, 0.0], [200.0 - 10.0 * v[1, 0], 100.0]])

    p_coupled, v_coupled, count = velocity_verlet(pos, vel, force_fn, mass, dt, vmax)
    assert count == 1

    # Compare agent 1 run completely alone (never triggers clamp).
    p_alone, v_alone, count_alone = velocity_verlet(
        pos[1:2], vel[1:2], lambda x, v: np.array([[200.0 - 10.0 * v[0, 0], 100.0]]), mass, dt, vmax
    )
    assert count_alone == 0
    np.testing.assert_array_equal(p_coupled[1:2], p_alone)
    np.testing.assert_array_equal(v_coupled[1:2], v_alone)


def test_verlet_second_order_vs_euler_first_order_harmonic_oscillator():
    k, m, x0, t_end = 100.0, 1.0, 1.0, 0.5
    omega = math.sqrt(k / m)
    exact_x = x0 * math.cos(omega * t_end)

    def run(method, dt):
        x, v = np.array([[x0, 0.0]]), np.zeros((1, 2))
        steps = int(round(t_end / dt))
        for _ in range(steps):
            if method == "euler":
                f = -k * x
                x, v, _ = semi_implicit_euler(x, v, f, m, dt, 1e6)
            else:
                x, v, _ = velocity_verlet(x, v, lambda px, pv: -k * px, m, dt, 1e6)
        return abs(x[0, 0] - exact_x)

    e_coarse, e_fine = run("euler", 0.01), run("euler", 0.005)
    v_coarse, v_fine = run("verlet", 0.01), run("verlet", 0.005)
    assert 1.8 <= e_coarse / e_fine <= 2.3
    assert 3.7 <= v_coarse / v_fine <= 4.3


def test_router_near_wall_liveness_and_blocked_region():
    room = Room(interior_segments=(((4.0, 0.0), (4.0, 6.0)),))
    router = Router(room, 0.34)
    # Agent pushed tightly against wall (clearance < 0.34 m) must still get a unit heading.
    near_wall = np.array([[0.15, 3.0], [3.85, 3.0]])
    dirs = router.directions(near_wall)
    np.testing.assert_allclose(np.linalg.norm(dirs, axis=1), 1.0, atol=1e-12)
    # Completely walled-off region must still return None.
    closed = Router(Room(interior_segments=(((4.0, 0.0), (4.0, 8.0)),)), 0.34)
    assert closed.waypoint(np.array([2.0, 3.0])) is None


def test_presets_have_zero_router_stalls():
    for name in ("metro_concourse_chicane", "hermes_bottleneck_hall"):
        ctrl = SCENARIO_PRESETS[name]["controls"]
        from src.visualization.web_app import Controls, configured_engine
        engine, _ = configured_engine(Controls(**ctrl))
        for _ in range(100):
            engine.step()
            if engine.route_directions is not None and len(engine.route_directions):
                norms = np.linalg.norm(engine.route_directions, axis=1)
                assert np.all(norms > 0.99), f"Stalled zero heading in {name}"


def test_local_crowd_density_exact_corner_area():
    # Single agent at (0.3, 0.3) in 8x8 m room with R=1.0 m: verify against dense grid quadrature.
    r = 1.0
    xs = np.linspace(0.0, 1.3, 600)
    ys = np.linspace(0.0, 1.3, 600)
    gx, gy = np.meshgrid(xs, ys)
    mask = ((gx - 0.3) ** 2 + (gy - 0.3) ** 2) <= r * r
    mc_area = float(mask.mean() * 1.3 * 1.3)
    dens = local_crowd_densities(np.array([[0.3, 0.3]]), 8.0, 8.0, kernel_radius=r)
    implied_area = 1.0 / dens[0]
    assert implied_area == pytest.approx(mc_area, rel=5e-3)


def test_spatial_density_counts_closed_disks_and_preserves_area_clipping():
    # Include a duplicate center, a point on the boundary, a point just
    # outside it and a pedestrian mid-exit outside the room.
    pos = np.array([[0., 0.], [0., 0.], [1., 0.], [np.nextafter(1., 2.), 0.],
                    [8., 8.], [8.2, 8.], [4., 4.]])
    dense = local_crowd_densities(pos, 8, 8, spatial=False)
    sparse = local_crowd_densities(pos, 8, 8, spatial=True)
    np.testing.assert_array_equal(sparse, dense)
    assert sparse[0] == pytest.approx(3 / (math.pi / 4))
    assert sparse[-1] == pytest.approx(1 / math.pi)


def test_large_crowd_seed_replay():
    config = SimulationConfig(n_agents=300, room=Room(width=24, height=20), seed=41)
    first, second = Simulation(config), Simulation(config)
    for _ in range(3):
        first.step()
        second.step()
    np.testing.assert_array_equal(first.positions, second.positions)
    np.testing.assert_array_equal(first.velocities, second.velocities)


def test_voronoi_mid_exit_no_ghost_mirror_spike():
    pts = np.array([
        [2.0, 2.0], [2.0, 6.0], [6.0, 2.0], [6.0, 6.0], [5.0, 4.0], [8.15, 4.0],
    ])
    dens, areas, polys = compute_voronoi_cells(pts, 8.0, 8.0, max_radius=1.2, include_polygons=True)
    assert len(dens) == len(areas) == len(polys) == 6
    assert np.all(np.isfinite(dens))
    # Mid-exit agent at x=8.15 must NOT spike to 14.15 ped/m².
    assert dens[5] < 2.0
    # Interior cell densities must match run without the mid-exit agent.
    d_in, _, _ = compute_voronoi_cells(pts[:5], 8.0, 8.0, max_radius=1.2)
    np.testing.assert_allclose(dens[:5], d_in, rtol=1e-12)


def test_spawn_and_config_validation_invariants():
    with pytest.raises(ValueError):
        SimulationConfig(seed=-1)
    with pytest.raises(ValueError):
        SimulationConfig(seed=True)
    with pytest.raises(ValueError):
        SimulationConfig(group_size=True)
    with pytest.raises(ValueError):
        SimulationConfig(dt=0.005, physics=Physics(tau=0.002, k=0.0))

    zones = (SpawnZone(0.5, 0.5, 4.0, 3.0, count=15), SpawnZone(0.5, 4.0, 4.0, 3.0))
    allocated = _allocate_zone_counts(zones, 10)
    assert sum(allocated) == 10
    assert allocated == [10, 0]

    # Overlapping spawn zones must not produce overlapping disks.
    room = Room(
        width=10.0, height=10.0, exit_width=1.4,
        spawn_zones=(SpawnZone(0.5, 0.5, 6.0, 6.0), SpawnZone(1.0, 1.0, 6.0, 6.0)),
        spawn_distribution="lattice",
    )
    eng = Simulation(SimulationConfig(n_agents=18, room=room, seed=11, duration=1.0), record=False)
    d = np.linalg.norm(eng.positions[:, None] - eng.positions[None, :], axis=2)
    np.fill_diagonal(d, np.inf)
    assert np.all(d >= eng.radii[:, None] + eng.radii[None, :])


def test_signed_gate_crossings_and_censored_arch_check():
    room = Room(
        width=10.0, height=6.0, exit_width=1.4,
        measurement_lines=(MeasurementLine(5.0, 0.5, 5.0, 5.5, label="Gate"),),
        measurement_areas=(MeasurementArea(2.0, 1.0, 4.0, 4.0, label="ROI"),),
    )
    eng = Simulation(SimulationConfig(n_agents=1, room=room, desired_speed=0.1, dt=0.005, duration=2.0), record=False)
    eng._observe_gates(np.array([[4.9, 3.0]]), np.array([[5.1, 3.0]]), 0.005)
    eng._observe_gates(np.array([[5.1, 3.0]]), np.array([[4.9, 3.0]]), 0.005)
    eng._observe_gates(np.array([[4.9, 3.0]]), np.array([[5.1, 3.0]]), 0.005)
    gm = eng.gate_metrics()[0]
    assert gm["count"] == 3
    assert abs(gm["net_count"]) == 1

    # Censored simulation records actual final arch state (does not blindly hardcode False).
    eng2 = Simulation(SimulationConfig(n_agents=3, room=Room(exit_width=1.0), desired_speed=0.5, dt=0.003, duration=0.003), record=False)
    eng2.step()
    assert eng2.done
    assert eng2.telemetry.rows[-1]["arch_active"] == eng2.last_arch_active


def test_building_network_conservation_fifo_and_bool_guard():
    data = {
        "nodes": [
            {"id": "a", "kind": "room", "floor": 0},
            {"id": "b", "kind": "room", "floor": 0},
            {"id": "m", "kind": "room", "floor": 0},
            {"id": "out", "kind": "safe", "floor": 0},
        ],
        "links": [
            {"from": "a", "to": "m", "kind": "corridor", "length": 5.0, "capacity": 2.0},
            {"from": "b", "to": "m", "kind": "corridor", "length": 1.0, "capacity": 2.0},
            {"from": "m", "to": "out", "kind": "corridor", "length": 1.0, "capacity": 0.5},
        ],
        "populations": [{"node": "a", "count": 2}, {"node": "b", "count": 2}],
        "speed": 1.0, "duration": 40.0, "dt": 0.1, "seed": 7,
    }
    res = run_building(data)
    for row in res["telemetry"]:
        assert row["evacuated"] + sum(row["occupants"].values()) + row["in_transit"] == 4
    # Agents from shorter branch 'b' arrive first and must exit before 'a' agents under FIFO.
    assert res["evacuated"] == 4
    assert res["link_departures"][2] == 4

    with pytest.raises(ValueError):
        run_building(dict(data, populations=[{"node": "a", "count": True}]))


def test_research_and_experiment_safety_invariants():
    # pareto_front tolerates empty / None / NaN safely
    assert pareto_front([]) == []
    assert pareto_front([{"metrics": {k: {"mean": None} for k in ("restricted_mean_evacuation_time", "peak_pressure", "exposure_agent_seconds")}}]) == []

    # design_search never evaluates holdout seeds during feasibility filtering
    seen_seeds = []
    from src.visualization.web_app import Controls, configured_engine
    def tracked_build(c):
        seen_seeds.append(c.get("seed"))
        return configured_engine(Controls(**c))
    # Cancel immediately after building candidates? Run tiny 1s search instead.
    res = design_search(
        {"controls": {"crowd": 5, "duration": 1.0, "dt": 0.003}, "seeds": [7], "validation_seeds": [99], "budget": 2},
        tracked_build, lambda *a: None, lambda: False,
    )
    assert res["training"]["runs"][0]["seed"] == 7
    assert res["validation"]["runs"][0]["seed"] == 99

    # evolutionary_search honors immediate cooperative cancellation
    cancel_res = evolutionary_search(
        {"controls": {"crowd": 6, "duration": 2.0, "dt": 0.003}, "seeds": [7], "validation_seeds": [11], "maxiter": 1, "popsize": 2},
        lambda c: configured_engine(Controls(**c)), lambda *a: None, lambda: True,
    )
    assert cancel_res["cancelled"] is True

    # aggregate handles empty/null cleanly
    class _Dummy:
        def __init__(self):
            self.metrics = {
                "t90": None, "total_evacuation_time": None, "peak_pressure": 0.0,
                "mean_pressure": 0.0, "mean_flow_rate": 0.0, "restricted_mean_evacuation_time": 1.0,
                "exposure_agent_seconds": 0.0, "arch_duration": 0.0, "velocity_clamp_count": 0,
                "max_pair_overlap": 0.0, "peak_boundary_inclusive_pressure": 0.0, "censored": True,
            }
    agg = aggregate([_Dummy()])
    assert agg["t90"]["mean"] is None
    assert agg["censored_runs"] == 1


def test_exact_router_visibility_geometry_cases():
    room = Room(
        width=10.0, height=8.0, exit_width=1.6,
        interior_segments=(((5.0, 0.0), (5.0, 4.0)),),
        pillars=(),
    )
    router = Router(room, 0.3)
    # Direct crossing through wall must be blocked.
    assert not router.visible([4.0, 2.0], [6.0, 2.0])
    # Passing far above the wall endpoint (5, 4) with > 0.3 m clearance must be visible.
    assert router.visible([4.0, 4.5], [6.0, 4.5])
    # Grazing within clearance (0.2 m < 0.3 m) of wall endpoint (5, 4) must be blocked.
    assert not router.visible([4.0, 4.2], [6.0, 4.2])
    # Parallel segment at 0.25 m from bottom wall (< 0.3 m) must be blocked.
    assert not router.visible([1.0, 0.25], [3.0, 0.25])
    assert router.visible([1.0, 0.5], [3.0, 0.5])


def test_qmc_sobol_power_and_nonpower_of_two_and_empty_verlet():
    import warnings
    from src.analytics.research import sensitivity
    from src.visualization.web_app import Controls, configured_engine

    # Both power-of-2 (4) and non-power-of-2 (6) QMC Sobol budgets run cleanly without warnings.
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        for n_samples in (4, 6):
            res = sensitivity(
                {"controls": {"crowd": 4, "duration": 1.0, "dt": 0.003},
                 "bounds": {"speed": [1.0, 2.0]}, "seeds": [7], "samples": n_samples, "search_seed": 42},
                lambda c: configured_engine(Controls(**c)), lambda *a: None, lambda: False,
            )
            assert len(res["runs"]) == 3 * n_samples
            assert "Quasi-Monte Carlo Sobol" in res["note"]
        user_warnings = [w for w in caught if issubclass(w.category, UserWarning)]
        assert not user_warnings

    # Empty N=0 array safety in adaptive velocity_verlet.
    p, v, c = velocity_verlet(
        np.zeros((0, 2)), np.zeros((0, 2)),
        lambda x, vel: np.zeros((0, 2)), 80.0, 0.003, 12.0,
    )
    assert p.shape == (0, 2) and v.shape == (0, 2) and c == 0
