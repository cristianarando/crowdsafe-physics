# Model scope and scientific limitations

## Implemented (v0.3)

The 2-D engine implements HFV social, elastic and frictional contact forces with
optional Johansson–Helbing–Shukla (2007) angular vision weighting
(`anisotropy_lambda` in `[0, 1]`, default `1.0` = isotropic HFV; physical elastic
compression and friction remain strictly reciprocal). Initial placement supports
both legacy deterministic `lattice` mode and natural non-overlapping `poisson`
blue-noise placement across multiple rectangular `spawn_zones`.

Spatial instrumentation adds exact bounded **Steffen–Seyfried (2010) Voronoi**
personal-space density (`src/analytics/voronoi.py`, with clipped circular
fallback for `N < 4` or collinear configurations), virtual **Measurement Gates**
(`measurement_lines`) with interpolated crossing flux, and **ROI Measurement
Areas** (`measurement_areas`) feeding a live **Fundamental Diagram**
($\rho\text{–}v$ and $\rho\text{–}J_s$ overlaid against Weidmann 1993).
Topology exports to **AutoCAD R12 `.DXF`** and vector **`.SVG`** via
`POST /api/export-cad`, with seeded placement previews via `POST /api/preview-spawn`.

The desktop-style CAE workbench (Graphite Dark default / Paper Light toggle)
combines a hierarchical Model Explorer tree, dense two-column property sheet,
2D Architectural Plan & orbitable **2.5D Isometric 3D** viewports, two-tone
anatomical avatars with gait phase, **Voronoi+DEM** polygons, vertical scalar
colorbar, replay/A-B post-processing, Sobol sensitivity, Differential Evolution,
sequential Monte Carlo, HERMES dual-protocol validation, and the separate
multi-floor capacity network solver.

## Interpretation limits

- HERMES local forecasts perform worse than constant velocity; see
  [empirical findings](EMPIRICAL_FINDINGS.md). Centered initial velocity uses future
  observations, so this is a retrospective evaluation.
- Full evacuation and contact loads lack independent empirical validation.
  Load references in N/m are not validated injury probabilities.
- Group attraction and queue penalties are heuristic, not independently calibrated.
- Pareto ranking uses sample means without uncertainty in dominance. Seed intervals
  quantify simulation variability, not model bias. Small Sobol budgets require
  convergence checks; sequential stopping has repeated-checking coverage limits.
- Route reachability is conservative near grid resolution and does not guarantee
  physical evacuation. Generalized arch detection is a contact-graph heuristic
  and does not verify static mechanical equilibrium.
- No polygon/CAD outer boundaries, ORCA/JuPedSim adapter, physical 3-D stairs,
  wheelchair dynamics, CFD, fire transport or toxic-dose calculation is implemented.

The next scientific priorities are independent multi-site flow/force benchmarks,
ablation of steering/anisotropy models, and larger held-out evaluation ensembles.
Archived benchmark values in PAPER.md predate aperture/routing revisions and
must be regenerated before drawing conclusions about the current engine.
