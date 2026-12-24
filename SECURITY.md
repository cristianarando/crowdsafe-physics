# Security Policy

## Supported Versions

CrowdSafe-Physics is a local research and educational tool. Security fixes are
applied on the default branch (`main`) and in the latest minor release.

| Version | Supported |
| --- | --- |
| `0.3.x` | Yes |
| `< 0.3.0` | No |

## Deployment Model

The web studio (`crowdsafe serve`) binds to `127.0.0.1` by default and has **no
authentication or multi-tenant isolation**. It is designed for local single-user
research on a trusted workstation. Do not expose the server directly to the
public internet without an authenticated reverse proxy, TLS termination, and
network-level rate limiting.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for suspected security
vulnerabilities (including Cross-Site WebSocket Hijacking, DOM XSS, denial of
service, or unsafe file/path handling).

Instead, report vulnerabilities privately through GitHub's private vulnerability
reporting on the repository (`Security` → `Advisories` → `Report a vulnerability`):
https://github.com/cristianarando/crowdsafe-physics/security/advisories/new

Include:

- A description of the issue and potential impact.
- Steps or a minimal payload to reproduce the behavior.
- The version (`crowdsafe --version`), Python version, and operating system.

Reports are reviewed by the sole maintainer on a best-effort basis; no fixed
response-time SLA is promised. Once verified and fixed, a coordinated note will
be published in `CHANGELOG.md` and the release notes.

## Scope Notes

- Physical modeling limitations and scientific inaccuracies are **not** security
  vulnerabilities; report those with the **Scientific Validation** issue form.
- Third-party datasets under `data/experimental/hermes/` are retained unchanged
  from Forschungszentrum Jülich under CC BY 4.0.
