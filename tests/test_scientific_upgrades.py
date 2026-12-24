"""Verification suite for CrowdSafe-Physics v0.2 scientific & engineering upgrades."""
import json
import numpy as np
import pytest
from fastapi.testclient import TestClient

from src.config import Exit, Physics, Room, SimulationConfig
from src.physics.forces import pair_forces, total_forces
from src.analytics.arch_detector import detect_arch
from src.analytics.telemetry import fruin_level_of_service, local_crowd_densities, Telemetry
from src.simulation import Simulation, compute_initial_capacity, simulate
from src.presets import PHYSICS_PRESETS, SCENARIO_PRESETS, BUILDING_PRESETS
from src.building import run_building
from src.empirical import causal_samples, macroscopic_flow_benchmark, load_runs
from src.visualization.web_app import app, Controls, configured_engine, packet
from src.cli import main as cli_main


def test_anisotropic_vision_weights_rear_less_than_front():
    """Lower anisotropy_lambda attenuates social repulsion from behind while keeping contact exact."""
    positions = np.array([[0.0, 0.0], [1.0, 0.0], [-1.0, 0.0]])
    velocities = np.zeros((3, 2))
    radii = np.full(3, 0.3)
    # All facing +x: neighbor 1 is straight ahead (cos=1), neighbor 2 is straight behind (cos=-1)
    directions = np.tile([1.0, 0.0], (3, 1))
    iso = Physics(anisotropy_lambda=1.0, k=0.0, kappa=0.0)
    aniso = Physics(anisotropy_lambda=0.2, k=0.0, kappa=0.0)

    _, n_iso, _, _ = pair_forces(positions, velocities, radii, iso, directions=directions)
    _, n_aniso, _, _ = pair_forces(positions, velocities, radii, aniso, directions=directions)

    assert n_iso[0, 1] == pytest.approx(n_iso[0, 2])
    assert n_aniso[0, 1] == pytest.approx(n_iso[0, 1])  # straight ahead = full weight 1.0
    assert n_aniso[0, 2] == pytest.approx(0.2 * n_iso[0, 2])  # straight behind = lambda

    # Elastic contact force remains strictly reciprocal regardless of vision lambda
    pos_c = np.array([[0.0, 0.0], [0.5, 0.0]])
    p_c = Physics(A=0.0, anisotropy_lambda=0.1)
    f_c, n_c, comp_c, _ = pair_forces(pos_c, np.zeros((2, 2)), np.array([0.3, 0.3]), p_c, directions=np.array([[1., 0.], [1., 0.]]))
    np.testing.assert_allclose(f_c[0, 1], -f_c[1, 0], atol=1e-10)
    assert n_c[0, 1] == pytest.approx(comp_c[0, 1])


@pytest.mark.parametrize("side,pos,jambs", [
    ("right", [[7.9, 3.6], [7.9, 4.0], [7.9, 4.4]], None),
    ("left", [[0.1, 3.6], [0.1, 4.0], [0.1, 4.4]], None),
    ("top", [[3.6, 7.9], [4.0, 7.9], [4.4, 7.9]], None),
    ("bottom", [[3.6, 0.1], [4.0, 0.1], [4.4, 0.1]], None),
])
def test_generalized_arch_detector_all_four_walls(side, pos, jambs):
    room = Room(exits=(Exit(side, 4.0, 1.0),))
    positions = np.array(pos, dtype=float)
    velocities = np.zeros((3, 2))
    radii = np.full(3, 0.25)
    compression = np.array([[0., 800., 0.], [800., 0., 800.], [0., 800., 0.]])
    active, members, edges = detect_arch(positions, velocities, radii, compression, room)
    assert active
    assert len(members) == 3
    assert len(edges) == 2


def test_sfpe_and_fruin_telemetry_metrics():
    assert fruin_level_of_service(0.2) == "A"
    assert fruin_level_of_service(0.5) == "C"
    assert fruin_level_of_service(1.5) == "E"
    assert fruin_level_of_service(3.0) == "F"

    dens = local_crowd_densities(np.array([[4.0, 4.0], [4.2, 4.0]]), 8.0, 8.0, kernel_radius=1.0)
    assert dens.shape == (2,)
    assert np.all(dens > 0) and np.all(np.isfinite(dens))

    tel = Telemetry(initial_count=10, total_exit_width=2.0)
    tel.exit_times = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    summary = tel.summary(10.0)
    assert summary["t50"] == 5.0
    assert summary["t90"] == 9.0
    assert summary["t95"] == 10.0
    assert summary["specific_flow_rate"] == pytest.approx(0.5)
    assert "fruin_los" in summary
    json.dumps(summary, allow_nan=False)


