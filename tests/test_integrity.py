import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from infrapulse.capture import loopback, normalize
from infrapulse.data import SCHEMA, fixture, sha, validate_manifest, write_json
from infrapulse.detectors import calibrated, rolling_numpy
from infrapulse.evaluate import confusion
from infrapulse.quality import QualityError, load

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "fixture"


@pytest.fixture(scope="module")
def pinned():
    return load(DATA)


def alter(tmp_path, pinned, transform, schema=SCHEMA):
    meta, table, _ = pinned
    rows = transform(table.to_pylist())
    path = tmp_path / "telemetry.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), path)
    write_json(tmp_path / "manifest.json", {**meta, "sha256": sha(path), "rows": len(rows)})
    return tmp_path


def test_fixture_quality(pinned):
    meta, _, q = pinned
    assert q["status"] == "PASS_WITH_GAPS"
    assert q["observed"] + q["missing"] == validate_manifest(meta) == 70500
    assert q["missing"] == 135
    assert q["blocking"] == []


def test_fixture_regeneration(tmp_path, pinned):
    assert fixture(tmp_path)["sha256"] == fixture(tmp_path / "repeat")["sha256"]
    assert pinned[0]["rows"] == 70365


@pytest.mark.parametrize(
    ("transform", "expected"),
    [
        (lambda r: r[:0], "row_count_mismatch_or_empty"),
        (lambda r: [r[0], *r], "duplicate_key"),
        (lambda r: [r[1], r[0], *r[2:]], "nonmonotonic_timestamp"),
        (lambda r: [{**r[0], "value": float("inf")}, *r[1:]], "nonfinite"),
        (lambda r: [{**r[0], "value": -1}, *r[1:]], "physical_domain"),
        (lambda r: [{**r[0], "timestamp": r[0]["timestamp"] + 1}, *r[1:]], "invalid_timestamp"),
        (lambda r: [{**r[0], "service": "unknown"}, *r[1:]], "unknown_series"),
    ],
)
def test_blocking_rules(tmp_path, pinned, transform, expected):
    with pytest.raises(QualityError, match=expected):
        load(alter(tmp_path, pinned, transform))


def test_null_is_missing_not_corruption(tmp_path, pinned):
    _, _, q = load(alter(tmp_path, pinned, lambda r: [{**r[0], "value": None}, *r[1:]]))
    assert q["exceptions"]["explicit_null"] == 1
    assert q["missing"] == 136
    assert q["status"] == "PASS_WITH_GAPS"


def test_schema_drift(tmp_path, pinned):
    with pytest.raises(QualityError, match="schema_mismatch"):
        load(alter(tmp_path, pinned, lambda r: r, pa.schema(list(SCHEMA)[:-1])))


def test_hash_mismatch(tmp_path, pinned):
    folder = alter(tmp_path, pinned, lambda r: r)
    meta = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    meta["sha256"] = "0" * 64
    write_json(folder / "manifest.json", meta)
    with pytest.raises(QualityError, match="input_sha256_mismatch"):
        load(folder)


def test_prior_only_and_null_slots():
    x = np.arange(40, dtype=float)
    x[29] = np.nan
    n, mean, *_ = rolling_numpy(x)
    assert n[0] == 0 and np.isnan(mean[0])
    assert n[30] == 29 and mean[30] == 14
    y = x.copy()
    y[30:] = 10000
    np.testing.assert_allclose(rolling_numpy(y)[1][:31], mean[:31], equal_nan=True)


def test_calibration_only_and_strict_boundary():
    values = np.arange(80, dtype=float)
    eligible = np.ones(80, dtype=bool)
    split = np.array(["calibration"] * 40 + ["test"] * 40)
    threshold, score = calibrated(values, eligible, split)
    values[40:] += 1000
    assert calibrated(values, eligible, split)[0] == threshold
    assert score[38] <= 1
    r = confusion([1, 1, 0, 0], [1.0, 1.01, 1.1, 0.5])
    assert (r["tp"], r["fp"], r["fn"], r["tn"]) == (1, 1, 1, 1)
    assert r["f1"] == 0.5 and r["fpr"] == 0.5


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1:9090",
        "http://localhost:9090",
        "http://example.org:9090",
        "http://127.0.0.1:9090/path",
    ],
)
def test_capture_refuses_remote_or_noncanonical(url):
    with pytest.raises(ValueError, match="loopback"):
        loopback(url)


def test_capture_matrix(pinned):
    run = pinned[0]["runs"][0]
    payload = {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [
                {
                    "metric": {"service_name": "ad"},
                    "values": [[run["start"], "22"], [run["start"] + run["step"], "NaN"]],
                }
            ],
        },
    }
    rows, missing = normalize(payload, "cpu_pct", run, {"ad": ["cpu_pct"]}, "service_name")
    assert len(rows) == 1 and missing == 1 and rows[0]["value"] == 22
    payload["data"]["result"].append(payload["data"]["result"][0])
    with pytest.raises(ValueError, match="Multiple series"):
        normalize(payload, "cpu_pct", run, {"ad": ["cpu_pct"]}, "service_name")


def test_root_finite_and_nonfinite(tmp_path):
    uproot = pytest.importorskip("uproot")
    from infrapulse.hep import inspect_root

    p = tmp_path / "fixture.root"
    with uproot.recreate(p) as f:
        f["Events"] = {"mass": np.array([1.0, 2.0, 3.0]), "bad": np.array([1.0, np.nan, 3.0])}
    out = tmp_path / "hep.json"
    assert inspect_root(p, "Events", "mass", out)["status"] == "PASS"
    with pytest.raises(QualityError, match="empty_or_nonfinite"):
        inspect_root(p, "Events", "bad", out)
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "BLOCKED"
