"""Immutable Parquet input and experiment registry."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

SCHEMA = pa.schema(
    [
        ("run_id", pa.string()),
        ("timestamp", pa.int64()),
        ("service", pa.string()),
        ("metric", pa.string()),
        ("value", pa.float64()),
    ]
)
SCENARIOS = [
    ("cpu", "adHighCpu", "ad", "cpu_pct", "CPU saturation"),
    ("memory", "emailMemoryLeak", "email", "memory_mib", "Memory growth"),
    ("error", "paymentFailure", "payment", "error_pct", "Payment errors"),
    ("latency", "productCatalogLockContention", "product-catalog", "latency_ms", "Tail latency"),
    ("queue", "kafkaQueueProblems", "queue", "queue_lag", "Queue lag"),
]
SERVICES = {
    "frontend-proxy": (0, 0),
    "frontend": (1, 0),
    "checkout": (2, 0),
    "ad": (2, -3),
    "recommendation": (2, -2),
    "cart": (2, 2),
    "currency": (2, 3),
    "product-catalog": (3, -2),
    "payment": (3, -1),
    "email": (3, 0),
    "shipping": (3, 1),
    "queue": (3, 2),
    "quote": (4, 1),
    "fraud-detection": (4, 2),
    "accounting": (4, 3),
    "cache": (3, 3),
}
EDGES = [
    ("frontend-proxy", "frontend"),
    ("frontend", "ad"),
    ("frontend", "cart"),
    ("frontend", "currency"),
    ("frontend", "checkout"),
    ("frontend", "shipping"),
    ("frontend", "product-catalog"),
    ("frontend", "recommendation"),
    ("checkout", "currency"),
    ("checkout", "cart"),
    ("cart", "cache"),
    ("checkout", "payment"),
    ("checkout", "email"),
    ("checkout", "queue"),
    ("checkout", "product-catalog"),
    ("checkout", "shipping"),
    ("shipping", "quote"),
    ("recommendation", "product-catalog"),
    ("queue", "fraud-detection"),
    ("queue", "accounting"),
]
UNITS = {
    "request_rate": "spans/s",
    "latency_ms": "ms",
    "error_pct": "%",
    "cpu_pct": "%",
    "memory_mib": "MiB",
    "queue_lag": "messages",
}
SIGNALS = {s: ["request_rate", "latency_ms", "error_pct"] for s in SERVICES}
SIGNALS["ad"].append("cpu_pct")
SIGNALS["email"].append("memory_mib")
SIGNALS["queue"] = ["queue_lag"]
SIGNALS["cache"] = ["request_rate", "latency_ms"]
SEED = 2027
STEP = 15
WINDOW = 30


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
        newline="\n",
    )


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def topology():
    return {
        "schema_version": 1,
        "kind": "documented_reference",
        "source": "https://opentelemetry.io/docs/demo/architecture/",
        "note": "Selected documented Demo components and dependency edges. Coordinates are layout only; no measured traces or propagation.",
        "nodes": [
            {
                "id": s,
                "name": s.replace("-", " ").title(),
                "tier": x,
                "lane": y,
                "kind": "infrastructure" if s in {"cache", "queue"} else "service",
            }
            for s, (x, y) in SERVICES.items()
        ],
        "edges": [{"source": a, "target": b} for a, b in EDGES],
    }


def fixture(folder: Path):
    """Generate synthetic independent scenario runs; not actual Demo measurements."""
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    rows, runs = [], []
    first = 1798387200
    n = 300
    for k, (scenario, flag, target, signal, title) in enumerate(SCENARIOS):
        start = first + k * 86400
        onset, end, recovery = start + 205 * STEP, start + 250 * STEP, start + 260 * STEP
        run = {
            "id": scenario,
            "scenario": scenario,
            "flag": flag,
            "title": title,
            "target": target,
            "signal": signal,
            "start": start,
            "train_end": start + 100 * STEP,
            "test_start": start + 160 * STEP,
            "end": start + n * STEP,
            "onset": onset,
            "fault_end": end,
            "recovery_end": recovery,
            "step": STEP,
            "source_kind": "controlled_lab_simulation",
            "note": "Artificial time series; controlled target signal only. Not captured Demo telemetry.",
        }
        runs.append(run)
        for si, (service, metrics) in enumerate(SIGNALS.items()):
            for metric in metrics:
                center, spread = {
                    "request_rate": (25 + 4 * si, 3),
                    "latency_ms": (42 + 2 * si, 4),
                    "error_pct": (0.8, 0.16),
                    "cpu_pct": (25, 2.5),
                    "memory_mib": (180, 4),
                    "queue_lag": (5, 1),
                }[metric]
                # AR(1) and deterministic periodic baseline; independent RNG across series.
                noise = np.empty(n)
                noise[0] = rng.normal()
                for i in range(1, n):
                    noise[i] = 0.45 * noise[i - 1] + rng.normal(0, 0.89)
                vals = center + spread * (noise + 0.32 * np.sin(np.arange(n) / 16 + si))
                if target == service and metric == signal:
                    f = np.arange(45)
                    effect = (
                        7 * spread * np.ones(45)
                        if scenario in {"cpu", "error", "latency"}
                        else spread * (1 + 0.35 * f)
                    )
                    vals[205:250] += effect
                vals = np.clip(vals, 0, 99.9 if metric.endswith("_pct") else 1e12)
                for i, val in enumerate(vals):
                    # Deterministically omitted samples outside the labelled incident.
                    if (i + si * 7 + k * 13) % 139 == 0 and i >= 160 and not 205 <= i < 260:
                        continue
                    rows.append(
                        {
                            "run_id": scenario,
                            "timestamp": start + i * STEP,
                            "service": service,
                            "metric": metric,
                            "value": float(val),
                        }
                    )
    # Canonical per-series order, Parquet codec and row groups pinned.
    rows.sort(key=lambda r: (r["run_id"], r["service"], r["metric"], r["timestamp"]))
    pq.write_table(
        pa.Table.from_pylist(rows, schema=SCHEMA),
        folder / "telemetry.parquet",
        compression="zstd",
        use_dictionary=True,
        row_group_size=8192,
    )
    meta = {
        "schema_version": 2,
        "source_kind": "controlled_lab_simulation",
        "seed": SEED,
        "source_note": "Deterministic offline simulation inspired by documented OTel scenario names. No measured cloud data.",
        "signals": SIGNALS,
        "runs": runs,
        "sha256": sha(folder / "telemetry.parquet"),
        "rows": len(rows),
    }
    write_json(folder / "manifest.json", meta)
    return meta


def validate_manifest(meta):
    if meta.get("schema_version") != 2 or meta.get("source_kind") not in {
        "controlled_lab_simulation",
        "captured_lab_snapshot",
    }:
        raise ValueError("Unsupported manifest version/source")
    signals = meta.get("signals")
    if not isinstance(signals, dict) or not signals or len(signals) > 40:
        raise ValueError("Invalid signal registry")
    for s, metrics in signals.items():
        if (
            not isinstance(s, str)
            or not s
            or len(s) > 80
            or not isinstance(metrics, list)
            or not metrics
            or len(metrics) != len(set(metrics))
            or not set(metrics) <= set(UNITS)
        ):
            raise ValueError("Invalid source registry")
    runs = meta.get("runs")
    if not isinstance(runs, list) or not runs or len(runs) > 20:
        raise ValueError("Invalid experiment registry")
    seen = set()
    total = 0
    for r in runs:
        if (
            r.get("source_kind") != meta["source_kind"]
            or not isinstance(r.get("id"), str)
            or not r["id"]
            or r["id"] in seen
        ):
            raise ValueError("Invalid run identity/source")
        seen.add(r["id"])
        keys = (
            "start",
            "train_end",
            "test_start",
            "onset",
            "fault_end",
            "recovery_end",
            "end",
            "step",
        )
        if any(type(r.get(k)) is not int for k in keys):
            raise ValueError("Noninteger time boundary")
        a, b, c, d, e, f, g, step = (r[k] for k in keys)
        if not (0 < a < b < c <= d < e <= f < g and 5 <= step <= 300 and g - a <= 86400):
            raise ValueError("Invalid experiment temporal order")
        if any((x - a) % step for x in (b, c, d, e, f, g)) or min(b - a, c - b, g - c) // step < 40:
            raise ValueError("Unaligned grid or short split")
        if r.get("target") not in signals or r.get("signal") not in signals[r["target"]]:
            raise ValueError("Target signal not in registry")
        if not all(isinstance(r.get(k), str) and r[k] for k in ("scenario", "flag", "title")):
            raise ValueError("Missing scenario metadata")
        total += (g - a) // step * sum(map(len, signals.values()))
    if total > 500_000:
        raise ValueError("Grid exceeds 500,000 observations")
    if meta["source_kind"] == "captured_lab_snapshot" and not meta.get("capture_provenance"):
        raise ValueError("Missing capture provenance")
    return total
