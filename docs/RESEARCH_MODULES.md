# Research modules and empirical evidence

All UI controls are English. Research jobs use the existing progress/cancel,
archive and export workflow. Configure a short pilot horizon before expensive
parameter sweeps. Increase it for conclusions about completed evacuation.

## Movement

HFV retains elastic and frictional forces. Social-only sets k=kappa=0, retaining
the same driving, exponential repulsion and routing. It can overlap and is not a
collision-free model. Groups are contiguous initial ID blocks; attraction toward
a visible centroid begins beyond 0.8 m and is capped at 160 N. Congestion cost is
distance plus weight × nearby agents / exit width, updated every 0.15 s, with
0.5 m hysteresis. These extensions are experimental behavioral assumptions.

## Global studies

Sobol jobs use independent uniform inputs, A/B sample matrices and A-with-B-column
hybrids. Saltelli first-order and Jansen total-order estimates are reported for
RMET, peak pair load and exposure, after averaging common-seed replicates. Small
budgets are for diagnostics; run multiple larger budgets to assess convergence.
Zero output variance produces null indices. This does not measure model bias.

Sequential Monte Carlo checks mean-RMET Student-t interval half-width after at
least four complete replicates. Censoring prevents early stopping. Repeated
checking is exploratory and does not provide fixed 95% simultaneous coverage.

Automatic geometry search draws one downstream circle per candidate from a
seeded RNG, rejects infeasible initialization/routes, and evaluates the sampled
set on training seeds. Only training Pareto candidates proceed to held-out
seeds. Baseline is included; it may dominate the obstacle designs. Geometry
effects do not establish code compliance or injury prevention.

## Open experimental data

Data: Forschungszentrum Jülich, HERMES bottleneck, DOI
https://doi.org/10.34735/ped.2009.6,
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Raw ZIP and metadata
are in `data/experimental/hermes/`. Source files are unmodified; the loader
converts cm to m in memory and uses `16 Hz` timestamps.

Reproduce: `crowdsafe empirical` (or `python -m src.empirical`). It writes
`outputs/empirical/hermes_report.json` and
`outputs/empirical/hermes_validation.png`.

The benchmark evaluates three protocols:

- **Protocol A (strictly causal past-only forecast):** Uses `[t-4, t]` backward
  velocities and past-only crowd membership across `128` steps (`0.5 s`, exact
  `16 Hz` snapshots). On held-out widths `3.0` / `4.4 m`, calibrated anisotropic
  SFM obtains `0.223 / 0.213 m` RMSE vs. `0.117 / 0.128 m` for constant
  velocity (which still outperforms SFM over `0.5 s`).
- **Protocol B (macroscopic throat-plane `Q(b)`):** Compares 3-seed synthetic
  bottleneck throat discharge (`y = 6.2 m`, unbiased `(n_mid - 1)/(q80 - q20)`)
  against observed HERMES discharge (`MAPE 11.66%` across `2.4–5.0 m`).
- **Legacy retrospective protocol:** Centered `±4` frame velocity (`0.422 /
  0.408 m` vs. `0.071 / 0.075 m` constant velocity), retained strictly for
  continuity and audit.

See [EMPIRICAL_FINDINGS.md](EMPIRICAL_FINDINGS.md) for full tables and limits.

## Building network

The network is a separate model with directed links, lengths (m), capacities
(persons/s), node floor metadata and population placement. Link admission uses a
token bucket initialized to `0` tokens (first departure waits `~1/capacity` s),
and waiting agents depart in FIFO order by `(ready_time, creation_index)`.
Stair links multiply walking speed by `stair_factor`. Visibility schedules use
entries `{"node":"lobby","time":30,"meters":5}`. Affected link speed is
multiplied by `visibility/10` in the `1–10 m` range; below `1 m` it closes.
Existing travelers stop on closed links. Telemetry logs `in_transit` alongside
node `occupants` so conservation holds at every row. No CFD, fire growth,
toxicity, density coupling or physical contact is included.
