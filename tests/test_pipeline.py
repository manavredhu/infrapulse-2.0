import json
from pathlib import Path

from infrapulse.data import sha
from infrapulse.pipeline import STABLE_FILES, run

ROOT = Path(__file__).resolve().parents[1]


def test_full_offline_reproduction(tmp_path):
    out = tmp_path / "fresh"
    summary, q = run(ROOT / "data/fixture", out, False)
    assert q["cross_engine"]["status"] == "PASS"
    assert q["cross_engine"]["checked_windows"] == 70500
    for m in summary["aggregate"]:
        assert m["tp"] + m["fp"] + m["fn"] + m["tn"] == m["eligible"] == 6976
        assert m["abstained"] == 49
        assert 0 <= m["f1"] <= 1 and m["detected"] <= m["incidents"]
    manifest = json.loads((out / "exports/manifest_sha256.json").read_text(encoding="utf-8"))
    for name in STABLE_FILES:
        assert sha(out / "exports" / name) == manifest["artifacts"][name]
    ref = json.loads((ROOT / "exports/roc_pareto_summary.json").read_text(encoding="utf-8"))
    for actual, expected in zip(summary["aggregate"], ref["aggregate"], strict=True):
        assert actual["method"] == expected["method"]
        for field in ("tp", "fp", "fn", "tn", "abstained", "detected", "median_delay_seconds"):
            assert actual[field] == expected[field]
        for field in ("f1", "roc_auc", "average_precision"):
            assert abs(actual[field] - expected[field]) < 1e-7
    assert (ROOT / "reports/pareto.png").stat().st_size > 1000
    for name in ("timeline", "roc-pr", "heatmap", "engine-delta"):
        assert (out / "reports" / (name + ".png")).stat().st_size > 1000
    assert "CONTROLLED LAB SIMULATION" in (out / "reports/memo.html").read_text(encoding="utf-8")
