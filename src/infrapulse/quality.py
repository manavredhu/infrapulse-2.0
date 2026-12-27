"""Blocking source gates and alignment checks; no silent imputation."""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

from .data import SCHEMA, read_json, sha, validate_manifest

ROOT = Path(__file__).resolve().parents[2]


class QualityError(ValueError):
    def __init__(self, report):
        self.report = report
        super().__init__("Quality gate blocked: " + ", ".join(report["blocking"]))


def sql(name):
    return (ROOT / "sql" / name).read_text(encoding="utf-8")


def records(con, query):
    cursor = con.execute(query)
    names = [x[0] for x in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def load(folder: Path):
    report = {"status": "BLOCKED", "blocking": [], "exceptions": {}}
    try:
        meta = read_json(folder / "manifest.json")
        expected = validate_manifest(meta)
        path = folder / "telemetry.parquet"
        digest = sha(path)
        report.update(input_sha256=digest, expected=expected, source_kind=meta["source_kind"])
        if digest != meta.get("sha256"):
            raise ValueError("input_sha256_mismatch")
        pf = pq.ParquetFile(path)
        if not pf.schema_arrow.equals(SCHEMA, check_metadata=False):
            raise ValueError("schema_mismatch")
        if not 0 < pf.metadata.num_rows <= 500_000 or pf.metadata.num_rows != meta.get("rows"):
            raise ValueError("row_count_mismatch_or_empty")
        table = pf.read()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        report["blocking"].append(str(exc))
        raise QualityError(report) from exc
    registry = meta["signals"]
    runs = {r["id"]: r for r in meta["runs"]}
    seen = set()
    previous = {}
    counts = Counter()
    last = {}
    exceptions = Counter()
    for row in table.to_pylist():
        rid, t, s, m, v = (row[k] for k in ("run_id", "timestamp", "service", "metric", "value"))
        if rid not in runs or s not in registry or m not in registry.get(s, []):
            exceptions["unknown_series"] += 1
            continue
        r = runs[rid]
        if t is None or not r["start"] <= t < r["end"] or (t - r["start"]) % r["step"]:
            exceptions["invalid_timestamp"] += 1
            continue
        key = (rid, s, m)
        full = (*key, t)
        if full in seen:
            exceptions["duplicate_key"] += 1
        seen.add(full)
        if key in previous and t <= previous[key]:
            exceptions["nonmonotonic_timestamp"] += 1
        previous[key] = t
        if v is None:
            exceptions["explicit_null"] += 1
        elif not math.isfinite(v):
            exceptions["nonfinite"] += 1
        elif v < 0 or v > 1e12 or (m.endswith("_pct") and v > 100):
            exceptions["physical_domain"] += 1
        else:
            split = (
                "train" if t < r["train_end"] else "calibration" if t < r["test_start"] else "test"
            )
            counts[(*key, split)] += 1
            last[key] = t
    for rid, r in runs.items():
        for s, metrics in registry.items():
            for m in metrics:
                for split, a, b in [
                    ("train", r["start"], r["train_end"]),
                    ("calibration", r["train_end"], r["test_start"]),
                ]:
                    count = counts[(rid, s, m, split)]
                    if count < 30 or count / ((b - a) // r["step"]) < 0.8:
                        exceptions["low_baseline_coverage"] += 1
                if (
                    meta["source_kind"] == "captured_lab_snapshot"
                    and last.get((rid, s, m), 0) < r["end"] - 3 * r["step"]
                ):
                    exceptions["stale_capture_tail"] += 1
    hard = [k for k, v in exceptions.items() if v and k != "explicit_null"]
    report.update(
        exceptions=dict(exceptions),
        blocking=sorted(hard),
        input_rows=table.num_rows,
        observed=sum(counts.values()),
        missing=expected - sum(counts.values()),
    )
    if hard:
        raise QualityError(report)
    report["status"] = "PASS_WITH_GAPS" if report["missing"] else "PASS"
    return meta, table, report


def stage(meta, table):
    con = duckdb.connect(":memory:", config={"threads": 1})
    try:
        con.register("observations", table)
        con.execute(sql("schema.sql"))
        for r in meta["runs"]:
            con.execute(
                "INSERT INTO experiments VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                [
                    r[k]
                    for k in (
                        "id",
                        "scenario",
                        "target",
                        "signal",
                        "start",
                        "train_end",
                        "test_start",
                        "onset",
                        "fault_end",
                        "recovery_end",
                        "end",
                        "step",
                    )
                ],
            )
        con.executemany(
            "INSERT INTO registry VALUES (?,?)",
            [(s, m) for s, metrics in meta["signals"].items() for m in metrics],
        )
        con.execute(sql("grid.sql"))
        return con
    except Exception:
        con.close()
        raise
