"""Read-only Prometheus capture. No flag mutation or remote URL."""

from __future__ import annotations

import json
import math
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

import pyarrow as pa
import pyarrow.parquet as pq

from .data import SCHEMA, sha, validate_manifest, write_json


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Redirect refused")


def loopback(url):
    p = urlsplit(url)
    if (
        p.scheme != "http"
        or p.hostname != "127.0.0.1"
        or p.port is None
        or p.username is not None
        or p.password is not None
        or p.path not in {"", "/"}
        or p.query
        or p.fragment
    ):
        raise ValueError("Use a literal loopback URL such as http://127.0.0.1:9090")
    return f"http://127.0.0.1:{p.port}"


def fetch(base, query, r):
    url = (
        loopback(base)
        + "/api/v1/query_range?"
        + urlencode(
            {
                "query": query,
                "start": r["start"],
                "end": r["end"] - r["step"],
                "step": r["step"],
                "timeout": "15s",
            }
        )
    )
    with build_opener(ProxyHandler({}), NoRedirect()).open(
        Request(url, headers={"Accept": "application/json"}), timeout=20
    ) as res:
        raw = res.read(16_000_001)
    if len(raw) > 16_000_000:
        raise ValueError("Response exceeds bound")
    return json.loads(raw)


def normalize(payload, metric, run, registry, label):
    if (
        payload.get("status") != "success"
        or payload.get("data", {}).get("resultType") != "matrix"
        or payload.get("warnings")
    ):
        raise ValueError("Prometheus matrix unsuccessful or warnings present")
    expected = {s for s, metrics in registry.items() if metric in metrics}
    seen = set()
    rows = []
    omitted = 0
    for item in payload["data"]["result"]:
        s = item["metric"].get(label)
        if s not in expected:
            continue
        if s in seen:
            raise ValueError("Multiple series per service: aggregate explicitly")
        seen.add(s)
        previous = None
        for ts, raw in item["values"]:
            if type(ts) not in (int, float) or not math.isfinite(ts) or int(ts) != ts:
                raise ValueError("Invalid timestamp")
            t = int(ts)
            if (
                not run["start"] <= t < run["end"]
                or (t - run["start"]) % run["step"]
                or (previous is not None and t <= previous)
            ):
                raise ValueError("Nonmonotonic, duplicate, or off-grid timestamp")
            previous = t
            v = float(raw)
            if not math.isfinite(v):
                omitted += 1
                continue
            rows.append(
                {"run_id": run["id"], "timestamp": t, "service": s, "metric": metric, "value": v}
            )
    if seen != expected:
        raise ValueError(f"Missing declared series: {sorted(expected - seen)}")
    return rows, omitted


def capture(base, plan, folder: Path, requester=fetch):
    base = loopback(base)
    if folder.exists():
        raise ValueError("Capture output already exists")
    meta = {**plan, "schema_version": 2, "source_kind": "captured_lab_snapshot"}
    meta["source_note"] = (
        "Local Prometheus capture; queries, image/commit and onset labels operator-declared. Not independently verified production data."
    )
    meta["capture_provenance"] = {**meta.get("capture_provenance", {}), "endpoint": base}
    if not meta["capture_provenance"].get("demo_commit"):
        raise ValueError("Provide Demo commit or immutable image digest")
    validate_manifest(meta)
    registry = meta["signals"]
    query = meta.get("queries", {})
    if set(query) != {m for ms in registry.values() for m in ms} or any(
        not isinstance(q, str) or not q or len(q) > 4000 for q in query.values()
    ):
        raise ValueError("Require explicit verified PromQL for each declared metric")
    label = meta.get("service_label", "service_name")
    rows = []
    omitted = 0
    for r in meta["runs"]:
        for metric, q in query.items():
            a, b = normalize(requester(base, q, r), metric, r, registry, label)
            rows.extend(a)
            omitted += b
    rows.sort(key=lambda r: (r["run_id"], r["service"], r["metric"], r["timestamp"]))
    folder.mkdir(parents=True)
    pq.write_table(
        pa.Table.from_pylist(rows, schema=SCHEMA),
        folder / "telemetry.parquet",
        compression="zstd",
        row_group_size=8192,
    )
    meta.update(rows=len(rows), sha256=sha(folder / "telemetry.parquet"), nonfinite_omitted=omitted)
    write_json(folder / "manifest.json", meta)
    return meta
