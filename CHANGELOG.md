# Changelog

All notable changes to CrowdSafe-Physics are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Set `SimulationConfig(spatial=False)` to replay dense trajectories or
  `spatial=True` to request tree queries. Saved configurations record the
  selection. Automatic selection remains the default.

### Fixed

- Honor NumPy boolean overrides in neighbor searches and retain near-contact
  candidates when single-precision positions are paired with double-precision radii.

### Changed

- Use spatial neighbor searches for pair forces and local density in large
  crowds (256 or more active agents). The force cutoff bounds neglected
  social repulsion by 1e-8 N per agent per evaluation. Small crowds retain
  the dense calculation. See the [numerical limits](docs/MODEL_STATUS.md#spatial-neighbor-evaluation).

## [0.3.0] - 2026-12-23

Consolidated `v0.3` CAE workbench release (commit `5ed7bb0`) followed by
scientific, empirical, packaging, security, testing, and governance hardening.

### Added

- Desktop-style 3-pane CAE workbench (`Model & Sim`, `CAD Topology`,
  `Post-Processor`, `Parametric Studies`, `HERMES Validation`, `Network Solver`)
  with Graphite Dark / Paper Light toggle, anatomical 2D and orbitable 2.5D
  Isometric renderers, vertical colorbar, and live Fundamental Diagram vs.
  Weidmann (1993).
- Optional Johansson–Helbing–Shukla (2007) angular vision weighting
  (`anisotropy_lambda` in `[0, 1]`, default `1.0` for isotropic HFV) on social
  repulsion while keeping physical contact and friction strictly reciprocal.
- Generalized four-wall contact-arch candidate detection, SFPE/Fruin telemetry
  (`t50`, `t90`, `t95`, `specific_flow_rate`, `fruin_los`, per-exit counts),
  multi-zone blue-noise Poisson & lattice spawning, virtual measurement gates
  (`measurement_lines` with `net_count`), ROI measurement areas
  (`measurement_areas`), bounded Steffen–Seyfried (2010) Voronoi density,
  AutoCAD R12 `.DXF` / `.SVG` export, and Differential Evolution study mode.
- Dual-protocol HERMES empirical validation (Protocol A causal past-only local
  forecast with same-radius ablation and symmetric ADE/FDE baselines; Protocol B
  3-seed throat-plane `Q(b)` scaling with unbiased `(n-1)/Δt` estimator).
- Lightweight laptop reproducibility experiment
  (`examples/reproduce_quick.py`, `examples/configs/quick_bottleneck.json`),
  `Dockerfile` / `.dockerignore`, and `scripts/check_docs.py`.
- Open-source governance suite (`SECURITY.md`, `CODE_OF_CONDUCT.md`,
  `SUPPORT.md`, `GOVERNANCE.md`, `ROADMAP.md`, `AUTHORS.md`), GitHub issue/PR
  templates, `CODEOWNERS`, cross-platform CI matrix with isolated wheel smoke
  testing, and manual benchmark workflow.
- `tests/test_scientific_invariants.py`, `tests/test_rimea_verification.py`, and
  `tests/test_security_and_dx.py`.
- Exact analytical 2-D segment-to-segment and pillar clearance checks in
  `Router.visible`, scrambled QMC `scipy.stats.qmc.Sobol` sampling in
  `sensitivity()`, and residual-checked adaptive Velocity Verlet endpoint
  iteration (up to 5 iterations, tolerance `1e-10 m/s`, empty-array safe).
- Colorblind-safe **Viridis** and **Cividis** colormaps (persisted locally) and
  WAI-ARIA arrow-key/Home/End navigation across studio mode tabs and nested
  tabs; `[tool.ruff]` configuration in `pyproject.toml`.
- Dynamic benchmark date lookup in `src/reporting.py` and idle WebSocket
  keepalive skipping redundant Voronoi/force packet generation.
- CLI `--version` / `-V`, `crowdsafe empirical` subcommand, and building
  presets in `crowdsafe presets`.

### Fixed

- Sub-picometer pair distance unit-normal inflation and negative anisotropic
  social force risk; clamped `cos(phi)` and normalized headings in
  `pair_forces`; fixed 2D `(N, 1)` speed broadcast in `desired_force`.
- 2× wall force double-counting at shared L/T-junction segment vertices in
  `boundary_forces`; oriented exterior walls counter-clockwise so exact on-wall
  perpendicular fallbacks point strictly inward on all four walls.
- Velocity Verlet clamp isolation (clamping one agent no longer overwrites
  unclamped agents' positions) and eliminated redundant `initial_force` call.
- Near-wall/jamb `Router` stall recovery returning `[0, 0]` zero headings under
  compression in multi-exit and baffled rooms.
- Exact closed-form circle–rectangle intersection area in
  `local_crowd_densities` (removing corner double-subtraction error) and
  eliminated mid-exit ghost-mirror Voronoi density spikes (`14+ ped/m²`).
- Multi-zone spawn overlap checks, `_allocate_zone_counts` overflow when fixed
  counts exceed `n_agents`, negative/bool `seed` and `dt >= 2*tau` validation,
  censored-run final arch state recording, and FIFO merge ordering +
  `in_transit` conservation reporting in `src/building.py`.
- Strict past-only crowd membership (no `t+8` survival filter on simulated
  neighbors), exact 16 Hz 128-step snapshots, downstream target reversal, and
  throat-plane measurement in `src/empirical.py`; updated HERMES CC BY 4.0
  license URI.
- Holdout-seed feasibility leakage in `design_search`, cooperative cancellation
  and custom-room safety in `optimize_pillar` / `evolutionary_search`,
  `pareto_front` edge cases, and zero-division guards in `experiments.py`.
- Web security & robustness: CSWSH WebSocket `Origin` check, HTTP security
  headers, `/api/export-cad` geometry/state bounds, strict integer validation,
  `job_lock` synchronization, FastAPI `lifespan` cancellation, off-loop
  `packet()` serialization, and DOM XSS escaping in `workspace.js`,
  `extensions.js`, and `editor.js`.
- Version drift unified to `0.3.0`; removed `pytest`/`httpx` from runtime
  `requirements.txt` into `[project.optional-dependencies].dev`; fixed
  `--preset` CLI override parsing (`--agents=N`, `--method`); enforced UTF-8
  file I/O.
- Fixed vacuous causal leakage test in `tests/test_scientific_upgrades.py` to
  actually perturb future frames.

### Changed

- Behavioral and numerical fixes change simulation outputs slightly relative to
  earlier archived runs (`outputs/data/`, `PAPER.md`); rerun benchmarks before
  comparing against current behavior. See [model status](docs/MODEL_STATUS.md).

## [0.1.0] - 2026-10-28

Initial public release of CrowdSafe-Physics (commit `b98a0e9`).

- Vectorized 2-D Helbing–Farkas–Vicsek social-force engine with exact
  wall/pillar geometry, semi-implicit Euler and generalized Velocity Verlet
  integrators, radial pressure telemetry, contact-graph arch candidates,
  differential-evolution pillar optimization, and CLI/FastAPI studio.
- Bundled third-party HERMES bottleneck dataset (`data/experimental/hermes/`,
  CC BY 4.0) and initial retrospective evaluation.
- Historical synthetic benchmark archive (`outputs/data/`, `outputs/figures/`,
  `PAPER.md`).
