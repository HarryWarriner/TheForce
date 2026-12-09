"""Summarise labelled daily recordings without mixing candidate and confirmed states."""

import argparse
from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from . import core


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", type=Path, default=Path("data/raw"))
    p.add_argument("--embedded", type=Path, default=Path("data/standalone"))
    p.add_argument("--out", type=Path, default=Path("figures/daily"))
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    rows = []
    residual = []
    notes = []
    for source, root, col in [
        ("Python", a.raw, "confirmed"),
        ("Embedded", a.embedded, "candidate_derived"),
    ]:
        files = set(root.glob("11_daily_recording/*/processed_data.csv"))
        files.update(root.glob("daily_recordings/*/processed_data.csv"))

        for f in sorted(files):
            d = core.read(f)
            labels = core.read(f.parent / "action_labels.csv")
            if d.empty or labels.empty or col not in d or "elapsed_s" not in d:
                notes.append(f"Skipped {f.parent}: missing labelled telemetry or {col}")
                continue
            used = pd.Series(False, index=d.index)
            for l in labels.to_dict("records"):
                h = l.get("expected_hand")
                start = float(l["start_s"])
                end = float(l["end_s"])
                if h not in core.STATES:
                    continue
                mask = (d.elapsed_s >= start) & (d.elapsed_s < end) & ~used
                used |= mask
                q = d[mask]
                if q.empty:
                    continue
                pred = q[col]
                n = len(q)
                correct = int((pred == h).sum())
                false = int(((pred == "HAND_CLOSED") & (h != "HAND_CLOSED")).sum())
                rows.append(
                    dict(
                        source=source,
                        state_type=col,
                        session=f.parent.name,
                        date=f.parent.name[:8],
                        expected=h,
                        samples=n,
                        correct=correct,
                        false_closed=false,
                        nonclosed=n if h != "HAND_CLOSED" else 0,
                    )
                )
                if h == "HAND_OPEN" and {
                    "index_relative_deg",
                    "middle_relative_deg",
                } <= set(q):
                    residual.append(
                        dict(
                            source=source,
                            session=f.parent.name,
                            elapsed_s=(start + end) / 2,
                            median_max_deg=q[
                                ["index_relative_deg", "middle_relative_deg"]
                            ]
                            .max(axis=1)
                            .median(),
                        )
                    )
    pd.DataFrame(
        residual, columns=["source", "session", "elapsed_s", "median_max_deg"]
    ).to_csv(a.out / "daily_open_residuals.csv", index=False)
    if not rows:
        (a.out / "daily_notes.txt").write_text(
            "\n".join(notes + ["No eligible daily labels found."]), encoding="utf-8"
        )
        return
    d = pd.DataFrame(rows)
    d.to_csv(a.out / "daily_intervals.csv", index=False)
    for keys, name in [
        (["source", "state_type", "session", "date"], "daily_by_session"),
        (["source", "state_type", "date"], "daily_by_date"),
        (["source", "state_type"], "daily_summary"),
    ]:
        g = d.groupby(keys, as_index=False)[
            ["samples", "correct", "false_closed", "nonclosed"]
        ].sum()
        g["agreement_pct"] = 100 * g.correct / g.samples
        g["false_closed_pct"] = 100 * g.false_closed / g.nonclosed.replace(0, np.nan)
        g.to_csv(a.out / (name + ".csv"), index=False)
        if name == "daily_by_date":
            bydate = g
    for source, g in bydate.groupby("source"):
        fig, ax = plt.subplots(figsize=(3.45, 2.25))
        x = np.arange(len(g))
        ax.bar(x, g.agreement_pct, color="#23649a")
        ax.set_xticks(
            x,
            [pd.to_datetime(v, format="%Y%m%d").strftime("%d %b") for v in g.date],
            rotation=30,
            ha="right",
        )
        ax.set(ylim=(0, 112), ylabel="Sample agreement (%)")
        for i, v in enumerate(g.agreement_pct):
            ax.text(i, v + 2, f"{v:.0f}%", ha="center", fontsize=9)
        fig.tight_layout()
        for ext in ["pdf", "png"]:
            fig.savefig(
                a.out / f"daily_agreement_{source.lower()}.{ext}",
                dpi=300,
                bbox_inches="tight",
            )
        plt.close(fig)
    notes += [
        "Python confirmed states and embedded candidate states are different metrics; never pool them.",
        "Uses recorded states, not a replay of optimised thresholds. Original threshold validation must remain separate.",
        "Overlapping labels assigned once. Samples are temporally correlated. Dates from original session folder names.",
    ]
    (a.out / "daily_notes.txt").write_text("\n".join(notes), encoding="utf-8")


if __name__ == "__main__":
    main()
