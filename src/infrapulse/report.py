"""Publication figures and two-minute evidence memo; all numbers from exports."""

from __future__ import annotations

import html

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .detectors import METHODS

COLORS = ["#137879", "#b8632f", "#385f9e", "#7b5299"]


def figures(out, meta, score_runs, summary, quality, performance):
    out.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {
            "font.size": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.alpha": 0.18,
            "figure.dpi": 140,
        }
    )

    def save(fig, name):
        fig.savefig(
            out / name,
            dpi=210,
            bbox_inches="tight",
            facecolor="white",
            metadata={"Software": "InfraPulse 2.0"},
        )
        plt.close(fig)

    # One timeline per scenario, actual normalized scores for target.
    fig, axes = plt.subplots(
        len(meta["runs"]), 1, figsize=(9, 2.05 * len(meta["runs"])), squeeze=False
    )
    for ax, r, run in zip(axes[:, 0], meta["runs"], score_runs, strict=True):
        s = next(s for s in run["services"] if s["id"] == r["target"])
        t = (np.array(run["timestamps"]) - r["onset"]) / 60
        for method, c in zip(METHODS, COLORS, strict=True):
            v = np.array(s["methods"][method]["scores"], dtype=float)
            ax.plot(t, v, c=c, lw=1.1, label=method)
            flagged = np.flatnonzero((t >= 0) & (t < (r["fault_end"] - r["onset"]) / 60) & (v > 1))
            if len(flagged):
                i = flagged[0]
                ax.scatter(t[i], v[i], color=c, s=25, zorder=5)
        ax.axvspan(0, (r["fault_end"] - r["onset"]) / 60, color="#edbb8f", alpha=0.32)
        ax.axhline(1, ls="--", color="#333", lw=0.8)
        ax.set_title(f"{r['title']} · {r['target']}", loc="left")
        ax.set_xlim((r["test_start"] - r["onset"]) / 60, (r["end"] - r["onset"]) / 60)
        ax.set_ylabel("Score / threshold")
    axes[0, 0].legend(ncol=4, loc="upper left", fontsize=8)
    axes[-1, 0].set_xlabel("Minutes relative to scenario onset")
    fig.suptitle(
        "Held-out fault timelines · " + meta["source_kind"].replace("_", " ").upper(), fontsize=13
    )
    fig.tight_layout()
    save(fig, "timeline.png")
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6))
    for r, c in zip(summary["aggregate"], COLORS, strict=True):
        a = np.array(r["roc"])
        b = np.array(r["pr"])
        axes[0].plot(a[:, 0], a[:, 1], label=f"{r['method']} · AUC {r['roc_auc']:.3f}", color=c)
        axes[1].plot(
            b[:, 0], b[:, 1], label=f"{r['method']} · AP {r['average_precision']:.3f}", color=c
        )
    axes[0].plot([0, 1], [0, 1], color="#bbb", ls="--")
    axes[0].set(xlabel="False positive rate", ylabel="True positive rate", title="ROC")
    axes[1].set(xlabel="Recall", ylabel="Precision", title="Precision–recall")
    for ax in axes:
        ax.legend(fontsize=7, loc="best")
    fig.tight_layout()
    save(fig, "roc-pr.png")
    fig, ax = plt.subplots(figsize=(7, 3.7))
    values = np.array(
        [
            [
                next(
                    r["f1"]
                    for r in summary["scenarios"]
                    if r["run_id"] == run["id"] and r["method"] == m
                )
                for run in meta["runs"]
            ]
            for m in METHODS
        ]
    )
    im = ax.imshow(values, vmin=0, vmax=1, cmap="viridis", aspect="auto")
    ax.set_xticks(range(len(meta["runs"])), [r["scenario"] for r in meta["runs"]])
    ax.set_yticks(range(4), METHODS)
    for i in range(4):
        for j in range(len(meta["runs"])):
            ax.text(
                j,
                i,
                f"{values[i, j]:.2f}",
                ha="center",
                va="center",
                color="white" if values[i, j] < 0.7 else "black",
            )
    fig.colorbar(im, ax=ax, label="F1")
    ax.set_title("Scenario × detector | held-out F1")
    fig.tight_layout()
    save(fig, "heatmap.png")
    fig, ax = plt.subplots(figsize=(7, 3.5))
    deltas = quality["cross_engine"]["max_abs_delta"]
    ax.barh(list(deltas), list(deltas.values()), color="#137879")
    ax.set_xlabel("Maximum absolute difference (source units)")
    ax.set_title("DuckDB / Polars versus NumPy rolling windows")
    for i, v in enumerate(deltas.values()):
        ax.text(v, i, f" {v:.2e}", va="center", fontsize=8)
    fig.tight_layout()
    save(fig, "engine-delta.png")
    if performance and performance["methods"]:
        fig, ax = plt.subplots(figsize=(6.5, 4))
        pm = {p["method"]: p for p in performance["methods"]}
        for r, c in zip(summary["aggregate"], COLORS, strict=True):
            p = pm[r["method"]]
            ax.scatter(
                p["ms_per_window"], r["f1"], s=40 + 1.5 * p["peak_rss_mib"], color=c, alpha=0.75
            )
            ax.annotate(
                r["method"],
                (p["ms_per_window"], r["f1"]),
                xytext=(6, 5),
                textcoords="offset points",
                fontsize=8,
            )
        ax.set(
            xlabel="Milliseconds per scored window (log)",
            ylabel="F1",
            title="Efficiency trade-off | bubble = sampled process RSS (MiB)",
            xscale="log",
        )
        fig.tight_layout()
        save(fig, "pareto.png")


