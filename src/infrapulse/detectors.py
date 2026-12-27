"""Causal per-service score streams and independently calibrated thresholds."""

from __future__ import annotations

import time
from collections import defaultdict

import numpy as np
import polars as pl
from sklearn.ensemble import IsolationForest

from .data import SEED, WINDOW

METHODS = ("Z-score", "EWMA", "MAD", "Isolation Forest")
MIN_PRIOR = 20
EPS = 1e-10
QUANTILE = 0.95


def rolling_numpy(values):
    # One row per grid time. Prior window excludes current and retains missing slots.
    padded = np.r_[np.full(WINDOW, np.nan), values]
    windows = np.lib.stride_tricks.sliding_window_view(padded, WINDOW)[: len(values)]
    count = np.isfinite(windows).sum(axis=1)
    mean = np.full(len(values), np.nan)
    std = mean.copy()
    median = mean.copy()
    mad = mean.copy()
    valid = count > 0
    if valid.any():
        w = windows[valid]
        mean[valid] = np.nanmean(w, axis=1)
        std[valid] = np.nanstd(w, axis=1)
        median[valid] = np.nanmedian(w, axis=1)
        mad[valid] = 1.4826 * np.nanmedian(np.abs(w - median[valid, None]), axis=1)
    return count, mean, std, median, mad


def std_floor(scale, center):
    return np.maximum(scale, 1e-6 * np.maximum(1, np.abs(center)))


def cross_engine(rows):
    """Compare DuckDB windows with independently evaluated Polars and NumPy."""
    df = pl.DataFrame(
        rows,
        schema_overrides={
            "label": pl.Int64,
            "value": pl.Float64,
            "mean": pl.Float64,
            "std": pl.Float64,
        },
    )
    groups = ["run_id", "service", "metric"]
    # The SQL produces canonical ordering; enforce it in Polars too.
    df = df.sort([*groups, "timestamp"]).with_columns(
        pl.col("value")
        .is_not_null()
        .cast(pl.Int64)
        .rolling_sum(window_size=WINDOW, min_samples=1)
        .shift(1)
        .over(groups)
        .fill_null(0)
        .alias("pl_n"),
        pl.col("value")
        .rolling_mean(window_size=WINDOW, min_samples=1)
        .shift(1)
        .over(groups)
        .alias("pl_mean"),
        pl.col("value")
        .rolling_std(window_size=WINDOW, min_samples=1, ddof=0)
        .shift(1)
        .over(groups)
        .alias("pl_std"),
    )
    delta = {
        k: 0.0
        for k in ("duckdb_numpy_mean", "polars_numpy_mean", "duckdb_numpy_std", "polars_numpy_std")
    }
    checked = 0
    grouped = {}
    for key, g in df.group_by(groups, maintain_order=True):
        v = g["value"].to_numpy()
        n, mean, std, median, mad = rolling_numpy(v)
        if not (np.array_equal(n, g["n"].to_numpy()) and np.array_equal(n, g["pl_n"].to_numpy())):
            raise ValueError("Cross-engine window count disagreement")
        for name, a, b in [
            ("duckdb_numpy_mean", g["mean"].to_numpy(), mean),
            ("polars_numpy_mean", g["pl_mean"].to_numpy(), mean),
            ("duckdb_numpy_std", g["std"].to_numpy(), std),
            ("polars_numpy_std", g["pl_std"].to_numpy(), std),
        ]:
            if not np.allclose(a, b, rtol=1e-7, atol=1e-7, equal_nan=True):
                raise ValueError(f"Numerical tolerance exceeded: {name}")
            finite = np.isfinite(a) & np.isfinite(b)
            if finite.any():
                delta[name] = max(delta[name], float(np.max(np.abs(a[finite] - b[finite]))))
        checked += len(v)
        grouped[key] = {
            "v": v,
            "n": n,
            "mean": mean,
            "std": std,
            "median": median,
            "mad": mad,
            "timestamps": g["timestamp"].to_numpy(),
            "split": g["split"].to_list(),
            "label": g["label"].to_list(),
        }
    return grouped, {
        "status": "PASS",
        "checked_windows": checked,
        "exact_counts": True,
        "rtol": 1e-7,
        "atol": 1e-7,
        "max_abs_delta": delta,
    }


def finite_list(a):
    return [float(x) if np.isfinite(x) else None for x in a]


def method_scores(groups, metrics, train, method):
    """One method; same completeness and warm-up eligibility for all."""
    v = np.column_stack([groups[m]["v"] for m in metrics])
    prior = np.column_stack([groups[m]["n"] for m in metrics])
    eligible = np.isfinite(v).all(axis=1) & (prior >= MIN_PRIOR).all(axis=1)
    a = np.full(len(v), np.nan)
    if method == "Isolation Forest":
        fit = v[train & np.isfinite(v).all(axis=1)]
        if len(fit) < 30:
            raise ValueError("Insufficient complete Isolation Forest training windows")
        center = fit.mean(axis=0)
        scale = std_floor(fit.std(axis=0), center)
        model = IsolationForest(n_estimators=48, max_samples="auto", random_state=SEED, n_jobs=1)
        model.fit((fit - center) / scale)
        a[eligible] = -model.score_samples((v[eligible] - center) / scale)
        return a, eligible
    raw = []
    for m in metrics:
        g = groups[m]
        x, mean, std, median, mad = (g[k] for k in ("v", "mean", "std", "median", "mad"))
        if method == "Z-score":
            raw.append(np.abs(x - mean) / std_floor(std, mean))
        elif method == "MAD":
            raw.append(np.abs(x - median) / std_floor(mad, median))
        elif method == "EWMA":
            ew = np.full(len(x), np.nan)
            state = None
            for i, val in enumerate(x):
                if np.isfinite(val):
                    if state is not None and np.isfinite(std[i]):
                        ew[i] = abs(val - state) / float(std_floor(std[i], state))
                    state = val if state is None else 0.18 * val + 0.82 * state
            raw.append(ew)
        else:
            raise ValueError("Unknown detector")
    matrix = np.column_stack(raw)
    a[eligible] = np.max(matrix[eligible], axis=1)
    return a, eligible


def calibrated(a, eligible, split):
    cal = a[(split == "calibration") & eligible]
    if len(cal) < 30 or not np.isfinite(cal).all():
        raise ValueError("Insufficient calibrated service windows")
    threshold = max(float(np.quantile(cal, QUANTILE, method="higher")), EPS)
    return threshold, a / threshold


def score_all(grouped, meta):
    output = []
    perf = defaultdict(float)
    windows = defaultdict(int)
    for r in meta["runs"]:
        rid = r["id"]
        per = []
        for s, metrics in meta["signals"].items():
            group = {m: grouped[(rid, s, m)] for m in metrics}
            g = group[metrics[0]]
            split = np.array(g["split"])
            result = {}
            for method in METHODS:
                t = time.perf_counter()
                a, eligible = method_scores(group, metrics, split == "train", method)
                threshold, normalized = calibrated(a, eligible, split)
                result[method] = {"threshold": threshold, "scores": finite_list(normalized)}
                perf[method] += time.perf_counter() - t
                windows[method] += int(eligible.sum())
            per.append({"id": s, "labels": g["label"], "splits": g["split"], "methods": result})
        output.append(
            {"id": rid, "timestamps": list(range(r["start"], r["end"], r["step"])), "services": per}
        )
    return output, {
        m: {
            "wall_ms": perf[m] * 1000,
            "scored_windows": windows[m],
            "ms_per_window": perf[m] * 1000 / windows[m],
        }
        for m in METHODS
    }
