# Security review — 2026-12-27

This is a static read-only scientific demonstration, not a production cloud control plane. Data generation does not activate infrastructure faults. Input size, schema, hash, keys, ordering, domain, coverage and declared time grids are validated; output directories are write-once. Optional capture is read-only and restricted to a literal loopback HTTP Prometheus endpoint, no redirects or proxies. The browser rejects mismatched hashes, and contains no server write APIs or credentials.

Dependency audit: `uv audit --locked --no-dev --output-format json` evaluated 27 Python packages and reported **one advisory**, Pillow 13.0.0 (Matplotlib transitive dependency), GHSA-rr9w-vmjp-9cg9 / CVE-2026-137940. No fixed version was listed by the advisory as of the audit. The project generates PNG figures from numeric tables; it does not accept external images or invoke ImageMath division/modulo. Keep this documented and re-run the advisory scan before future publication/dependency updates. This is not a guarantee of absence of vulnerabilities.

Frontend `npm audit --omit=dev --json` reported 0 known vulnerabilities. Audits depend on advisory database coverage and may change.
