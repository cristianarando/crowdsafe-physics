"""Compare dense and tree kernels with python -m scripts.benchmark_neighbors.

Use the same seeded scene for each pair of measurements, with roughly one
agent per square meter of spawn area. Include tree construction, dense tensor
output and force reduction, but exclude scene generation. Even at N=100 we
explicitly request the tree to show the cost below the automatic threshold.
"""
import platform
from statistics import median
from time import perf_counter

import numpy as np
import scipy

from src.analytics.telemetry import local_crowd_densities
from src.config import Room, SimulationConfig
from src.physics.forces import pair_forces
from src.simulation import initial_state


def measure(n, kernel, evaluate):
    # Check the outputs and warm both implementations before timing.
    dense = evaluate(False)
    tree = evaluate(True)
    if kernel == "force":
        error = np.linalg.norm(dense - tree, axis=1).max()
        if error >= 1e-6:
            raise AssertionError(f"Force error {error} N")
    else:
        np.testing.assert_array_equal(dense, tree)
        error = 0.0

    samples = {False: [], True: []}
    for repeat in range(10):
        for spatial in ((False, True) if repeat % 2 == 0 else (True, False)):
            start = perf_counter()
            evaluate(spatial)
            samples[spatial].append(1000 * (perf_counter() - start))
    before, after = median(samples[False]), median(samples[True])
    print(f"{n:3}  {kernel:7} {before:10.3f} {after:10.3f} {before / after:7.2f}x {error:10.2e}")


def benchmark(n):
    room = Room(width=np.sqrt(n) + 4, height=np.sqrt(n) + 1)
    config = SimulationConfig(n_agents=n, room=room, seed=19)
    positions, velocities, radii = initial_state(config)

    def force(spatial):
        tensor, *_ = pair_forces(positions, velocities, radii, config.physics, spatial=spatial)
        return tensor.sum(axis=1)

    def density(spatial):
        return local_crowd_densities(positions, room.width, room.height, spatial=spatial)

    measure(n, "force", force)
    measure(n, "density", density)


if __name__ == "__main__":
    print(f"Python {platform.python_version()}, NumPy {np.__version__}, SciPy {scipy.__version__}")
    print("  N  kernel    dense_ms    tree_ms  speedup  max_error")
    for size in (100, 300, 600):
        benchmark(size)
