# Support

CrowdSafe-Physics is an independent, volunteer-maintained open-source research
project. There is no commercial support desk or guaranteed response-time SLA.

## Before Opening an Issue

1. Check the [documentation index](docs/README.md) and
   [user guide](docs/USAGE_GUIDE.md).
2. Confirm your environment meets the requirements (`Python >= 3.10`) and run:
   ```bash
   crowdsafe --version
   python -m pip check
   ```
3. Search [existing issues](https://github.com/cristianarando/crowdsafe-physics/issues)
   to see whether the question or bug is already documented.

## Where to Ask

- **Installation, usage, or bug reports:** Open an issue using the matching
  template in `.github/ISSUE_TEMPLATE/`.
- **Mathematical discrepancies, validation checks, or empirical benchmarks:**
  Use the **Scientific Validation** issue form.
- **Documentation gaps or unclear equations:** Use the **Documentation** issue
  form.
- **Security vulnerabilities:** Follow [SECURITY.md](SECURITY.md) rather than
  posting publicly.

When reporting a simulation issue, always attach the exact command, seed,
configuration JSON, `crowdsafe --version`, Python version, OS, and observed
vs. expected behavior.
