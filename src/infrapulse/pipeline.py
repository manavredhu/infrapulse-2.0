"""One auditable pipeline; deterministic analytical exports vs variable runtime artifact."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from .data import UNITS, sha, topology, write_json
from .detectors import cross_engine, finite_list, score_all
from .evaluate import evaluate
from .performance import measure
from .quality import QualityError, load, records, sql, stage
from .report import figures, memo

STABLE_FILES = (
    "topology.json",
    "telemetry_timeseries.json",
    "detector_scores.json",
    "roc_pareto_summary.json",
    "quality_report.json",
    "demo.flagd.json",
    "sql_inspector.json",
)


def run(folder: Path, out: Path, with_performance=True):
    folder = folder.resolve()
    out = out.resolve()
    if out.exists():
        raise ValueError("Output already exists; select a fresh directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        meta, table, quality = load(folder)
        with stage(meta, table) as con:
            quality["coverage"] = records(con, sql("quality.sql"))
            grouped, quality["cross_engine"] = cross_engine(records(con, sql("rolling.sql")))
            scores, _ = score_all(grouped, meta)
            summary = evaluate(con, meta, scores)
        telemetry = []
        for r in meta["runs"]:
            series = []
            for s, metrics in meta["signals"].items():
                for m in metrics:
                    series.append(
                        {
                            "service": s,
                            "metric": m,
                            "unit": UNITS[m],
                            "values": finite_list(grouped[(r["id"], s, m)]["v"]),
                        }
                    )
            telemetry.append(
                {
                    "id": r["id"],
                    "timestamps": list(range(r["start"], r["end"], r["step"])),
                    "series": series,
                }
            )
        perf = (
            measure(folder)
            if with_performance
            else {
                "kind": "not_measured",
                "note": "Timing disabled for deterministic smoke test",
                "methods": [],
            }
        )
        with tempfile.TemporaryDirectory(dir=out.parent, prefix=".infrapulse-") as tmp:
            dest = Path(tmp) / "result"
            exp = dest / "exports"
            rep = dest / "reports"
            exp.mkdir(parents=True)
            rep.mkdir()
            topo = topology()
            # Captures may use subset/different services: add explicit registry nodes without guessed edges.
            old = {n["id"] for n in topo["nodes"]}
            for i, s in enumerate(meta["signals"]):
                if s not in old:
                    topo["nodes"].append(
                        {"id": s, "name": s, "tier": 5, "lane": i, "kind": "unmapped"}
                    )
            write_json(exp / "topology.json", topo)
            write_json(
                exp / "telemetry_timeseries.json",
                {
                    "schema_version": 2,
                    "source_kind": meta["source_kind"],
                    "source_note": meta["source_note"],
                    "runs": meta["runs"],
                    "telemetry": telemetry,
                },
            )
            write_json(exp / "detector_scores.json", {"schema_version": 2, "runs": scores})
            write_json(exp / "roc_pareto_summary.json", summary)
            write_json(exp / "quality_report.json", quality)
            # Baseline-only export. Scenario dropdown replays fixtures; it does not mutate flagd.
            write_json(
                exp / "demo.flagd.json",
                {
                    "schema_version": 1,
                    "kind": "recorded_scenario_metadata",
                    "note": "Read-only provenance record, not an executable fault config. All resource-stress scenarios are replay only.",
                    "upstream": "https://github.com/open-telemetry/opentelemetry-demo/blob/main/src/flagd/demo.flagd.json",
                    "upstream_blob": "f06e4ef2f561726c6ddb7019fd05282167a48585",
                    "flags": [
                        {
                            "flag": r["flag"],
                            "run_id": r["id"],
                            "mode": "recorded_replay",
                            "source_kind": r["source_kind"],
                        }
                        for r in meta["runs"]
                    ],
                },
            )
            write_json(
                exp / "sql_inspector.json",
                {
                    "files": [
                        {"name": n, "sql": sql(n)}
                        for n in (
                            "schema.sql",
                            "grid.sql",
                            "quality.sql",
                            "rolling.sql",
                            "benchmark.sql",
                            "scenario.sql",
                        )
                    ]
                },
            )
            write_json(
                exp / "manifest_sha256.json",
                {
                    "schema_version": 2,
                    "input_sha256": meta["sha256"],
                    "source_kind": meta["source_kind"],
                    "artifacts": {n: sha(exp / n) for n in STABLE_FILES},
                    "note": "Canonical deterministic JSON; runtime excluded from deterministic hashes. Manifest does not hash itself.",
                },
            )
            write_json(exp / "performance.json", perf)
            write_json(
                exp / "performance.sha256.json",
                {"sha256": sha(exp / "performance.json"), "kind": "runtime_checksum"},
            )
            figures(rep, meta, scores, summary, quality, perf)
            memo(rep, meta, summary, quality, perf)
            (rep / "quality.md").write_text(
                f"# Quality discrepancy report\n\nStatus: {quality['status']}\n\nSHA-256: `{quality['input_sha256']}`\n\n{quality['observed']:,}/{quality['expected']:,} observations; {quality['missing']:,} missing.\n\nCross-engine checks: {quality['cross_engine']['status']} ({quality['cross_engine']['checked_windows']:,} windows).\n\nExceptions: {quality['exceptions']}\n",
                encoding="utf-8",
            )
            shutil.move(str(dest), str(out))
        return summary, quality
    except QualityError as exc:
        write_json(out / "quality_report.json", exc.report)
        raise
    except (ValueError, RuntimeError) as exc:
        write_json(out / "quality_report.json", {"status": "BLOCKED", "blocking": [str(exc)]})
        raise
