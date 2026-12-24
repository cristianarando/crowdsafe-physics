# Governance

## Current Project Model

CrowdSafe-Physics is currently maintained by a single creator and maintainer:

- **Maintainer:** Cristian Arando (`@cristianarando`)

No external steering committee, institutional sponsor, or formal foundation
governs this repository today. This document reflects the actual project
structure and will be updated if additional maintainers join.

## Decision Making

- **Routine changes** (bug fixes, tests, documentation clarifications, minor
  ergonomic improvements) are reviewed and merged by the maintainer through
  pull requests.
- **Physics, force-law, and metric changes** require documented equations, SI
  unit checks, independent analytic or invariant tests, and explicit disclosure
  in `CHANGELOG.md` and `docs/MODEL_STATUS.md`.
- **Empirical benchmark revisions** must preserve unfavorable baseline results,
  separate training and held-out splits, and retain raw dataset attribution.

## Becoming a Contributor or Co-Maintainer

Anyone is welcome to open issues, reproduce benchmarks, improve documentation,
or submit pull requests following [CONTRIBUTING.md](CONTRIBUTING.md).

Contributors who demonstrate sustained, technically rigorous, and respectful
stewardship over multiple accepted pull requests may be invited by the
maintainer to become triagers or co-maintainers. Any governance expansion will
be recorded explicitly in this file and in `CODEOWNERS`.

## Conflict Resolution

Technical disagreements are resolved publicly on the relevant GitHub issue or
pull request using reproducible evidence, mathematical derivations, or unit
tests. Conduct issues are handled under [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