def test_all_curated_presets_validate_and_step():
    for key, preset in SCENARIO_PRESETS.items():
        engine, _ = configured_engine(Controls(**preset["controls"]))
        engine.step()
        pkt = packet(engine, False, key)
        assert len(pkt["headings"]) == len(pkt["positions"])
        assert len(pkt["local_density"]) == len(pkt["positions"])
        assert pkt["arch_supported"] is True
        json.dumps(pkt, allow_nan=False)

    for key, preset in PHYSICS_PRESETS.items():
        cfg = Controls(**preset["controls"])
        assert 0.0 <= cfg.anisotropy_lambda <= 1.0

    for key, preset in BUILDING_PRESETS.items():
        res = run_building(preset["network"])
        assert res["agents"] > 0
        json.dumps(res, allow_nan=False)


def test_api_presets_validation_and_ws_speed():
    with TestClient(app) as client:
        presets = client.get("/api/presets").json()
        assert len(presets["scenarios"]) == len(SCENARIO_PRESETS)
        assert len(presets["physics"]) == len(PHYSICS_PRESETS)
        assert len(presets["buildings"]) == len(BUILDING_PRESETS)

        val = client.post("/api/validate-scenario", json={"controls": {"crowd": 40, "exit_width": 1.2}}).json()
        assert val["valid"] is True
        assert val["max_capacity"] == compute_initial_capacity(Room(exit_width=1.2), Physics())
        assert val["sfpe_reference_s"] > 0
        assert len(val["routing_field"]) > 0

        with client.websocket_connect("/ws") as ws:
            init = ws.receive_json()
            assert init["steps_per_tick"] == 20
            ws.send_json({"action": "speed", "steps_per_tick": 40})
            updated = ws.receive_json()
            assert updated["steps_per_tick"] == 40
            ws.send_json({"action": "speed", "steps_per_tick": True})
            assert "error" in ws.receive_json()


def test_cli_presets_command(capsys):
    cli_main(["presets"])
    out = json.loads(capsys.readouterr().out)
    assert "hfv_canonical_room" in out["scenarios"]
    assert "normal_anisotropic_egress" in out["physics"]


def test_causal_samples_uses_no_future_velocity_frames():
    """Altering future frames (> t) must NOT change causal initial positions, velocities, or neighbor set."""
    from src.empirical import samples as legacy_samples, _hermes_room
    run, rows = next(load_runs())
    _, left, right = _hermes_room(run)
    oc, ow = 0.5 * (left + right), right - left

    # Pick the exact first chosen frame used by causal_samples(count=3)
    base_list = list(causal_samples(rows, count=3, opening_center=oc, opening_width=ow))
    assert base_list
    pos_b, vel_b, fut_b, val_b, _ = base_list[0]
    assert np.isfinite(pos_b).all() and np.isfinite(vel_b).all()
    assert pos_b.shape == vel_b.shape == fut_b.shape
    assert val_b.any()

    # Reconstruct the first frame index used by causal_samples
    from src.empirical import observed_crossings
    crossings = observed_crossings(rows, line_y=0.0, fps=16.0)
    all_frames = sorted(int(f) for f in np.unique(rows[:, 1]))
    lo, hi = all_frames[0] + 4, all_frames[-1] - 8
    if len(crossings) >= 10:
        lo = max(lo, int(np.floor(np.quantile(crossings, 0.10) * 16.0)))
        hi = min(hi, int(np.ceil(np.quantile(crossings, 0.90) * 16.0)))
    target_frame = int(np.unique(np.linspace(lo, hi, 3, dtype=int))[0])

    # Perturb x-coordinates strictly in the future (target_frame+1 .. target_frame+7).
    # Keeping y untouched preserves the post-hoc q10-q90 crossing window so the same frame is compared.
    mutated = rows.copy()
    future_mask = (mutated[:, 1] > target_frame) & (mutated[:, 1] < target_frame + 8)
    mutated[future_mask, 2] += 5.0
    mut_list = list(causal_samples(mutated, count=3, opening_center=oc, opening_width=ow))
    pos_m, vel_m, _, val_m, _ = mut_list[0]

    np.testing.assert_array_equal(pos_b, pos_m)
    np.testing.assert_array_equal(vel_b, vel_m)
    np.testing.assert_array_equal(val_b, val_m)

    # Confirm legacy centered-velocity samples DO leak future frame t+4.
    legacy_frame = int(np.linspace(all_frames[0] + 4, all_frames[-1] - 8, 8, dtype=int)[0])
    leg_mut = rows.copy()
    leg_mut[leg_mut[:, 1] == legacy_frame + 4, 2:4] += 5.0
    _, leg_vel_b, _, _ = next(legacy_samples(rows, count=8))
    _, leg_vel_m, _, _ = next(legacy_samples(leg_mut, count=8))
    assert not np.allclose(leg_vel_b, leg_vel_m)


