
"""Publication-quality ESP-NOW communication graph.

Run:
    python -m analysis.plot_communication
"""

from pathlib import Path
import re

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "figures" / "standalone"
CSV = OUT / "communication_metrics.csv"

plt.rcParams.update({
    "font.size": 10,
    "axes.labelsize": 11,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "pdf.fonttype": 42,
    "figure.dpi": 150,
})


def normalise_condition(condition):
    condition = str(condition).strip()

    # Handle both "20m" and "20 m".
    condition = re.sub(
        r"(\d)\s*m\b", r"\1 m", condition
    )

    return condition.lower()


def main():

    df = pd.read_csv(CSV)

    # Exclude invalid trials.
    if "valid" in df.columns:
        df = df[
            df["valid"].astype(str)
            .str.strip().str.lower()
            .isin(["true", "1", "1.0", "yes"])
        ].copy()

    denominator = (
        "attempted_packets"
        if "attempted_packets" in df.columns
        else "sent_packets"
    )

    df["received_packets"] = pd.to_numeric(
        df["received_packets"], errors="coerce"
    )

    df[denominator] = pd.to_numeric(
        df[denominator], errors="coerce"
    )

    df = df[
        (df[denominator] > 0)
        & (df["received_packets"] >= 0)
        & (df["received_packets"] <= df[denominator])
    ].copy()

    if df.empty:
        raise ValueError("No valid communication trials.")

    df["pdr_percent"] = (
        100 * df["received_packets"]
        / df[denominator]
    )

    df["condition_key"] = df["condition"].map(
        normalise_condition
    )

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

    conditions = [
        c for c in order if c in available
    ]

    conditions += [
        c for c in available if c not in conditions
    ]

    summary = (
        df.groupby("condition_key")["pdr_percent"]
        .agg(["mean", "count", "min", "max"])
        .reindex(conditions)
    )

    y = np.arange(len(summary))

    fig, ax = plt.subplots(figsize=(7.1, 3.8))

    # Mean packet delivery.
    ax.barh(
        y,
        summary["mean"],
        height=0.55,
        color="#23649a",
        label="Mean delivery"
    )

    for i, condition in enumerate(conditions):

        values = df.loc[
            df["condition_key"] == condition,
            "pdr_percent"
        ].to_numpy()

        # Slight vertical separation for individual trials.
        offsets = (
            np.linspace(-0.14, 0.14, len(values))
            if len(values) > 1
            else np.array([0])
        )

        ax.scatter(
            values,
            i + offsets,
            s=24,
            facecolors="white",
            edgecolors="#18384f",
            linewidths=0.9,
            zorder=4,
            label="Individual trial" if i == 0 else None
        )

        # Percentage annotation.
        ax.text(
            summary.iloc[i]["mean"] + 1.2,
            i,
            f'{summary.iloc[i]["mean"]:.2f}%',
            va="center",
            ha="left",
            fontsize=10
        )

    labels = [
        f"{names.get(c, c.title())}"
        f"  (n={int(summary.loc[c, 'count'])})"
        for c in conditions
    ]

    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()

    ax.set_xlim(0, 112)
    ax.set_xticks(np.arange(0, 101, 20))

    ax.set_xlabel("Packet delivery ratio (%)")

    ax.axvline(
        100,
        color="grey",
        linestyle="--",
        linewidth=0.8,
        alpha=0.6
    )

    ax.grid(axis="x", alpha=0.15)
    ax.set_axisbelow(True)

    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.01),
        ncol=2,
        frameon=False
    )

    ax.tick_params(axis="y", length=0)

    fig.tight_layout()

    for ext in ["pdf", "png"]:
        path = OUT / f"communication_reliability_improved.{ext}"

        fig.savefig(
            path,
            dpi=300,
            bbox_inches="tight",
            pad_inches=0.05
        )

        print(f"Saved: {path}")

    plt.close(fig)

    print("\nCommunication summary:")
    print(summary.round(2))


if __name__ == "__main__":
    main()
