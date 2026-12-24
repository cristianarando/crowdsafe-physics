# Experimental comparison: HERMES bottleneck trajectories

Data source: https://doi.org/10.34735/ped.2009.6
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).
Raw archive and attribution: [dataset README](../data/experimental/hermes/README.md).
Machine-readable results: [`outputs/empirical/hermes_report.json`](../outputs/empirical/hermes_report.json).
Figure: [`outputs/empirical/hermes_validation.png`](../outputs/empirical/hermes_validation.png).

The five runs cover `2.4`, `3.0`, `3.6`, `4.4`, and `5.0 m` openings.
Coordinates are converted from cm to m in memory; timestamps use `16 Hz`.
Training widths were `2.4`, `3.6`, and `5.0 m`; `3.0` and `4.4 m` were held out.

## Protocol A: Strictly causal past-only local forecast

Initial positions and velocities use strictly past frames `[t-4, t]` (`0.25 s`
backward difference) for **all** agents present at `[t-4, t]`, with no future
survival filter on simulated neighbors. Integration runs `128` steps
(`dt = 0.5 / 128 s`), producing exact `16 Hz` intermediate snapshots at
`0.125`, `0.250`, `0.375`, and `0.500 s`. Downstream agents keep targeting
downstream (`min(y - 2.0, -1.5)`). Active-discharge frame selection
(`q10–q90` crossings) is post-hoc regime filtering applied after the trial and
never enters prediction features.

Calibration on the compact 6-point training grid selected `v0 = 1.0 m/s`,
`tau = 0.35 s`, `A = 100 N`, `anisotropy_lambda = 0.25` (shoulder radius
`0.18 m`, `B = 0.10 m`) — sitting on the lower edge of the searched grid.

| Held-out run | Width (m) | Forecasts | Calib. SFM RMSE / ADE / FDE (m) | Same-radius iso. HFV RMSE (m) | Uncal. panic `r=0.20` RMSE (m) | Const. velocity RMSE / ADE / FDE (m) | Stationary RMSE / ADE / FDE (m) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ao-300-400` | 3.0 | 737 | 0.223 / 0.134 / 0.194 | 0.403 | 0.490 | **0.117** / **0.058** / **0.101** | 0.167 / 0.096 / 0.150 |
| `ao-440-400` | 4.4 | 659 | 0.213 / 0.122 / 0.180 | 0.371 | 0.442 | **0.128** / **0.064** / **0.110** | 0.237 / 0.136 / 0.217 |

Key takeaways:

- **Overlap ablation:** Comparing same-radius uncalibrated isotropic HFV
  (`r=0.18, B=0.10, A=2000, lambda=1.0`, `0` clamps: `0.403 / 0.371 m`) against
  uncalibrated panic (`r=0.20, B=0.08, A=2000, lambda=1.0`: `0.490 / 0.442 m`,
  `109 / 34` clamps) isolates the radius/overlap effect (`~0.087 / 0.071 m`)
  from calibrating `A` and `lambda` (`0.403 → 0.223 m`, `0.371 → 0.213 m`).
- **Unfavorable baseline comparison:** Over the short `0.5 s` inertial window,
  constant-velocity extrapolation remains substantially more accurate
  (`0.117 / 0.128 m` RMSE vs. `0.223 / 0.213 m`). This is reported openly as a
  model limitation.
- **Clamped updates:** `20` total (`16` valid) on `ao-300-400`, `0` on
  `ao-440-400`.

## Protocol B: Macroscopic throat-plane flow scaling `Q(b)`

Simulated discharge is measured directly at the bottleneck throat (`y = 6.2 m`)
via a virtual `MeasurementLine` across **3 seeds** (`[7, 11, 19]`), using the
unbiased fencepost estimator `(n_mid - 1) / (q80 - q20)` identically for both
observed HERMES and synthetic runs. Prescribed parameters: `v0 = 1.35 m/s`,
`tau = 0.45 s`, `A = 350 N`, `B = 0.10 m`, `anisotropy_lambda = 0.25`,
`radius = 0.20 m`, `60` synthetic agents vs. `~350` tracked HERMES participants.
Protocol B evaluates this prescribed parameter tuple without refitting on
train/validation splits.

| Run | Width (m) | Split | Observed Q (ped/s) | Simulated Q mean ± SD (ped/s) | 95% CI (ped/s) | Rel. Error (%) |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| `ao-240-400` | 2.4 | train | 5.97 | 6.31 ± 0.25 | [5.68, 6.94] | +5.7% |
| `ao-300-400` | 3.0 | validation | 7.12 | 7.82 ± 0.13 | [7.50, 8.15] | +9.8% |
| `ao-360-400` | 3.6 | train | 9.18 | 8.66 ± 0.02 | [8.61, 8.72] | −5.6% |
| `ao-440-400` | 4.4 | validation | 11.10 | 9.84 ± 0.38 | [8.90, 10.79] | −11.3% |
| `ao-500-400` | 5.0 | train | 14.27 | 10.59 ± 0.39 | [9.62, 11.55] | −25.8% |

Overall MAPE across all five widths is **11.66%** (train MAPE **12.39%**,
validation MAPE **10.57%**). The widest `5.0 m` opening remains under-predicted
(`−25.8%`) because `60` synthetic agents supply a shallower upstream reservoir
than the real `~350`-person trial.

## Legacy retrospective protocol & limitations

The legacy centered-velocity retrospective results (`0.422 / 0.408 m` vs.
constant velocity `0.071 / 0.075 m`, `27 / 0` clamps) remain stored in
`hermes_report.json` under `validation` for continuity. They peek `+4` frames
ahead to compute initial velocity and must not be treated as causal forecasts.

Additional limitations:

- Repeated predictions draw from overlapping tracked individuals across frames,
  so errors are not statistically independent.
- Assumed shoulder radius (`0.18 m` causal / `0.20 m` legacy) ignores body
  orientation from head-tracked coordinates.
- No contact-force sensors were deployed in HERMES; these trajectories cannot
  validate injury or crushing indicators.
- Held-out widths share the same experimental campaign, not an independent site.

Run `crowdsafe empirical` (or `python -m src.empirical`) on Windows, Linux, or
macOS to regenerate both outputs.
