"""Numerical parity and run-level control of spatial neighbor queries."""
from dataclasses import replace
from unittest.mock import patch

import numpy as np
import pytest
from scipy.spatial import cKDTree

from src.config import Physics, Room, SimulationConfig
from src.physics.forces import pair_forces
from src.simulation import Simulation


def test_numpy_false_preserves_dense_tail():
    """A false switch produced by a NumPy comparison should force dense mode."""
    pos = np.array([[0., 0.], [3., 0.]])
    args = pos, np.zeros_like(pos), np.full(2, .3), Physics()
    dense = pair_forces(*args, spatial=False)[1]
    actual = pair_forces(*args, spatial=np.bool_(False))[1]
    assert dense[0, 1] > 0
    np.testing.assert_array_equal(actual, dense)


def test_mixed_precision_preserves_dense_contact_at_cutoff():
    """Use the original dense kernel as the numerical compatibility reference.

    The double precision distance is just above 0.6 m, but NumPy rounds
    the single precision norm below 0.6 m. This tests parity with the
    original calculation, not the existence of a physical contact.
    """
    pos = np.zeros((256, 2), dtype=np.float32)
    pos[1] = [.3370836, .4963614]
    pos[2:, 0] = np.arange(2, 256) * .8
    radii = np.full(len(pos), .3, dtype=np.float64)
    args = pos, np.zeros_like(pos), radii, Physics(A=0)
    dense = pair_forces(*args, spatial=False)
    automatic = pair_forces(*args)
    assert dense[2][0, 1] > 0
    np.testing.assert_array_equal(automatic[0], dense[0])
    np.testing.assert_array_equal(automatic[2], dense[2])
    np.testing.assert_array_equal(automatic[3], dense[3])


@pytest.mark.parametrize("method", ["euler", "verlet"])
def test_dense_replay_bypasses_tree(method):
    config = SimulationConfig(
        n_agents=300, room=Room(width=24, height=20), seed=41,
        method=method, duration=0.0045, sample_interval=0.0015,
    )
    assert config.spatial is None
    reference = Simulation(config)
    # Bypass selection independently of the new configuration switch.
    with (
        patch("src.physics.forces.neighbor_pairs", return_value=None),
        patch("src.analytics.telemetry.neighbor_pairs", return_value=None),
    ):
        while not reference.done:
            reference.step()

    replay = Simulation(replace(config, spatial=np.bool_(False)))
    assert replay.config.to_dict()["spatial"] is False
    with patch("scipy.spatial.cKDTree", side_effect=AssertionError("unexpected tree query")):
        while not replay.done:
            replay.step()
    np.testing.assert_array_equal(replay.velocities, reference.velocities)
    assert replay.telemetry.rows == reference.telemetry.rows
    assert len(replay.frames) == len(reference.frames) > 1
    for actual, expected in zip(replay.frames, reference.frames, strict=True):
        for key in ("time", "ids", "positions", "pressure"):
            assert actual[key] == expected[key]


def test_force_tree_below_automatic_threshold():
    engine = Simulation(SimulationConfig(n_agents=8, spatial=True))
    with patch("scipy.spatial.cKDTree", wraps=cKDTree) as tree:
        engine.forces(engine.positions, engine.velocities)
        tree.assert_called_once()
        tree.reset_mock()
        engine.densities()
        tree.assert_called_once()


def test_invalid_spatial_mode():
    with pytest.raises(ValueError, match="spatial"):
        SimulationConfig(spatial="False")
