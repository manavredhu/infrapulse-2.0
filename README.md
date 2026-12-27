# InfraPulse 2.0 — reproducible observability analytics

**Which anomaly detector identifies labelled service incidents with the fewest false alarms and lowest execution cost?**

> **Controlled lab simulation, not real OpenTelemetry captures.** The pinned Parquet fixture contains artificial, independent scenarios inspired by the OpenTelemetry Demo. No API keys or services are required. A read-only capture adapter supports future isolated local measurements.

![Detector benchmark](reports/roc-pr.png)

## Three findings from the pinned fixture

- **70,365 / 70,500 observations** (99.81% coverage); 135 missing observations remain missing. DuckDB, Polars and NumPy agree on all 70,500 window counts and numerical tolerances.
- **Isolation Forest** led held-out window F1 (**0.318**), recall 43.6%, FPR 4.35%, detecting 5/5 incidents with median detected delay 60 seconds. It still missed 127 positive windows.
- **Rolling MAD** achieved F1 **0.153** and detected 5/5 with median 0 s; it had 366 false alerts versus Isolation Forest's 294. Fast onset detection does not equal sustained incident detection.

[Decision memo (HTML)](reports/memo.html) · [Markdown memo](reports/memo.md) · [Verified export manifest](exports/manifest_sha256.json) · [Quality report](reports/quality.md)

## Quickstart — Python 3.12 + uv

```sh
uv sync --locked
uv run --locked --offline infrapulse reproduce --out outputs/run
uv run --locked --offline pytest -W error
```

First install downloads pinned dependencies; subsequent reproduction is offline. Windows PowerShell: use `python -m uv` in place of `uv` if uv is not on PATH. Choose a fresh output directory; existing results are never overwritten. Add `--skip-performance` for a faster deterministic validation (no Pareto plot for that run). Open `outputs/run/reports/memo.html` directly; all figures are embedded.

## Architecture

```text
Pinned Parquet + manifest  ────── optional read-only local Prometheus capture
          │
          ▼
  PyArrow schema + SHA-256 + domain gates
          │
          ▼
  DuckDB grid / SQL causal rolling windows ── cross-check Polars + NumPy
          │
          ▼
  Z-score | EWMA | MAD | Isolation Forest
          │
          ▼
  train → calibrate → held-out test → exact SQL/Python confusion + delay
          │
          ├── reports/  (Matplotlib, HTML, Markdown)
          ├── exports/  (typed, hashed JSON + runtime checksum)
          └── separate infrapulse-4d-ui repository, static visualization
```

### Methods and grain

A scalar observation is (run_id, timestamp, service, metric). A scored window is (run_id, timestamp, service, method). Five independent 300-slot runs, 15-second sampling, 100 train / 60 calibration / 140 test slots. For each method/service/run, the 95th percentile of calibration scores is the threshold; alarm if normalized score > 1. Rolling statistics exclude the current observation (30 prior slots, at least 20 valid), EWMA state updates after scoring, Isolation Forest fits complete train rows only. Statistical methods take maximum across registered signals; IForest learns joint features. Labels are operator-defined synthetic target-only fault windows; non-target fault and recovery are unknown, not falsely marked normal. Missing windows abstain, and denominator/abstentions are explicit. Metrics are micro-aggregated, not an average of scenario scores.

## Results at 1× calibrated threshold

| Detector | TP | FP | FN | TN | F1 | Recall | FPR | Detected | Median delay |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Z-score | 21 | 325 | 204 | 6426 | .074 | 9.3% | 4.81% | 5/5 | 0 s |
| EWMA | 19 | 360 | 206 | 6391 | .063 | 8.4% | 5.33% | 5/5 | 0 s |
| MAD | 49 | 366 | 176 | 6385 | .153 | 21.8% | 5.42% | 5/5 | 0 s |
| Isolation Forest | 98 | 294 | 127 | 6457 | .318 | 43.6% | 4.35% | 5/5 | 60 s |

All detectors have 6,976 eligible held-out windows, 49 abstentions. Median delay only includes detected incidents. Full ROC and PR curves are exported; the browser can explore thresholds without refitting. Do not tune a deployed threshold on these same test labels.

## Files
- `src/infrapulse/`: immutable input, validation, detectors, evaluation, timings, CLI.
- `sql/`: grain, grid, quality, prior-window calculations, exact confusion and delays.
- `data/fixture/`: pinned deterministic synthetic Parquet and experiment registry.
- `tests/`: corruption, leakage boundaries, missingness, capture contract, HEP and end-to-end tests.
- `exports/`, `reports/`: generated reviewable evidence; separate checksum for variable runtime.
- `docs/`: source, capture instructions, limitations, handoff.

## Reproduce / extend

```sh
uv run --locked --offline infrapulse fixture --out outputs/fixture
uv run --locked --offline infrapulse reproduce --input outputs/fixture --out outputs/rebuilt --skip-performance
```

Stable manifests match across repeated runs in the same locked environment. Data file hash and exact counts are checked; floating-point last bits and Parquet encodings may differ on other platforms. Compare core metrics/engine tolerances across OSes, not necessarily raw manifest bytes. Runtime is sampled in separate child processes; timing excludes shared SQL/Polars/NumPy preparation and includes detector fitting, scoring and calibration. Peak RSS is sampled, not an OS-guaranteed instantaneous peak.

Optional HEP integrity inspection (local flat numeric ROOT branch, no incident labels):
```sh
uv sync --locked --extra hep
uv run --locked --offline --extra hep infrapulse hep --input events.root --tree Events --branch mass --out outputs/hep.json
```

## Limitations
No organization endorsement, production telemetry, measured traces, verified causal propagation, real deployment precision, or independently sourced incident annotations. No real fault activation is included. Unbalanced labels and intentionally incomplete synthetic windows limit external generalization. See [capture notes](docs/capture.md). MIT project code; synthetic fixture generated by this project; documented topology credited to [OpenTelemetry Demo](https://opentelemetry.io/docs/demo/architecture/).

Security review: see [known dependency advisory and scope](docs/security.md).