def test_differential_evolution_study_mode():
    from src.analytics.research import evolutionary_search
    req = {
        "controls": {"crowd": 12, "duration": 10.0, "dt": 0.003},
        "seeds": [7],
        "validation_seeds": [11],
        "maxiter": 1,
        "popsize": 2,
        "search_seed": 2026,
    }
    res = evolutionary_search(req, lambda data: configured_engine(Controls(**data)), lambda *a: None, lambda: False)
    assert res["kind"] == "differential_evolution"
    assert "pillar" in res and "recommended_room" in res
    assert len(res["validation"]["summaries"]) == 2
    json.dumps(res, allow_nan=False)


def test_multizone_poisson_spawn_nonoverlapping():
    from src.config import SpawnZone
    room = Room(
        width=16.0, height=10.0, exit_width=1.8,
        spawn_zones=(
            SpawnZone(x=0.5, y=0.5, width=5.5, height=4.0, count=12, label="South"),
            SpawnZone(x=0.5, y=5.5, width=5.5, height=4.0, count=12, label="North"),
        ),
        spawn_distribution="poisson",
    )
    cfg = SimulationConfig(n_agents=24, room=room, seed=17, duration=1.0)
    eng = Simulation(cfg, record=False)
    assert len(eng.positions) == 24
    # Strictly non-overlapping disks
    d = np.linalg.norm(eng.positions[:, None] - eng.positions[None, :], axis=2)
    np.fill_diagonal(d, np.inf)
    assert np.all(d >= eng.radii[:, None] + eng.radii[None, :])
    assert np.sum(eng.positions[:, 1] < 5.0) == 12
    assert np.sum(eng.positions[:, 1] > 5.0) == 12


def test_measurement_gates_and_areas_fundamental_diagram():
    from src.config import MeasurementLine, MeasurementArea
    room = Room(
        width=10.0, height=6.0, exit_width=1.4,
        measurement_lines=(MeasurementLine(x1=5.0, y1=0.5, x2=5.0, y2=5.5, label="MidGate"),),
        measurement_areas=(MeasurementArea(x=2.0, y=1.0, width=4.0, height=4.0, label="SurveyROI"),),
    )
    eng = Simulation(SimulationConfig(n_agents=1, room=room, desired_speed=2.0, dt=0.005, duration=2.0))
    eng.positions[:] = [[4.95, 3.0]]
    eng.velocities[:] = [[2.0, 0.0]]
    for _ in range(25):
        eng.step()
    gates = eng.gate_metrics()
    assert gates[0]["label"] == "MidGate"
    assert gates[0]["count"] == 1
    assert gates[0]["flow"] > 0
    assert len(eng.fd_samples) >= 1
    res = eng.result()
    json.dumps(res.metrics, allow_nan=False)


def test_voronoi_bounded_and_collinear_fallback():
    from src.analytics.voronoi import compute_voronoi_cells
    # N=2 fallback must never raise QhullError
    d2, a2, p2 = compute_voronoi_cells(np.array([[2.0, 2.0], [3.0, 2.0]]), 8.0, 8.0, include_polygons=True)
    assert len(d2) == 2 and np.all(np.isfinite(d2)) and len(p2) == 2
    # Collinear N=4 fallback
    dc, ac, _ = compute_voronoi_cells(np.array([[1., 2.], [2., 2.], [3., 2.], [4., 2.]]), 8.0, 8.0)
    assert len(dc) == 4 and np.all(np.isfinite(dc))
    # 25 scattered points bounded polygons
    rng = np.random.default_rng(7)
    pts = rng.uniform([0.5, 0.5], [7.5, 7.5], (25, 2))
    dn, ar, pl = compute_voronoi_cells(pts, 8.0, 8.0, max_radius=1.2, include_polygons=True)
    assert len(dn) == 25 and len(pl) == 25
    assert np.all(ar > 0) and np.all(ar <= np.pi * 1.2 * 1.2 + 0.05)
    assert np.all(np.isfinite(dn))


def test_cad_dxf_svg_and_preview_spawn_endpoints():
    from src.presets import SCENARIO_PRESETS
    aud = SCENARIO_PRESETS["auditorium_multi_exit"]["controls"]
    with TestClient(app) as client:
        prev = client.post("/api/preview-spawn", json={"controls": aud})
        assert prev.status_code == 200
        pdata = prev.json()
        assert pdata["count"] == 120 and pdata["spawn_distribution"] == "poisson"
        assert pdata["gate_count"] == 2 and pdata["area_count"] == 1

        dxf = client.post("/api/export-cad", json={"format": "dxf", "room": aud["room"]})
        assert dxf.status_code == 200
        assert "SECTION" in dxf.json()["content"] and "WALLS" in dxf.json()["content"] and "GATES" in dxf.json()["content"]

        svg = client.post("/api/export-cad", json={"format": "svg", "room": aud["room"]})
        assert svg.status_code == 200
        assert "<svg" in svg.json()["content"] and "</svg>" in svg.json()["content"]