def memo(out, meta, summary, quality, performance):
    lines = [
        "# InfraPulse benchmark memo",
        "",
        f"**Data status: {meta['source_kind'].replace('_', ' ').upper()}**",
        "",
        meta["source_note"],
        "",
        f"Input observations: {quality['observed']:,}/{quality['expected']:,}; gaps: {quality['missing']:,}. Cross-engine: {quality['cross_engine']['status']}.",
        "",
        "| Detector | F1 | Precision | Recall | FPR | AUROC | AP | Detected | Median detected delay |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    fmt = lambda v: "—" if v is None else f"{v:.3f}"  # noqa: E731
    for r in summary["aggregate"]:
        lines.append(
            f"| {r['method']} | {fmt(r['f1'])} | {fmt(r['precision'])} | {fmt(r['recall'])} | {fmt(r['fpr'])} | {fmt(r['roc_auc'])} | {fmt(r['average_precision'])} | {r['detected']}/{r['incidents']} | {r['median_delay_seconds'] if r['median_delay_seconds'] is not None else 'missed'} s |"
        )
    lines += [
        "",
        "## Decision",
        "Compare recall against false alert rate and latency. These scenario results do not establish production performance. Thresholds calibrated on different baseline windows; no test tuning.",
        "",
        "## Methodology",
        "Per-service test windows, current sample excluded from prior 30-slot baseline. EWMA updates after scoring; IForest fitted only on train complete rows. Non-target fault/recovery unknown; missing windows abstain. Undetected incidents have null delay.",
        "",
        "## Figures",
    ]
    for name in ["timeline", "roc-pr", "heatmap", "engine-delta", "pareto"]:
        if (out / f"{name}.png").exists():
            lines.append(f"![{name}]({name}.png)")
    (out / "memo.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # Fully offline HTML: charts inlined; no scripts or third-party assets.
    import base64

    table = "".join(
        "<tr>"
        + "".join(
            f"<td>{html.escape(str(x))}</td>"
            for x in [
                r["method"],
                fmt(r["f1"]),
                fmt(r["precision"]),
                fmt(r["recall"]),
                fmt(r["fpr"]),
                f"{r['detected']}/{r['incidents']}",
            ]
        )
        + "</tr>"
        for r in summary["aggregate"]
    )
    img = "".join(
        f'<figure><img alt="{name}" src="data:image/png;base64,{base64.b64encode((out / f"{name}.png").read_bytes()).decode()}"></figure>'
        for name in ["timeline", "roc-pr", "heatmap", "engine-delta", "pareto"]
        if (out / f"{name}.png").exists()
    )
    (out / "memo.html").write_text(
        f'<!doctype html><meta charset="utf-8"><title>InfraPulse benchmark memo</title><style>body{{font:16px system-ui;max-width:1000px;margin:40px auto;padding:18px;color:#203039}}table{{border-collapse:collapse;width:100%}}td,th{{padding:10px;border-bottom:1px solid #ddd;text-align:left}}img{{max-width:100%}}.note{{background:#f8eee4;padding:14px}}</style><h1>InfraPulse benchmark memo</h1><p class="note"><strong>{html.escape(meta["source_kind"].replace("_", " ").upper())}</strong> — {html.escape(meta["source_note"])}</p><p>{quality["observed"]:,}/{quality["expected"]:,} observations; {quality["missing"]:,} missing. Cross-engine {quality["cross_engine"]["status"]}.</p><table><thead><tr><th>Detector</th><th>F1</th><th>Precision</th><th>Recall</th><th>FPR</th><th>Detected</th></tr></thead><tbody>{table}</tbody></table><p>Held-out chronological test, complete labelled service windows only. Simulation is not production evidence. Missed incidents are censored.</p>{img}',
        encoding="utf-8",
    )
