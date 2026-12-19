# CrowdSafe-Physics

**Design a scenario. Inspect the dynamics. Measure the outcome.**

A local research studio for pedestrian dynamics and evacuation experiments.
Build rooms, explore contact mechanics, replay trajectories and compare scenarios
using reproducible Python simulations.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB)
![Code license](https://img.shields.io/badge/Code-MIT-087f78)

![Live simulation with telemetry and run inspector](docs/images/simulation.jpg)

## Explore the studio

| Workspace | Purpose |
| --- | --- |
| Model & Sim | Full-window 3-pane CAE workbench (Model Explorer tree, 2D Plan & orbitable **2.5D Isometric 3D** viewport with anatomical two-tone avatars & animated gait, **Voronoi+DEM** polygons, vertical colorbar, dense two-column property sheet, live **Fundamental Diagram** vs Weidmann 1993). |
| CAD Topology | Interactive CAD editor with multi-zone **Poisson blue-noise** & lattice spawning, live initial-agent preview, virtual **Measurement Gates** & **ROI Areas**, Dijkstra route-field validation, and **AutoCAD R12 `.DXF` / `.SVG`** export. |
| Post-Processor | Frame replay scrubber, trajectory & velocity layers, agent inspector sparklines and synchronized A/B frame comparison. |
| Parametric Studies | Common-seed A/B & sweeps, form-based Sobol sensitivity, SciPy Differential Evolution & Pareto search, Monte Carlo precision stopping and CSV/MD/JSON exports. |
| HERMES Validation | Dual-protocol HERMES empirical validation (causal past-only local forecast + macroscopic Q(b) flow scaling) and RMET speed calibration with parity plot. |
| Network Solver | Visual multi-floor schematic network editor with structured node/link/population/visibility tables and evacuation curves. |

Use the collapsible sidebar, inspector tabs and tool finder (Ctrl+K) to navigate.
Product text and documentation are in English.

## Run locally

Requires **Python 3.10 or newer**. Run from the repository root.

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m src.cli serve --port 8001
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m src.cli serve --port 8001
```

Open **http://127.0.0.1:8001/**. Keep the terminal running; stop with Ctrl+C.
The default port without `--port` is 8000. No JavaScript build, API key or database
is required. Installation includes `uvicorn[standard]` for WebSocket support.

## Your first experiment

1. In **Model & Sim**, choose a scenario preset or adjust Desired speed and Crowd size in **Properties**, then press **Run**.
2. Press **Pause** (or Space) to inspect the state; click any pedestrian to inspect its kinematics in **Properties → Entity**.
3. Open **CAD Topology** to edit a draft. Click twice for walls, gates, ROI areas or spawn zones; press **Preview Agents** and **Validate Routes**, then **Apply → Solver**.
4. Open **Post-Processor** for the single-run replay viewport, overlay toggles and synchronized A/B frame comparison. Capture A before resetting for an A/B comparison.
5. In **Parametric Studies**, save settings as A and B (or choose a factor sweep, Sobol sensitivity, Differential Evolution or Monte Carlo), use distinct seeds and identical horizons.
6. Open **Results & Archive** to inspect plots and export CSV, Markdown or JSON. Completed studies persist in `outputs/studies`.

![Scenario editor and exact geometry controls](docs/images/scenario.jpg)

Navigation preserves drafts and the live run. Reloading/reconnecting starts a
new simulation: export scenarios and recordings first. The UI starts with 40
agents, a 1.2 m exit, a 0.0015 s timestep and a 120 s horizon.

## Scientific scope

This is an **exploratory research tool**. The 2-D engine implements HFV social, elastic and frictional forces plus optional Johansson–Helbing–Shukla (2007) forward-weighted anisotropic social vision (`anisotropy_lambda` in `[0, 1]`, default `1.0` for isotropic HFV), two integrators, seeded population variation, clearance-aware grid routing, and generalized four-wall contact-arch detection.

Telemetry adds SFPE-aligned metrics (`t50`, `t90`, `t95`, `specific_flow_rate` in `ped/(m·s)`, boundary-clipped local kernel density in `ped/m²`, Fruin Level of Service `A–F`, and per-exit crossing counts). Full evacuation and contact loads still lack independent empirical validation; the 1,600 N/m load reference is not a validated injury threshold.

The HERMES benchmark includes both a strictly causal past-only local forecast evaluation (0.25 s backward velocity, active discharge q10–q90) and a macroscopic steady-state Q(b) flow scaling comparison across widths 2.4–5.0 m alongside the legacy retrospective evaluation. Read [model limitations](docs/MODEL_STATUS.md) and [empirical findings](docs/EMPIRICAL_FINDINGS.md).

![Experimental evidence and transparent evaluation limitations](docs/images/evidence.jpg)

## CLI and verification

With the virtual environment active (or use its Python path on Windows):

```bash
python -m src.cli simulate --agents 40 --speed 2 --duration 60 --output outputs/example
python -m src.cli --help
python -m pytest -q
node --test tests/test_exit_editor.cjs
```

Node.js is needed only for editor tests. CI runs Python/editor tests, dependency
checks and a wheel build. Choose separate output folders to preserve experiments.

The [manuscript](PAPER.md), [benchmark summary](outputs/data/benchmark_summary.json)
and [figures](outputs/README.md) describe historical synthetic experiments before
current steering revisions. Rerun before comparing with current behavior:

```bash
python -m src.cli benchmark --agents 60 --dt 0.0015 --duration 90 --iterations 3 --population 4 --train-seeds 7 11 --seeds 19 23 31 --output outputs/new-benchmark
python -m src.cli plots --output outputs/new-benchmark
```

A full benchmark can take substantial time. `python -m src.empirical` regenerates
the HERMES comparison from the included attributed data. `python -m src.reporting`
regenerates BENCHMARK_REPORT.md, PAPER.md and the tutorial source index from the
archived default outputs, preserving this curated README.

## Documentation

Start at the [documentation index](docs/README.md).

- [User guide](docs/USAGE_GUIDE.md), [studio navigation](docs/STUDIO_GUIDE.md) and [scenario editor](docs/SCENARIO_EDITOR.md).
- [Analysis and calibration](docs/ANALYSIS_GUIDE.md), [research modules](docs/RESEARCH_MODULES.md).
- [Math and physics tutorial](MATH_AND_PHYSICS_TUTORIAL.md) and [archived manuscript](PAPER.md).
- [Contributing](CONTRIBUTING.md), [changelog](CHANGELOG.md) and [GitHub publishing](docs/PUBLISHING.md).

## License and attribution

Code and documentation: [MIT](LICENSE). HERMES data: **CC BY 4.0**, with separate
attribution in [third-party notices](THIRD_PARTY_NOTICES.md) and the
[dataset README](data/experimental/hermes/README.md). See [CITATION.cff](CITATION.cff).

Model reference: Helbing, Farkas & Vicsek (2000), *Simulating dynamical features
of escape panic*, Nature 407, 487–490, [doi:10.1038/35035023](https://doi.org/10.1038/35035023).
