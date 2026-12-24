# Scientific Validation & Verification Summary

CrowdSafe-Physics treats computational verification (does the code solve the
stated equations cleanly?) and empirical validation (how closely do simulated
quantities match human experimental data?) as distinct obligations.

**Scope statement:** CrowdSafe-Physics is an exploratory research and
educational workbench. It is **not** certified for architectural life-safety
compliance, building-code approval, crowd-crushing injury prediction, or
operational emergency management.

## 1. Governing Equations Implemented

For each active pedestrian $i$ of mass $m_i$ (default `80 kg`) and disk radius
$r_i$ (default uniform in `[0.28, 0.32] m`):

$$m_i \frac{d\mathbf{v}_i}{dt} = \frac{m_i(v_i^0 \mathbf{e}_i^0 - \mathbf{v}_i)}{\tau} + \sum_{j \neq i} \mathbf{f}_{ij} + \sum_W \mathbf{f}_{iW}$$

- **Pair interaction (`src/physics/forces.py`):**
  $$\mathbf{f}_{ij} = \left[ w(\lambda, \varphi_{ij}) A e^{(r_{ij}-d_{ij})/B} + k g(r_{ij}-d_{ij}) \right] \mathbf{n}_{ij} + \kappa g(r_{ij}-d_{ij}) \left[(\mathbf{v}_j - \mathbf{v}_i)\cdot \mathbf{t}_{ij}\right] \mathbf{t}_{ij}$$
  where $g(z)=\max(z,0)$, $\mathbf{n}_{ij}=(\mathbf{x}_i-\mathbf{x}_j)/d_{ij}$,
  $\mathbf{t}_{ij}=(-n_{ij,y}, n_{ij,x})$, and
  $w(\lambda,\varphi_{ij}) = \lambda + (1-\lambda)\frac{1+\cos\varphi_{ij}}{2}$
  with $\cos\varphi_{ij} = \operatorname{clip}(-\mathbf{n}_{ij}\cdot\hat{\mathbf{e}}_i^0, -1, 1)$.
  This adapts Johansson–Helbing–Shukla (2007) angular weighting onto circular
  HFV distances using the desired/routed unit heading $\hat{\mathbf{e}}_i^0$
  (avoiding the $\mathbf{v}_i=\mathbf{0}$ singularity at rest/jams).
- **Newton's third law split:** At $\lambda=1$ (isotropic default), all pair
  terms satisfy $\mathbf{f}_{ij}=-\mathbf{f}_{ji}$. At $\lambda<1$, social
  repulsion is intentionally non-reciprocal active perception, while elastic
  compression and tangential sliding friction remain strictly reciprocal.
- **Boundaries (`src/physics/geometry.py`, `src/physics/forces.py`):** Exact
  clipped point-to-segment and circle-surface distances with duplicate-vertex
  suppression at shared L/T-junction segment endpoints and inward-oriented
  exterior wall fallbacks.
- **Time integration (`src/physics/integrator.py`):** Semi-implicit Euler
  ($O(\Delta t)$) and residual-checked generalized Velocity Verlet (up to 5
  fixed-point endpoint iterations stopping at residual `<= 1e-10 m/s`;
  $O(\Delta t^2)$ on smooth forces, **not** symplectic under velocity-dependent
  friction; shares explicit stability limit $\gamma\Delta t \le 2$).
- **Exact routing visibility (`src/physics/routing.py`):** `Router.visible`
  uses exact analytical 2-D segment-to-segment intersection/distance checks and
  exact point-to-segment pillar clearance checks rather than sampled
  `linspace` checks.
- **Global sensitivity (`src/analytics/research.py`):** Scrambled
  quasi-Monte Carlo `scipy.stats.qmc.Sobol` sampling feeds Saltelli
  first-order and Jansen total-order estimators.
- **Spatial metrics (`src/analytics/telemetry.py`, `src/analytics/voronoi.py`):**
  Exact closed-form circle–rectangle intersection area for local kernel density,
  bounded Steffen–Seyfried (2010) Voronoi density (excluding mid-exit points
  from boundary mirroring to prevent ghost-mirror spikes), SFPE-aligned
  specific flow, Fruin (1971) LoS bands, signed/unsigned virtual gates, and
  generalized four-wall contact-graph arch-candidate detection.

## 2. Automated Verification Invariants

