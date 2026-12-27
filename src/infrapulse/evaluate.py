"""Exact test labels, null abstention, service-window decisions and threshold curves."""

from __future__ import annotations

import numpy as np
import pyarrow as pa
from sklearn.metrics import (
    average_precision_score,
    precision_recall_curve,
    roc_auc_score,
    roc_curve,
)

from .detectors import METHODS
from .quality import records, sql


def ratio(a, b):
    return a / b if b else None


def confusion(labels, values, threshold=1.0):
    y = np.asarray(labels, dtype=int)
    alarm = np.asarray(values, dtype=float) > threshold
    tp = int(np.sum((y == 1) & alarm))
    fp = int(np.sum((y == 0) & alarm))
    fn = int(np.sum((y == 1) & ~alarm))
    tn = int(np.sum((y == 0) & ~alarm))
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
        "fpr": ratio(fp, fp + tn),
        "eligible": len(y),
    }


def curves(y, v):
    if len(set(y)) < 2:
        raise ValueError("Need both healthy and fault windows in held-out test")
    fpr, tpr, _ = roc_curve(y, v, drop_intermediate=True)
    p, r, _ = precision_recall_curve(y, v)
    # Entire actual curve; no invented interpolations.
    return {
        "roc": [[float(x), float(z)] for x, z in zip(fpr, tpr, strict=True)],
        "pr": [[float(x), float(z)] for x, z in zip(r, p, strict=True)],
        "roc_auc": float(roc_auc_score(y, v)),
        "average_precision": float(average_precision_score(y, v)),
    }


def evaluate(con, meta, score_runs):
    catalog = {r["id"]: r for r in meta["runs"]}
    rows = []
    pooled = {m: ([], []) for m in METHODS}
    scenarios = []
    for run in score_runs:
        rid = run["id"]
        r = catalog[rid]
        for method in METHODS:
            labels = []
            values = []
            delay = None
            abstentions = 0
            for svc in run["services"]:
                for t, split, label, v in zip(
                    run["timestamps"],
                    svc["splits"],
                    svc["labels"],
                    svc["methods"][method]["scores"],
                    strict=True,
                ):
                    rows.append(
                        {
                            "run_id": rid,
                            "timestamp": t,
                            "service": svc["id"],
                            "method": method,
                            "split": split,
                            "label": label,
                            "score": v,
                        }
                    )
                    if split != "test" or label is None:
                        continue
                    if v is None:
                        abstentions += 1
                        continue
                    labels.append(label)
                    values.append(v)
                    if label == 1 and v > 1 and (delay is None or t - r["onset"] < delay):
                        delay = t - r["onset"]
            result = confusion(labels, values)
            if not result["tp"] + result["fn"] or not result["tn"] + result["fp"]:
                raise ValueError(f"No eligible positive/negative service windows: {rid}")
            result.update(
                run_id=rid,
                scenario=r["scenario"],
                method=method,
                delay_seconds=delay,
                abstained=abstentions,
            )
            scenarios.append(result)
            pooled[method][0].extend(labels)
            pooled[method][1].extend(values)
    con.register(
        "scores",
        pa.Table.from_pylist(
            rows,
            schema=pa.schema(
                [
                    ("run_id", pa.string()),
                    ("timestamp", pa.int64()),
                    ("service", pa.string()),
                    ("method", pa.string()),
                    ("split", pa.string()),
                    ("label", pa.int64()),
                    ("score", pa.float64()),
                ]
            ),
        ),
    )
    sql_summary = {r["method"]: r for r in records(con, sql("benchmark.sql"))}
    sql_delays = {
        (r["run_id"], r["method"]): r["delay_seconds"] for r in records(con, sql("scenario.sql"))
    }
    for r in scenarios:
        if r["delay_seconds"] != sql_delays[(r["run_id"], r["method"])]:
            raise ValueError("SQL incident delay mismatch")
    aggregate = []
    for method, (labels, values) in pooled.items():
        r = confusion(labels, values)
        if any(r[k] != sql_summary[method][k] for k in ("tp", "fp", "fn", "tn")):
            raise ValueError("SQL confusion counts mismatch")
        delays = [
            i["delay_seconds"]
            for i in scenarios
            if i["method"] == method and i["delay_seconds"] is not None
        ]
        r.update(
            method=method,
            detected=len(delays),
            incidents=len(score_runs),
            median_delay_seconds=float(np.median(delays)) if delays else None,
            abstained=sum(i["abstained"] for i in scenarios if i["method"] == method),
            **curves(labels, values),
        )
        aggregate.append(r)
    return {
        "schema_version": 2,
        "threshold": 1.0,
        "aggregate": aggregate,
        "scenarios": scenarios,
        "notes": "Held-out service windows only. Missing or unknown labels excluded; no point adjustment. Missed incident delays are null.",
    }
