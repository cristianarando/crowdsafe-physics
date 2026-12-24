# CrowdSafe-Physics

**Design a scenario. Inspect the dynamics. Measure the outcome.**

CrowdSafe-Physics is an open-source, SI-unit research workbench and Python
simulation engine for pedestrian dynamics and bottleneck evacuation experiments.
It combines a readable vectorized Helbing–Farkas–Vicsek (HFV) social-force
engine with reproducible parametric studies, dual-protocol empirical evaluation
against the open HERMES bottleneck archive, and a local browser-based CAE
workbench.

[![CI](https://github.com/cristianarando/crowdsafe-physics/actions/workflows/tests.yml/badge.svg)](https://github.com/cristianarando/crowdsafe-physics/actions/workflows/tests.yml)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB)
![Code License: MIT](https://img.shields.io/badge/Code-MIT-087f78)
[![HERMES Data: CC BY 4.0](https://img.shields.io/badge/Data-CC%20BY%204.0-555555)](https://creativecommons.org/licenses/by/4.0/)

> **Research scope disclaimer:** CrowdSafe-Physics is an **exploratory
> research and educational tool**. It is not certified for building-code
> compliance, life-safety engineering, emergency planning, or clinical injury
> prediction. Radial loads in `N/m` and the `1,600 N/m` exposure indicator are
> mechanical proxies, not validated injury thresholds.

![Live simulation workbench with anatomical avatars, virtual gates, and transient plots](docs/images/simulation.jpg)

## Why CrowdSafe-Physics?

Pedestrian-dynamics simulators often trade off between opaque commercial tools
and minimal scripts without tests, telemetry, or empirical benchmarks.
CrowdSafe-Physics focuses on three goals for **researchers, educators, and
scientific Python developers**:

1. **Readable SI-unit physics:** Every equation maps directly from
   `MATH_AND_PHYSICS_TUTORIAL.md` to vectorized NumPy kernels with explicit
   units and invariant tests.
2. **Honest reproducibility:** Deterministic local RNG streams, paired-seed
   studies, censoring-aware metrics, and transparent reporting — including
   unfavorable comparisons against constant-velocity baselines.
3. **Zero-build interactive inspection:** A local FastAPI/WebSocket CAE studio
   using the exact same Python engine as offline CLI experiments, with no
   external CDN or database required.

## Capabilities

| Workbench mode | Capabilities |
| --- | --- |
| **Model & Sim** | 3-pane CAE interface (Graphite Dark / Paper Light, **Standard / Viridis / Cividis** colorblind-safe palettes, keyboard tab navigation), Model Explorer tree, 2D Plan & orbitable **2.5D Isometric** renderer, anatomical & **Voronoi+DEM** layers, live **Fundamental Diagram** vs. Weidmann (1993). |
| **CAD Topology** | Interactive room editor with multi-zone **Poisson blue-noise** & lattice spawning, initial-agent preview, virtual **Measurement Gates** (`count` and signed `net_count`), **ROI Areas**, Dijkstra route validation, and **AutoCAD R12 `.DXF` / `.SVG`** export. |
| **Post-Processor** | Replay scrubber (up to 2,000 recorded frames), trajectory/velocity/contact overlays, agent sparklines, and synchronized A/B frame comparison. |
| **Parametric Studies** | Common-seed A/B & sweeps, Sobol sensitivity (Saltelli/Jansen), SciPy Differential Evolution & Pareto search, sequential Monte Carlo, and persistent JSON archives. |
| **HERMES Validation** | Dual-protocol evaluation on Forschungszentrum Jülich HERMES (`2.4–5.0 m`, `16 Hz`, CC BY 4.0): strictly causal local forecast + 3-seed throat-plane `Q(b)` flow scaling. |
| **Network Solver** | Separate directed multi-floor capacity and visibility network model with FIFO merge dispatch and `in_transit` conservation reporting. |

## Architecture

```mermaid
flowchart LR
    C["SI Config & Geometry\n(src/config.py, presets.py)"] --> S["Simulation Engine\n(src/simulation.py)"]
    P["Forces & Integrators\n(src/physics/forces.py, integrator.py)"] --> S
    R["Clearance Dijkstra Router\n(src/physics/routing.py)"] --> S
    S --> A["Telemetry, Voronoi & Arches\n(src/analytics/)"]
    S --> CLI["CLI & Studies\n(src/cli.py, experiments.py)"]
    S --> WS["FastAPI / WebSocket Studio\n(src/visualization/)"]
    E["HERMES Archive (CC BY 4.0)\n(data/experimental/hermes/)"] --> EMP["Dual-Protocol Evaluator\n(src/empirical.py)"]
    S --> EMP
    A --> OUT["JSON / CSV / DXF / SVG / Plots"]
```

## Quick Start

Requires **Python 3.10+**. Node.js is optional and used only for editor tests.

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\crowdsafe.exe --version
.\.venv\Scripts\crowdsafe.exe serve --port 8001
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
crowdsafe --version
crowdsafe serve --port 8001
```

Open **http://127.0.0.1:8001/** (`python -m src.cli` works identically to
`crowdsafe`). No JavaScript build step, API key, or external service is needed.

### Docker

```bash
docker build -t crowdsafe-physics:0.3.0 .
docker run --rm -p 127.0.0.1:8000:8000 crowdsafe-physics:0.3.0
```

> **Security note:** `crowdsafe serve` is a single-user local research tool
> without authentication. Always bind to `127.0.0.1` on untrusted networks; see
> [SECURITY.md](SECURITY.md).

## Run Your First Simulation & Export Results

```bash
crowdsafe presets
crowdsafe simulate --preset hfv_canonical_room --agents=30 --duration=20 --output outputs/example
```

Or run the lightweight laptop reproducibility experiment (~13 s, compares
baseline vs. an unoptimized asymmetric pillar across seeds `[7, 19]` and checks
bitwise deterministic replay):

```bash
python examples/reproduce_quick.py --output outputs/reproduce-quick
```

In a reference run on Python 3.14 (`13.08 s`, `deterministic_replay_match: true`),
the unoptimized pillar `(6.1, 4.45, R=0.42)` lowered mean RMET from `8.06 s` to
`7.40 s` (`−8.14%`) while *raising* mean peak pressure from `10,378 N/m` to
`11,035 N/m` (`+6.33%`) — illustrating why optimization and held-out checks
matter.

![CAD topology editor with Poisson preview, gates, and Dijkstra routing vectors](docs/images/scenario.jpg)

## Scientific Methodology & Honest Validation

CrowdSafe-Physics implements the 2-D HFV (2000) force law with optional
Johansson–Helbing–Shukla (2007) angular vision weighting
(`anisotropy_lambda ∈ [0, 1]`, default `1.0` = isotropic):

$$m_i \dot{\mathbf{v}}_i = \frac{m_i(v_i^0\mathbf{e}_i^0 - \mathbf{v}_i)}{\tau} + \sum_{j\neq i}\left[w(\lambda,\varphi_{ij}) A e^{(r_{ij}-d_{ij})/B} + k g(r_{ij}-d_{ij})\right]\mathbf{n}_{ij} + \sum_{j\neq i}\kappa g(r_{ij}-d_{ij})\Delta v_{ji}^t \mathbf{t}_{ij} + \sum_W \mathbf{f}_{iW}$$

Physical elastic compression and tangential sliding friction remain strictly
reciprocal for all values of `lambda`.

### Dual-Protocol HERMES Benchmark (2009)

Evaluated against Forschungszentrum Jülich's HERMES bottleneck trajectories
([doi:10.34735/ped.2009.6](https://doi.org/10.34735/ped.2009.6),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Regenerate with
`crowdsafe empirical`.

![HERMES dual-protocol validation figure showing causal local forecast RMSE and macroscopic throat flow scaling](outputs/empirical/hermes_validation.png)

| Held-out run | Width | Forecasts | Calib. causal SFM RMSE (m) | Same-radius iso. HFV (m) | Const. velocity (m) | Stationary (m) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ao-300-400` | 3.0 m | 737 | 0.223 | 0.403 | **0.117** | 0.167 |
| `ao-440-400` | 4.4 m | 659 | 0.213 | 0.371 | **0.128** | 0.237 |

- **Short-horizon limit:** Constant-velocity extrapolation outperforms SFM over
  `0.5 s` (`0.117 / 0.128 m` vs. `0.223 / 0.213 m` RMSE). Calibrating `A` and
  `lambda` improves substantially over same-radius uncalibrated isotropic HFV
  (`0.403 / 0.371 m`), yet does not beat inertial extrapolation at `0.5 s`.
- **Macroscopic throat flow `Q(b)` (`y = 6.2 m`, 3 seeds):** Overall MAPE across
  `2.4–5.0 m` is **11.66%** (train `12.39%`, validation `10.57%`). Wide `5.0 m`
  openings remain under-predicted (`−25.8%`) due to the 60-agent synthetic
  reservoir vs. ~350 real participants.
- **No contact-force data:** HERMES measures trajectories only; injury and
  crushing proxies remain unvalidated.

See [docs/SCIENTIFIC_VALIDATION.md](docs/SCIENTIFIC_VALIDATION.md) and
[docs/EMPIRICAL_FINDINGS.md](docs/EMPIRICAL_FINDINGS.md) for full details.

![HERMES validation studio panel](docs/images/evidence.jpg)

## Known Limitations

- Soft-disk agents omit body rotation, falls, wheelchair dynamics, and static
  Coulomb friction.
- Archived `outputs/data/` and `PAPER.md` predate `v0.3.0` steering, routing,
  and numerical fixes; rerun benchmarks before comparing with current output.
- Building-network simulation uses a separate directed capacity model without
  density-speed coupling, CFD, smoke transport, or toxic-dose physics.
- See [docs/MODEL_STATUS.md](docs/MODEL_STATUS.md) for the complete list.

## Verification

```bash
python -m pip check
python -m pytest -q
node --test tests/test_exit_editor.cjs
python scripts/check_docs.py
python -m pip wheel --no-deps . --wheel-dir dist
```

## Contributing & Roadmap

Contributions in physics verification, empirical benchmarks, performance
(spatial neighbor structures), accessibility, and packaging are welcome. See
[CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md),
[GOVERNANCE.md](GOVERNANCE.md), and the six-month plan in
[ROADMAP.md](ROADMAP.md).

## Documentation Index

Start at [docs/README.md](docs/README.md):

- [Usage guide](docs/USAGE_GUIDE.md) · [Studio navigation](docs/STUDIO_GUIDE.md) · [Scenario editor](docs/SCENARIO_EDITOR.md)
- [Scientific validation](docs/SCIENTIFIC_VALIDATION.md) · [Empirical findings](docs/EMPIRICAL_FINDINGS.md) · [Reproducibility](docs/REPRODUCIBILITY.md)
- [Math & physics tutorial](MATH_AND_PHYSICS_TUTORIAL.md) · [Archived manuscript](PAPER.md) · [Release checklist](docs/RELEASE_CHECKLIST.md)
- [Changelog](CHANGELOG.md) · [Support](SUPPORT.md) · [Security](SECURITY.md)

## Citation, License & Attribution

- **Code & documentation:** [MIT License](LICENSE) (see `LICENSE` for copyright notice).
- **HERMES dataset (`data/experimental/hermes/`):** Separate third-party data
  under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) by Seyfried,
  Boltes, Holl, Rupprecht & Winkens (Forschungszentrum Jülich / University of
  Wuppertal), [doi:10.34735/ped.2009.6](https://doi.org/10.34735/ped.2009.6).
  See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and
  [data/experimental/hermes/README.md](data/experimental/hermes/README.md).
- **Citation:** See [CITATION.cff](CITATION.cff) and [AUTHORS.md](AUTHORS.md).
  Model reference: Helbing, Farkas & Vicsek (2000), *Simulating dynamical
  features of escape panic*, Nature 407, 487–490,
  [doi:10.1038/35035023](https://doi.org/10.1038/35035023).
