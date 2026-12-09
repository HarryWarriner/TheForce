"""Publication-quality ESP-NOW communication graph.

Run:
    python -m analysis.plot_communication
"""

from pathlib import Path
import argparse
import re

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "figures" / "standalone"
CSV = OUT / "communication_metrics.csv"

plt.rcParams.update(
    {
        "font.size": 10,
        "axes.labelsize": 11,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "pdf.fonttype": 42,
        "figure.dpi": 150,
    }
)


def normalise_condition(condition):
    condition = str(condition).strip()

    # Handle both "20m" and "20 m".
    condition = re.sub(r"(\d)\s*m\b", r"\1 m", condition)

    return condition.lower()


def main():

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=CSV)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(args.csv)

    # Exclude invalid trials.
    if "valid" in df.columns:
        df = df[
            df["valid"]
            .astype(str)
            .str.strip()
            .str.lower()
            .isin(["true", "1", "1.0", "yes"])
        ].copy()

    denominator = (
        "attempted_packets" if "attempted_packets" in df.columns else "sent_packets"
    )

    df["received_packets"] = pd.to_numeric(df["received_packets"], errors="coerce")

    df[denominator] = pd.to_numeric(df[denominator], errors="coerce")

    df = df[
        (df[denominator] > 0)
        & (df["received_packets"] >= 0)
        & (df["received_packets"] <= df[denominator])
    ].copy()

    if df.empty:
        raise ValueError("No valid communication trials.")

    df["pdr_percent"] = 100 * df["received_packets"] / df[denominator]

    df["condition_key"] = df["condition"].map(normalise_condition)

    order = [
        "0.5 m los",
        "1 m los",
        "3 m los",
        "5 m los",
        "5 m obstructed",
        "10 m los",
        "20 m downstairs",
        "20 m downstairs kitchen",
        "30 m downstairs",
    ]

    names = {
        "0.5 m los": "0.5 m — LOS",
        "1 m los": "1 m — LOS",
        "3 m los": "3 m — LOS",
        "5 m los": "5 m — LOS",
        "5 m obstructed": "5 m — Obstructed",
        "10 m los": "10 m — LOS",
        "20 m downstairs": "20 m — Downstairs",
        "20 m downstairs kitchen": "20 m — Kitchen",
        "30 m downstairs": "30 m — Downstairs",
    }

    available = df["condition_key"].unique()

    conditions = [c for c in order if c in available]

    conditions += [c for c in available if c not in conditions]

    summary = (
        df.groupby("condition_key")["pdr_percent"]
        .agg(["mean", "count", "min", "max"])
        .reindex(conditions)
    )

    y = np.arange(len(summary))

    # Single-column main-report figure. Detailed trial values remain in CSV.
    fig, ax = plt.subplots(figsize=(3.45, 2.65))
    ax.barh(y, summary["mean"], height=0.62, color="#23649a")
    for i, v in enumerate(summary["mean"]):
        ax.text(
            v - 3,
            i,
            f"{v:.1f}%",
            color="white",
            ha="right",
            va="center",
            fontsize=9,
            fontweight="bold",
        )
    labels = [names.get(c, c.title()).replace(" — ", " ") for c in conditions]
    ax.set_yticks(y, labels, fontsize=8.5)
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 50, 100])
    ax.set_xlabel("Mean packet delivery (%)", fontsize=9)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", alpha=0.15)
    ax.set_axisbelow(True)
    fig.tight_layout(pad=0.5)
    for ext in ["pdf", "png"]:
        fig.savefig(
            args.out / f"communication_reliability_improved.{ext}",
            dpi=300,
            bbox_inches="tight",
            pad_inches=0.04,
        )
    plt.close(fig)
    summary.to_csv(args.out / "communication_plot_summary.csv")

    print("\nCommunication summary:")
    print(summary.round(2))


if __name__ == "__main__":
    main()
