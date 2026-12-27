"""Isolated per-method overhead: measure score/calibration phase in a child process."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import psutil

from .detectors import METHODS, calibrated, cross_engine, method_scores
from .quality import load, records, sql, stage


def worker(folder, method):
    meta, table, _ = load(folder)
    with stage(meta, table) as con:
        grouped, _ = cross_engine(records(con, sql("rolling.sql")))
    proc = psutil.Process(os.getpid())
    baseline = proc.memory_info().rss
    high = [baseline]
    stop = threading.Event()

    def sample():
        while not stop.wait(0.005):
            high[0] = max(high[0], proc.memory_info().rss)

    thread = threading.Thread(target=sample, daemon=True)
    windows = 0
    thread.start()
    t = time.perf_counter()
    try:
        for r in meta["runs"]:
            for s, metrics in meta["signals"].items():
                g = {m: grouped[(r["id"], s, m)] for m in metrics}
                split = np.array(g[metrics[0]]["split"])
                a, eligible = method_scores(g, metrics, split == "train", method)
                calibrated(a, eligible, split)
                windows += int(eligible.sum())
    finally:
        elapsed = time.perf_counter() - t
        high[0] = max(high[0], proc.memory_info().rss)
        stop.set()
        thread.join()
    return {
        "method": method,
        "wall_ms": elapsed * 1000,
        "scored_windows": windows,
        "ms_per_window": elapsed * 1000 / windows,
        "peak_rss_mib": high[0] / 2**20,
        "baseline_rss_mib": baseline / 2**20,
        "rss_increase_mib": max(0, high[0] - baseline) / 2**20,
    }


def measure(folder):
    env = {
        **os.environ,
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "POLARS_MAX_THREADS": "1",
    }
    result = []
    for method in METHODS:
        child = subprocess.run(
            [sys.executable, "-m", "infrapulse.performance", str(folder), method],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=240,
        )
        result.append(json.loads(child.stdout))
    return {
        "kind": "measured_local_runtime",
        "note": "Separate process per method; 5 ms sampled RSS of whole process. Shared SQL/Polars/NumPy baseline preparation excluded from timed phase; hardware dependent; not deterministic.",
        "methods": result,
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("method", choices=METHODS)
    a = p.parse_args()
    print(json.dumps(worker(a.folder, a.method), allow_nan=False))


if __name__ == "__main__":
    main()
