# Source and design audit

- OpenTelemetry Demo architecture: https://opentelemetry.io/docs/demo/architecture/
- Scenario metadata: https://github.com/open-telemetry/opentelemetry-demo/blob/main/src/flagd/demo.flagd.json (upstream blob recorded in export: f06e4ef2f561726c6ddb7019fd05282167a48585).
- Source simulation contains a subset of documented components and reference edges, not actual trace topology. No external code or dataset is copied.
- Data source is a reproducibly generated local fixture: 70,365 rows, 70,500 expected, 135 intentionally omitted; no external auth/rate limits. Fixed seed 2027; source hash pinned; schema and declared signal registry enforced.
- Distinction from a generic monitoring dashboard: chronological calibration; common eligible service windows; exact SQL vs Python counts and incident delay; cross-engine numerical verification; measured computational cost; explicit missingness and documented provenance. It is a benchmark and methodological audit, not a novel detector or first-of-kind project.
- Main risks: dependency or platform variations (locked versions, tolerance), stale or malformed feeds (blocking gates), unavailable upstream infrastructure (pinned offline fixture), label uncertainty (unknown non-target/recovery), CPU cost of Isolation Forest (timings, bounded inputs).
