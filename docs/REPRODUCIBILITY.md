# Reproducibility Guide

CrowdSafe-Physics uses explicit SI parameters, local seeded NumPy generators
(`np.random.default_rng`), and strict JSON serialization (`allow_nan=False`) so
computational experiments can be reproduced on an ordinary laptop without GPUs
or external services.

## 1. Environment Setup

Requires **Python 3.10+**.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m pip check
crowdsafe --version
```

The checked-in `requirements-lock.txt` records the principal library versions
used for the historical `v0.1.0` benchmark archive (`numpy==2.3.5`,
`scipy==1.17.0`). Exact platform and Python metadata are saved inside each
study JSON under `provenance`.

## 2. Quick Laptop Experiment (~13 s)

Run a deterministic baseline-vs-pillar comparison across two paired seeds with
bounded Voronoi density, SFPE specific flow, and an automatic replay-hash check:

```bash
python examples/reproduce_quick.py --output outputs/reproduce-quick
```

Configuration: [`examples/configs/quick_bottleneck.json`](../examples/configs/quick_bottleneck.json)
(`24` agents, `8×8 m` room, `1.0 m` exit, `v0 = 4.0 m/s`, `dt = 0.002 s`,
`duration = 20 s`, seeds `[7, 19]`).

Output: `outputs/reproduce-quick/quick_experiment.json` (ignored by Git). On a
reference run (Python 3.14 / Windows 11, `13.08 s`):

- `deterministic_replay_match`: `true` (identical SHA-256 of metrics + exit times)
- Baseline mean peak pressure `10,378 N/m`, mean RMET `8.06 s`
- Unoptimized example pillar `(6.1, 4.45, R=0.42)` mean peak pressure
  `11,035 N/m` (`+6.33%`), mean RMET `7.40 s` (`−8.14%`)

This example illustrates transparently that an arbitrary asymmetric obstacle
does not automatically reduce peak load.

## 3. Reproducing the HERMES Empirical Comparison (~5 min)

Raw data are bundled unchanged under `data/experimental/hermes/` (DOI
https://doi.org/10.34735/ped.2009.6,
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).

```bash
crowdsafe empirical
```

Equivalent module invocation: `python -m src.empirical`. This regenerates:

- `outputs/empirical/hermes_report.json` (including `zip_sha256` verification)
- `outputs/empirical/hermes_validation.png`

## 4. Reproducing the Full Synthetic Bottleneck Benchmark

Warning: running the full 5-speed sweep plus Differential Evolution and
half-timestep sensitivity check takes substantially longer than the quick
experiment. Write to a separate directory to keep the archived `outputs/data/`
intact:

```bash
crowdsafe benchmark --agents 60 --dt 0.0015 --duration 90 \
  --iterations 3 --population 4 --train-seeds 7 11 --seeds 19 23 31 \
  --output outputs/new-benchmark
crowdsafe plots --output outputs/new-benchmark
```

## 5. Containerized Execution

```bash
docker build -t crowdsafe-physics:0.3.0 .
docker run --rm crowdsafe-physics:0.3.0 crowdsafe --version
docker run --rm -p 127.0.0.1:8000:8000 crowdsafe-physics:0.3.0
```

Bind to `127.0.0.1:8000` (not `0.0.0.0`) on shared networks because the local
web studio has no authentication.

## 6. Determinism & Cross-Platform Notes

- Random streams use `np.random.default_rng(seed)` and
  `SeedSequence([seed, 991])`, never mutating global NumPy RNG state.
- `Simulation.run_id` is a per-instance UUID for separating browser replay
  recordings; compare `metrics` and `exit_times` (as `reproduce_quick.py` does)
  when verifying deterministic reproducibility.
- Minor floating-point rounding differences can appear across CPU architectures
  or BLAS/NumPy versions, especially in contact-rich high-density runs.
