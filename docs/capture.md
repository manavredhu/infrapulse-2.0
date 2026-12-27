# Local, read-only capture contract

The portable default is simulated. Docker was unavailable during creation, so no official OpenTelemetry Demo experiment was run. The five upstream-inspired scenario identifiers are adHighCpu, emailMemoryLeak, paymentFailure, productCatalogLockContention and kafkaQueueProblems. These are provenance identifiers only. Do not run resource-exhaustion scenarios on shared or third-party services. The UI offers replay only, never remote controls.

The optional adapter reads a **literal loopback** Prometheus endpoint, with no redirects or proxies. For future authorized benign local lab measurements, use the same manifest structure as data/fixture/manifest.json, but set the run source_kind to captured_lab_snapshot and use actual UTC second timestamps and operator-declared benign incident annotations. A plan must include capture_provenance.demo_commit (immutable commit or image digest), signals, runs and queries (one explicitly verified range query per registered metric, already aggregated to one series per service), plus service_label if different from service_name. The adapter deliberately does not guess metric names or label schemas. Confirm units match data.UNITS; exclude forecasted/fabricated values. Onset, fault end, recovery and split boundaries must align to the step. Source rows must meet the baseline coverage gate, and captured tails cannot be stale. Nonfinite returned samples are recorded as omissions; duplicates and off-grid values block.

After verifying the local plan, read historical measurements only:
```
uv run --locked --offline infrapulse capture --prometheus http://127.0.0.1:9090 --plan local-plan.json --out outputs/capture
uv run --locked --offline infrapulse reproduce --input outputs/capture --out outputs/captured-report
```
A mock Prometheus matrix is tested in the suite. A live server and actual-incident capture have not been independently verified.
