# Contributing to CrowdSafe-Physics

Thank you for helping improve CrowdSafe-Physics! Please review our
[Code of Conduct](CODE_OF_CONDUCT.md), [documentation index](docs/README.md),
and [model limitations](docs/MODEL_STATUS.md) before opening a pull request.

All repository code, tests, issues, pull requests, and documentation are
written in professional English.

## Development Environment

Requires **Python 3.10+**. Node.js (optional, recommended) is used for the
JavaScript exit-editor tests.

```bash
python -m venv .venv
source .venv/bin/activate        # On Windows: .\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

Run the standard verification suite locally before submitting changes:

```bash
python -m pip check
python -m pytest -q
node --test tests/test_exit_editor.cjs
python scripts/check_docs.py
python -m pip wheel --no-deps . --wheel-dir dist
```

## Coding Standards

- Follow clear, modular Python with SI units and array shapes documented in
  public docstrings (`positions: (N, 2)` in meters, forces in Newtons).
- Explain broadcasting semantics beside nontrivial NumPy tensor operations.
- Always pass `encoding="utf-8"` when reading or writing text files so behavior
  stays consistent across Windows, Linux, and macOS.
- Validate untrusted HTTP/WebSocket inputs explicitly and escape interpolated
  strings before writing HTML in the browser client.

## Scientific Contribution Standards

- State the physical question, equations, and units before modifying a force
  law, router, integrator, or metric.
- Include an independent analytic or invariant-based unit test (e.g., Newton's
  third law for contact terms, exact geometry, conservation, or convergence
  order). An attractive animation is **not** a physical validation.
- Document modified model assumptions explicitly in `docs/MODEL_STATUS.md` and
  `CHANGELOG.md`, and flag changes that affect comparability with archived
  benchmarks in `PAPER.md` or `outputs/`.
- Keep evaluation honest: never fabricate completion times at a censoring
  horizon, never leak held-out seeds or future frames into prediction features,
  and always report unfavorable baseline comparisons transparently.

## Dataset Contributions

- Do not commit datasets without clear redistribution rights and verifiable
  provenance.
- Retain raw files unmodified, store checksums, document unit conversions, and
  distinguish third-party licenses from the repository's MIT code license in
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) (including license URLs such
  as CC BY 4.0).

## Documentation Changes

- Keep links relative and valid; verify with `python scripts/check_docs.py`.
- If you move or rename Python functions indexed by
  `MATH_AND_PHYSICS_TUTORIAL.md`, regenerate the index with
  `python -m src.reporting` (or update the tutorial index script carefully while
  preserving `README.md`).

## Pull Request Review & Release Process

- Open one focused pull request per coherent change using
  `.github/PULL_REQUEST_TEMPLATE.md` and Conventional Commit messages
  (`fix(physics): ...`, `feat(dx): ...`, `test(ci): ...`, `docs(...): ...`).
- All CI checks (Linux, Windows, macOS, doc check, and isolated wheel smoke
  test) should pass before merge.
- Releases follow Semantic Versioning (`MAJOR.MINOR.PATCH`), synchronized
  across `src/__init__.py`, `pyproject.toml`, `CITATION.cff`, and
  `CHANGELOG.md`, verified against `docs/RELEASE_CHECKLIST.md`.

## Licensing

The MIT license ([LICENSE](LICENSE)) applies to project code and documentation.
Contributions must have compatible provenance. Primary scientific reference:
Helbing, Farkas, and Vicsek, *Nature* 407, 487–490 (2000),
https://doi.org/10.1038/35035023.
