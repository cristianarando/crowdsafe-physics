## Summary

<!-- Briefly describe what this pull request changes and why. -->

## Type of Change

- [ ] Bug fix (`fix`)
- [ ] New feature (`feat`)
- [ ] Scientific / numerical change (`physics` / `empirical`)
- [ ] Performance improvement (`perf`)
- [ ] Documentation (`docs`)
- [ ] Tests or CI (`test` / `ci`)

## Scientific & Reproducibility Checklist (if applicable)

- [ ] SI units, array shapes, and broadcasting behavior are documented in public docstrings.
- [ ] Any changed model assumption or numerical behavior is noted in `docs/MODEL_STATUS.md` and `CHANGELOG.md`.
- [ ] Independent analytic or invariant-based tests cover numerical changes.
- [ ] Training/held-out separation is preserved; unfavorable baseline results are retained.
- [ ] Third-party datasets retain original attribution and compatible licenses.

## Verification

Paste the commands run and their actual outcomes:

- [ ] `python -m pip check`
- [ ] `python -m pytest -q`
- [ ] `node --test tests/test_exit_editor.cjs` (if UI/editor touched)
- [ ] `python scripts/check_docs.py` (if docs/anchors touched)
- [ ] `python -m pip wheel --no-deps . --wheel-dir dist` (if packaging touched)

```text
# Test output summary
```
