# Model scope and scientific limitations

## Implemented (`v0.3.0`)

The 2-D engine implements Helbing–Farkas–Vicsek (2000) social, elastic, and
frictional contact forces with optional Johansson–Helbing–Shukla (2007)
angular vision weighting (`anisotropy_lambda` in `[0, 1]`, default `1.0` =
isotropic HFV; applied to circular-distance social repulsion using desired or
routed unit headings, while elastic compression and friction remain strictly
reciprocal). Initial placement supports deterministic `lattice` and blue-noise
`poisson` placement across multiple rectangular `spawn_zones` with pairwise
non-overlap verification.

Spatial instrumentation provides exact closed-form circle–rectangle local
kernel density (`src/analytics/telemetry.py`), bounded **Steffen–Seyfried
(2010) Voronoi** personal-space density (`src/analytics/voronoi.py`, with
mid-exit exclusion and consistent polygon fallback for `N < 4` or collinear
layouts), virtual **Measurement Gates** (`measurement_lines`, reporting both
unsigned `count` and signed `net_count`), and **ROI Measurement Areas**
(`measurement_areas`) feeding a live **Fundamental Diagram** (vs. Weidmann
1993). Topology exports to **AutoCAD R12 `.DXF`** and vector **`.SVG`** via
`POST /api/export-cad` (bounded to interactive geometry limits), with seeded
previews via `POST /api/preview-spawn`.

Routing uses an 8-neighbor Dijkstra clearance grid (`0.25 m` spacing) with a
near-wall line-of-sight recovery fallback so compressed agents do not stall at
zero heading. Generalized contact-graph arch-candidate detection supports all
four explicit exit walls (`left`, `right`, `top`, `bottom`).

The desktop-style CAE workbench (Graphite Dark default / Paper Light toggle)
uses a top mode-tab bar (`Model & Sim`, `CAD Topology`, `Post-Processor`,
`Parametric Studies`, `HERMES Validation`, `Network Solver`), hierarchical Model
Explorer tree, property sheet, 2D Plan & orbitable 2.5D Isometric viewports,
Voronoi+DEM overlays, Sobol sensitivity, Differential Evolution (with
cooperative cancellation and custom-room safety), sequential Monte Carlo,
dual-protocol HERMES validation, and a separate multi-floor capacity network
solver (`src/building.py`, with FIFO merge dispatch and `in_transit`
conservation reporting).

## Spatial neighbor evaluation

By default, at 256 or more active agents, the pair force and local density kernels
use a SciPy `cKDTree` if the central 80% of coordinates on either axis
span more than twice the respective query radius. Trimming the outer
10% at each end keeps a few outliers from triggering an expensive tree
search for a compact crowd. This heuristic only selects the algorithm.
Both paths include all agents. The tree can still be slower for clusters
with many outliers.
Set `SimulationConfig.spatial` to `False` for dense evaluation or `True` for tree
queries whenever at least two agents remain. The default is `None` (automatic).
The same keyword works on `total_forces`, `pair_forces` and `local_crowd_densities`.

For a crowd of size `n > 1`, let `R` be the largest current body radius
and `ε = 1e-8 N`. The force search radius in meters is
`2R + B log(max(1, A(n−1)/ε))`. Beyond it, each exponential repulsion is
at most `ε/(n−1)` and the angular weight cannot increase that force.
The triangle inequality therefore bounds the omitted force on each
pedestrian by `ε` per evaluation, before floating-point roundoff. Contact
and sliding terms are retained in full. Density uses its own kernel radius,
including points on the circle and the original boundary clipping.

For positions below double precision, the tree query includes a relative
margin of four machine epsilons of the position type. This retains candidates
whose distance rounds down in the dense calculation near contact, particularly
when social repulsion is disabled. The overlap calculation is unchanged.

The bound applies to instantaneous forces. Small differences can accumulate
in trajectories, so [replay in dense mode](USAGE_GUIDE.md#replay-a-dense-trajectory)
when comparing with archived runs that evaluated all pairs. The public force
tensors still require quadratic space.

## Interpretation limits

- **HERMES local forecasts perform worse than constant velocity.** Under the
  strictly causal Protocol A, calibrated SFM achieves `0.223 / 0.213 m` RMSE
  versus `0.117 / 0.128 m` for constant-velocity extrapolation over `0.5 s`.
  See [empirical findings](EMPIRICAL_FINDINGS.md). The legacy centered-velocity
  protocol (`0.422 / 0.408 m`) is retained strictly for audit continuity and
  peeks `+4` frames ahead.
- **No validated injury or life-safety claims.** Full evacuation and contact
  loads lack independent empirical validation. Load references in `N/m` and the
  `1,600 N/m` exposure proxy are not validated injury probabilities or clinical
  thresholds.
- **Heuristics and small budgets.** Group attraction and queue penalties are
  heuristic, not independently calibrated. Pareto ranking uses sample means
  without uncertainty in dominance. Seed intervals quantify simulation
  variability, not model bias. Small Sobol budgets use crude uniform MC and
  require convergence checks; sequential stopping has repeated-checking
  coverage limits.
- **Geometric and solver approximations.** Route reachability is conservative
  near grid resolution and does not guarantee physical evacuation. Generalized
  arch detection is a contact-graph heuristic and does not verify static
  mechanical equilibrium. Velocity Verlet uses up to 5 residual-checked
  fixed-point corrector iterations (`<= 1e-10 m/s`, not symplectic under
  friction; explicit stability still requires `gamma * dt <= 2`).
  Building-network links use token-bucket admission initialized to zero tokens
  (first departure waits `~1/capacity`) with no density-speed coupling or
  spillback.
- **Out of scope:** No polygon/CAD outer boundaries, ORCA/JuPedSim adapter,
  physical 3-D stairs, wheelchair dynamics, body rotation, Coulomb static
  friction, CFD, fire transport, or toxic-dose calculation is implemented.

## Next priorities

See [ROADMAP.md](../ROADMAP.md) for the six-month plan, including regenerating
archived `PAPER.md` / `outputs/data/` under `v0.3.0`, scaling the HERMES `Q(b)`
reservoir to ~350 agents, and benchmarking larger scenes.
