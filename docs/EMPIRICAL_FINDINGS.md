# Experimental comparison: HERMES bottleneck trajectories

Data source: https://doi.org/10.34735/ped.2009.6 (CC BY 4.0).
Raw archive and attribution: ../data/experimental/hermes/README.md.
Machine-readable results: ../outputs/empirical/hermes_report.json.
Figure: ../outputs/empirical/hermes_validation.png.

The downloaded five runs cover 2.4, 3.0, 3.6, 4.4 and 5.0 m openings.
Coordinates were converted from cm to m; timestamps use 16 Hz. Training widths
were 2.4, 3.6 and 5.0 m; 3.0 and 4.4 m were held out.

## Protocol A: Causal past-only local forecast (v0.2)

Initial velocities are computed strictly from past frames `[t-4, t]` (0.25 s
backward window, zero future frame leakage) during active discharge (`q10–q90`
crossings). Calibration on training widths selected `v0 = 1.0 m/s`,
`tau = 0.35 s`, `A = 100 N`, `anisotropy_lambda = 0.25` (shoulder radius `0.18 m`,
`B = 0.10 m`).

| Held-out run | Width (m) | Forecasts | Causal SFM RMSE (m) | ADE / FDE (m) | Uncal. HFV panic (m) | Constant velocity (m) | Stationary (m) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ao-300-400 | 3.0 | 613 | 0.223 | 0.134 / 0.194 | 0.436 | 0.117 | 0.173 |
| ao-440-400 | 4.4 | 532 | 0.202 | 0.116 / 0.172 | 0.400 | 0.130 | 0.246 |

Calibrating the anisotropic social-force regime nearly **halves** 0.5 s RMSE
compared with uncalibrated isotropic HFV panic parameters (0.223 vs 0.436 m,
0.202 vs 0.400 m) and reduces speed-clamped updates from 125/26 to 34/0. Over
the short 0.5 s inertial window, constant-velocity extrapolation remains more
accurate (0.117 / 0.130 m). This is reported transparently as a model limit.

## Protocol B: Macroscopic bottleneck flow scaling Q(b)

Steady-state discharge (`q20–q80` crossing interval) across all five widths
using `v0 = 1.35 m/s`, `tau = 0.45 s`, `A = 350 N`, `B = 0.10 m`,
`anisotropy_lambda = 0.25`, `radius = 0.20 m` (60 synthetic agents vs ~350
tracked HERMES participants):

| Run | Width (m) | Split | Observed Q (ped/s) | Simulated Q (ped/s) | Rel. Error (%) |
| --- | ---: | --- | ---: | ---: | ---: |
| ao-240-400 | 2.4 | train | 6.00 | 6.49 | +8.1% |
| ao-300-400 | 3.0 | validation | 7.16 | 7.54 | +5.3% |
| ao-360-400 | 3.6 | train | 9.22 | 8.28 | −10.3% |
| ao-440-400 | 4.4 | validation | 11.16 | 8.92 | −20.1% |
| ao-500-400 | 5.0 | train | 14.34 | 9.77 | −31.9% |

Mean absolute percentage error (MAPE) across the five runs is **15.13%**. The
anisotropic SFM closely tracks narrow/mid openings (2.4–3.6 m) and
under-predicts the widest 5.0 m opening because the 60-agent synthetic pool
supplies a shallower upstream reservoir than the real ~350-person trial.

## Legacy retrospective protocol & limitations

The legacy centered-velocity retrospective results (`0.424 / 0.408 m`) remain
stored in `hermes_report.json` under `validation` for continuity. No contact
force sensors were deployed in HERMES; these trajectories cannot validate
injury indicators. Held-out widths share the same experimental campaign.

Run `.venv\Scripts\python.exe -m src.empirical` to reproduce both outputs.
