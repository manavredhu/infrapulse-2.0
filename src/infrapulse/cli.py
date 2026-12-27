"""Offline commands and read-only capture entry point."""

import argparse
from pathlib import Path

from .capture import capture
from .data import fixture, read_json
from .hep import inspect_root
from .pipeline import run


def main(argv=None):
    p = argparse.ArgumentParser(prog="infrapulse")
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fixture")
    f.add_argument("--out", type=Path, required=True)
    b = sub.add_parser("reproduce")
    b.add_argument("--input", type=Path, default=Path("data/fixture"))
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--skip-performance", action="store_true")
    c = sub.add_parser("capture")
    c.add_argument("--prometheus", default="http://127.0.0.1:9090")
    c.add_argument("--plan", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    h = sub.add_parser("hep")
    h.add_argument("--input", type=Path, required=True)
    h.add_argument("--tree", required=True)
    h.add_argument("--branch", required=True)
    h.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        if a.command == "fixture":
            if a.out.exists():
                raise ValueError("Fixture output exists")
            m = fixture(a.out)
            print(f"CONTROLLED LAB SIMULATION: {m['rows']:,} rows | SHA-256 {m['sha256']}")
        elif a.command == "reproduce":
            summary, quality = run(a.input, a.out, not a.skip_performance)
            print(
                f"{quality['status']} | {quality['observed']:,}/{quality['expected']:,} points | Cross-engine {quality['cross_engine']['status']}"
            )
            for r in summary["aggregate"]:
                print(
                    f"{r['method']}: F1 {r['f1']:.4f} | detected {r['detected']}/{r['incidents']}"
                )
            print(f"Exports: {a.out / 'exports'}")
        elif a.command == "capture":
            m = capture(a.prometheus, read_json(a.plan), a.out)
            print(f"Captured {m['rows']:,} read-only local observations")
        else:
            report = inspect_root(a.input, a.tree, a.branch, a.out)
            print(report["status"])
    except (ValueError, OSError) as exc:
        p.exit(2, f"BLOCKED: {exc}\n")
