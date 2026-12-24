"""RiMEA-inspired pedestrian-dynamics verification tests (non-certification).

These fast, deterministic scenarios verify basic qualitative and quantitative
consistency of the CrowdSafe-Physics engine:
1. Straight corridor free walking speed (inspired by RiMEA Test 1).
2. 90-degree corner navigation around a baffle (inspired by RiMEA Test 6).
3. Bottleneck flow increases with exit width (capacity monotonicity).
4. Symmetric two-exit congestion balance (route distribution).
5. Density-dependent speed reduction (qualitative Fundamental Diagram).

Passing these checks confirms expected model behavior in simple geometries;
it does not constitute formal RiMEA or regulatory life-safety certification.
"""
import numpy as np
from src.config import Exit, Physics, Room, SimulationConfig
from src.simulation import Simulation, simulate


def test_rimea_straight_corridor_free_walking_speed():
    room = Room(width=20.0, height=3.0, exit_width=1.6, spawn=(0.5, 0.5, 2.0, 2.0))
    cfg = SimulationConfig(
        n_agents=1, desired_speed=1.34, dt=0.005, duration=8.0, seed=7,
        room=room, physics=Physics(tau=0.5, A=0.0, k=0.0, kappa=0.0),
    )
    engine = Simulation(cfg, record=False)
    engine.positions[:] = [[1.0, 1.5]]
    engine.velocities[:] = [[0.0, 0.0]]
    for _ in range(1000):  # 5.0 s = 10 * tau
        engine.step()
    speed = float(np.linalg.norm(engine.velocities[0]))
    assert abs(speed - 1.34) / 1.34 < 0.01


def test_rimea_corner_navigation_around_baffle():
    # L-shaped turn around a central vertical baffle to reach a top-wall exit.
    room = Room(
        width=10.0, height=8.0, exit_width=1.8,
        interior_segments=(((5.0, 0.0), (5.0, 5.2)),),
        exits=(Exit("top", 8.0, 1.8),),
        spawn=(0.8, 1.0, 2.5, 2.5),
    )
    cfg = SimulationConfig(
        n_agents=1, desired_speed=1.4, dt=0.003, duration=20.0, seed=7,
        room=room, physics=Physics(radius=0.25, radius_spread=0.0, A=150.0, anisotropy_lambda=0.35),
    )
    res = simulate(cfg, record=False)
    assert res.metrics["evacuated"] == 1
    assert not res.metrics["censored"]
    assert res.metrics["velocity_clamp_count"] == 0


def test_rimea_bottleneck_flow_increases_with_exit_width():
    phys = Physics(radius=0.24, radius_spread=0.0, A=300.0, B=0.10, anisotropy_lambda=0.25)
    narrow = simulate(SimulationConfig(
        n_agents=20, desired_speed=1.5, dt=0.003, duration=25.0, seed=11,
        room=Room(width=8.0, height=8.0, exit_width=1.0), physics=phys,
    ), record=False)
    wide = simulate(SimulationConfig(
        n_agents=20, desired_speed=1.5, dt=0.003, duration=25.0, seed=11,
        room=Room(width=8.0, height=8.0, exit_width=2.0), physics=phys,
    ), record=False)
    assert narrow.metrics["evacuated"] == 20
    assert wide.metrics["evacuated"] == 20
    assert wide.metrics["mean_flow_rate"] > narrow.metrics["mean_flow_rate"]


def test_rimea_symmetric_two_exit_congestion_balance():
    room = Room(
        width=10.0, height=8.0, exit_width=1.4,
        exits=(Exit("top", 5.0, 1.4), Exit("bottom", 5.0, 1.4)),
        spawn=(3.0, 2.0, 4.0, 4.0),
    )
    cfg = SimulationConfig(
        n_agents=24, desired_speed=1.5, dt=0.003, duration=25.0, seed=7,
        congestion_weight=1.5, room=room,
        physics=Physics(radius=0.24, radius_spread=0.0, A=350.0, B=0.10, anisotropy_lambda=0.25),
    )
    res = simulate(cfg, record=False)
    counts = res.metrics["exit_counts"]
    assert sum(counts) == res.metrics["evacuated"]
    assert counts[0] > 0 and counts[1] > 0


def test_rimea_fundamental_diagram_speed_decreases_with_density():
    phys = Physics(radius=0.25, radius_spread=0.0, A=450.0, B=0.12, anisotropy_lambda=0.3)
    room = Room(width=10.0, height=6.0, exit_width=1.2, spawn=(3.0, 0.6, 5.5, 4.8))

    def avg_speed(n_agents):
        eng = Simulation(SimulationConfig(
            n_agents=n_agents, desired_speed=1.34, dt=0.003, duration=3.0, seed=7,
            room=room, physics=phys,
        ), record=False)
        speeds = []
        for step in range(400):
            eng.step()
            if step >= 150 and len(eng.velocities):
                speeds.append(float(np.mean(np.linalg.norm(eng.velocities, axis=1))))
        return float(np.mean(speeds))

    sparse_speed = avg_speed(3)
    dense_speed = avg_speed(30)
    assert sparse_speed > dense_speed
