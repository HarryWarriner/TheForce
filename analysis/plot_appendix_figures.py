"""Generate appendix plots from final analysis CSVs; run from repo root."""

import argparse
from pathlib import Path
import subprocess
import sys
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

SOURCES = [
    ("Python", "Confirmed state", "#23649a"),
    ("Embedded", "Candidate state", "#c56b24"),
]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, default=Path("figures/final_analysis"))
    p.add_argument("--out", type=Path, default=Path("figures/appendix"))
    p.add_argument(
        "--refresh", action="store_true", help="Reanalyse raw recordings first"
    )
    args = p.parse_args()
    root, out = args.input, args.out
    if args.refresh:
        for module, folder in [
            ("daily_recordings", "daily"),
            ("dataset_coverage", "dataset"),
        ]:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "analysis." + module,
                    "--out",
                    str(root / folder),
                ],
                check=True,
            )
    sessions = pd.read_csv(root / "daily/daily_by_session.csv")
    residuals = pd.read_csv(root / "daily/daily_open_residuals.csv")
    dataset = pd.read_csv(root / "dataset/dataset_sessions.csv")
    out.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {"font.size": 9, "axes.spines.top": False, "axes.spines.right": False}
    )

    def save(fig, name):
        fig.tight_layout()
        for ext in ("pdf", "png"):
            fig.savefig(out / f"{name}.{ext}", dpi=300, bbox_inches="tight")
        plt.close(fig)
        print("Saved:", out / f"{name}.pdf")

    groups = {
        s: sessions[sessions.source == s].sort_values("session") for s, _, _ in SOURCES
    }
    labels = {
        s: {v: f"S{i+1}" for i, v in enumerate(g.session)} for s, g in groups.items()
    }

    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.8), sharey=True)
    for ax, (source, state, color) in zip(axes, SOURCES):
        g = groups[source]
        ax.set(title=f"{source} — {state}", xlabel="Recording session", ylim=(0, 115))
        if g.empty:
            ax.text(
                0.5, 0.5, "No eligible sessions", transform=ax.transAxes, ha="center"
            )
            continue
        bars = ax.bar(
            [labels[source][v] for v in g.session], g.agreement_pct, color=color
        )
        ax.bar_label(bars, fmt="%.1f%%", padding=2, fontsize=8)
        overall = 100 * g.correct.sum() / g.samples.sum()
        ax.axhline(
            overall,
            color="0.25",
            linestyle="--",
            linewidth=1,
            label=f"Overall: {overall:.2f}%",
        )
        ax.legend(loc="lower right", frameon=False, fontsize=8)
        ax.grid(axis="y", alpha=0.2)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("Configuration agreement (%)")
    save(fig, "extended_agreement")

    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0), sharey=True)
    for ax, (source, state, _) in zip(axes, SOURCES):
        g = residuals[residuals.source == source]
        for session, q in g.groupby("session"):
            q = q.sort_values("elapsed_s")
            ax.plot(
                q.elapsed_s,
                q.median_max_deg,
                marker="o",
                markersize=3,
                linewidth=1,
                label=labels[source].get(session, session),
            )
        ax.axhline(
            35, color="0.25", linestyle="--", linewidth=1, label="Open threshold"
        )
        ax.set(title=source, xlabel="Recording elapsed time (s)", ylim=(0, None))
        ax.grid(alpha=0.2)
        ax.legend(frameon=False, fontsize=7, ncol=2)
    axes[0].set_ylabel("Median maximum finger angle (°)")
    save(fig, "extended_residuals")

    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.8), sharey=True)
    for ax, (source, _, color) in zip(axes, SOURCES):
        g = dataset[dataset.source == source].copy()
        # Sort by session identifier, not the assigned calendar-date field.
        g["session_id"] = (
            g.session.str.replace("\\\\", "/", regex=False).str.rsplit("/", n=1).str[-1]
        )
        g = g.sort_values("session_id")
        x = range(1, len(g) + 1)
        ax.bar(x, g.duration_s / 60, color=color)
        ax.set(title=f"{source} ({len(g)} sessions)", xlabel="Recording session")
        ax.set_xticks(list(x))
        ax.tick_params(axis="x", labelsize=7)
        ax.grid(axis="y", alpha=0.2)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("Recording duration (min)")
    save(fig, "dataset_sessions")


if __name__ == "__main__":
    main()
