# Release Checklist (v0.3.0)

Use this checklist before tagging or publishing a GitHub Release. Never create
remote tags or publish releases without explicit maintainer sign-off.

## Version & Metadata Consistency

- [ ] `src/__init__.py` (`__version__`) matches release version (`0.3.0`).
- [ ] `pyproject.toml` (`[project].version`) matches release version (`0.3.0`).
- [ ] `CITATION.cff` (`version`, `date-released`) matches release version and date.
- [ ] `src/visualization/web_app.py` (`FastAPI` and `/health`) reads `__version__`.
- [ ] `CHANGELOG.md` has a dated section `[0.3.0] - 2026-12-23` listing only
      verified changes.
- [ ] `THIRD_PARTY_NOTICES.md` includes CC BY 4.0 license URL for HERMES data.

## Automated & Local Verification

- [ ] `python -m pip check` exits `0`.
- [ ] `python -m pytest -q` passes with zero failures.
- [ ] `node --test tests/test_exit_editor.cjs` passes (`6/6`).
- [ ] `python scripts/check_docs.py` exits `0` (all links & AST anchors valid).
- [ ] `python examples/reproduce_quick.py --output outputs/reproduce-quick`
      reports `deterministic_replay_match: true`.
- [ ] `python -m pip wheel --no-deps . --wheel-dir dist` produces
      `crowdsafe_physics-0.3.0-py3-none-any.whl` containing HTML/JS/CSS assets.
- [ ] Isolated wheel smoke test runs outside the repository root (`--version`,
      `presets`, `simulate`).
- [ ] Remote GitHub Actions CI (`tests.yml`) passes on Ubuntu (3.10, 3.12),
      Windows (3.12), and macOS (3.12).

## Repository Hygiene

- [ ] `git status` is clean; no temporary outputs, credentials, or private
      drafts are tracked.
- [ ] Tag is created only on the merged `main` commit
      (`git tag -a v0.3.0 -m "CrowdSafe-Physics v0.3.0"`).
- [ ] Attach wheel artifact and SHA-256 checksum to the GitHub Release draft.
- [ ] Review release notes to verify zero overstated claims ("production-ready",
      "fully validated", "injury prevention") and explicit mention of known
      limitations.