Executed on every pull request in `tests/test_forces.py`,
`tests/test_integrator.py`, `tests/test_routing.py`,
`tests/test_arch_and_telemetry.py`, `tests/test_scientific_upgrades.py`,
`tests/test_scientific_invariants.py`, and `tests/test_rimea_verification.py`:

- Sub-picometer pair separation ($0 < d_{ij} < 10^{-12}$ m) preserves unit
  normals and nonnegative anisotropic social load.
- Contact reciprocity (`compression + friction`) holds to machine tolerance
  under arbitrary $\lambda \in [0, 1]$, and social asymmetry matches
  $w(\varphi_{ij})/w(\varphi_{ji})$ analytically.
- Shared L-junction corners yield single-vertex wall load (no 2× doubling),
  and on-wall fallbacks point strictly inward on all four exterior walls.
- Tangential sliding friction power is strictly nonpositive.
- Velocity Verlet clamping isolates unclamped agents bit-for-bit, and
  harmonic-oscillator refinement confirms $O(\Delta t^2)$ Verlet vs.
  $O(\Delta t)$ Euler scaling.
- `Router` recovers non-zero headings for agents pushed against walls/jambs
  while continuing to return `None` for completely walled-off regions.
- Local kernel corner area matches dense quadrature within `0.5%`.
- Mid-exit agents do not induce Voronoi ghost-mirror spikes (`14+ ped/m²`).
- Causal HERMES sample builder is invariant to future-frame `x` perturbations
  (while legacy centered-velocity samples are verified to leak `t+4`).
- Multi-floor network conservation satisfies
  `evacuated + sum(occupants) + in_transit == agents` at every logged row, with
  FIFO merge dispatch.
- RiMEA-inspired verification scenarios (`tests/test_rimea_verification.py`)
  confirm free-walking speed accuracy, 90° baffle navigation, exit-width flow
  monotonicity, symmetric two-exit congestion balancing, and qualitative
  density-dependent slowdown.
- Exact `Router.visible` checks handle wall crossing, endpoint grazing, and
  parallel clearance accurately; scrambled QMC `Sobol` runs warning-free for
  both power-of-2 and non-power-of-2 sample budgets.

## 3. Empirical Evaluation Summary (HERMES, 2009)

Full tables, methodology, and raw machine-readable outputs live in
[EMPIRICAL_FINDINGS.md](EMPIRICAL_FINDINGS.md) and
[`../outputs/empirical/hermes_report.json`](../outputs/empirical/hermes_report.json).

- **Protocol A (strictly causal 0.5 s local forecast, held-out widths 3.0 &
  4.4 m):** Calibrated anisotropic SFM achieves `0.223 m` / `0.213 m` RMSE
  (down from `0.403 m` / `0.371 m` same-radius uncalibrated isotropic HFV and
  `0.490 m` / `0.442 m` uncalibrated panic `r=0.20`). However, **constant
  velocity outperforms SFM** (`0.117 m` / `0.128 m` RMSE; `0.058 m` / `0.064 m`
  ADE) over this short 0.5 s inertial window. This unfavorable result is
  retained transparently.
- **Protocol B (3-seed macroscopic throat-plane `Q(b)` scaling, `y = 6.2 m`,
  unbiased `(n_mid-1)/(q80-q20)`):** Mean absolute percentage error across all
  five widths (`2.4–5.0 m`) is **`11.66%`** (`12.39%` train, `10.57%`
  validation), closely matching `2.4–4.4 m` and under-predicting `5.0 m`
  (`−25.8%`) where a 60-agent synthetic pool provides a shallower upstream
  reservoir than the ~350-person HERMES trial.
- **No force validation:** HERMES contains trajectories only; no physical
  contact-force sensors were deployed, so `N/m` radial loads and the
  `1,600 N/m` exposure proxy remain unvalidated operationally.

## 4. Key Unresolved Limitations

1. Soft-disk overlapping collisions lack body rotation, shoulder anisotropy,
   falls, and Coulomb static friction.
2. Archived `outputs/data/` and `PAPER.md` predate `v0.3.0` steering, routing,
   and bug fixes and should be regenerated with larger ensembles before drawing
   new conclusions.
3. No RiMEA standard suite, external multi-site dataset validation, CFD/fire
   coupling, wheelchair dynamics, or 3-D physical stair mechanics are
   implemented yet.
4. Protocol A hits the lower boundary of its compact 6-point calibration grid,
   and Protocol B evaluates a separate prescribed parameter tuple without
   independent train/validation refitting.
