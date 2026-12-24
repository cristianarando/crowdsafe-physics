# Research and Development Roadmap

This roadmap outlines realistic goals for the next six months. Dates and
priorities are targets for a volunteer-maintained open-source project, not
binding delivery commitments.

## Months 1–2: Packaging, Stability & Verification Baseline

- Publish formal `v0.3.0` release after remote cross-platform CI passes on
  Linux, Windows, and macOS.
- Regenerate the archived bottleneck benchmark (`PAPER.md` and
  `outputs/data/`) under the current `v0.3.0` steering, routing, and
  anisotropic engine with larger held-out seed ensembles (e.g., 20+ seeds).
- Evaluate migration from the top-level `src` import namespace to an installable
  `src/crowdsafe_physics/` package layout (planned as `v0.4.0`) with a
  backwards-compatibility shim and deprecation window.
- Introduce `ruff` formatting/linting checks and gradual `mypy` typing on core
  physics modules.

## Months 3–4: Scientific Validation & Performance

- Implement automated verification tests inspired by standard pedestrian
  dynamics test suites (e.g., fundamental diagram, cornering, bottleneck flow,
  and exit-choice sanity checks).
- Scale the macroscopic HERMES `Q(b)` benchmark reservoir from 60 synthetic
  agents to ~350 agents matching the real trial depth to test whether the
  −25.8% wide-door under-prediction at 5.0 m stems from reservoir starvation.
- Prototype spatial cell-list / `cKDTree` neighbor acceleration for pair forces
  and local density to support larger crowds (> 500 agents) while maintaining
  equivalence with the exact dense kernel for small `N`.
- Add residual-checked fixed-point iteration diagnostics for Velocity Verlet on
  damped contacts.

## Months 5–6: Accessibility, Community & Reproducible Artifacts

- Expand JavaScript and browser end-to-end tests covering CAD editing, replay
  scrubbing, and multi-floor network editing.
- Complete WAI-ARIA keyboard navigation across studio mode tabs and add
  colorblind-safe sequential colormaps (e.g., Viridis/Cividis).
- Add optional Jupyter/notebook tutorials demonstrating the Python API and
  reproducible HERMES comparisons.
- Prepare a clean PyPI release pipeline and container image publishing workflow
  once `crowdsafe_physics` namespace packaging is stabilized.
- Recruit external reviewers from pedestrian dynamics and scientific Python
  communities via documented `good first issue` and `scientific validation`
  backlog items.

## Explicit Non-Goals (Current Scope)

CrowdSafe-Physics does **not** aim to replace certified life-safety engineering
tools, fire/CFD solvers, or clinical injury models.
