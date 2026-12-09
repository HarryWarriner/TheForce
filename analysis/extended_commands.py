"""Compare recorded embedded commands with manually labelled action intervals."""

import argparse
from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

COMMANDS = dict(
    zip(
        "wsadqezcx",
        [
            "Forward",
            "Backward",
            "Left",
            "Right",
            "Forward left",
            "Forward right",
            "Backward left",
            "Backward right",
            "Stop",
        ],
    )
)
STATES = ["HAND_OPEN", "HAND_CLOSED", "HAND_UNKNOWN"]


def analyse(root, out):
    out.mkdir(parents=True, exist_ok=True)
    samples, intervals, notes = [], [], []
    for f in sorted(
        set(root.glob("daily_recordings/*/processed_data.csv"))
        | set(root.glob("11_daily_recording/*/processed_data.csv"))
    ):
        lf = f.parent / "action_labels.csv"
        d = pd.read_csv(f)
        if (
            not lf.exists()
            or d.empty
            or not {"elapsed_s", "command", "candidate_derived"} <= set(d)
        ):
            notes.append(f"Skipped {f.parent.name}: missing telemetry or labels")
            continue
        labels = pd.read_csv(lf)
        used = pd.Series(False, index=d.index)
        for l in labels.to_dict("records"):
            h, c = l.get("expected_hand"), l.get("intended_command")
            if h not in STATES and c not in COMMANDS:
                continue
            mask = (d.elapsed_s >= l["start_s"]) & (d.elapsed_s < l["end_s"]) & ~used
            used |= mask
            q = d.loc[mask].copy()
            if q.empty:
                continue
            q["session"] = f.parent.name
            q["action"] = l["action"]
            q["expected_hand"] = h
            q["expected_command"] = c
            q["actual_command"] = (
                q.command.fillna("missing").astype(str).str.strip().str.lower()
            )
            q["hand_eligible"] = h in STATES
            q["command_eligible"] = c in COMMANDS
            q["hand_correct"] = q.candidate_derived.eq(h)
            q["command_correct"] = q.actual_command.eq(c)
            samples.append(
                q[
                    [
                        "session",
                        "elapsed_s",
                        "action",
                        "expected_hand",
                        "candidate_derived",
                        "expected_command",
                        "actual_command",
                        "hand_eligible",
                        "command_eligible",
                        "hand_correct",
                        "command_correct",
                    ]
                ]
            )
            if c in COMMANDS:
                counts = q.actual_command.value_counts()
                winners = counts[counts == counts.max()].index
                dominant = winners[0] if len(winners) == 1 else "tie"
                intervals.append(
                    dict(
                        session=f.parent.name,
                        action=l["action"],
                        start_s=l["start_s"],
                        end_s=l["end_s"],
                        expected=c,
                        dominant=dominant,
                        samples=len(q),
                        correct_samples=int(q.command_correct.sum()),
                        correct=int(dominant == c),
                    )
                )
    if not samples or not intervals:
        raise ValueError("No eligible extended command recordings")
    d = pd.concat(samples, ignore_index=True)
    c = d[d.command_eligible].copy()
    h = d[d.hand_eligible].copy()
    a = pd.DataFrame(intervals)
    c["unintended_motion"] = (c.expected_command == "x") & c.actual_command.isin(
        set(COMMANDS) - {"x"}
    )
    c["unintended_stop"] = (c.expected_command != "x") & (c.actual_command == "x")
    c["stop_expected"] = c.expected_command == "x"
    c["move_expected"] = ~c.stop_expected

    def aggregate(frame, keys, correct):
        g = (
            frame.groupby(keys, dropna=False)[correct]
            .agg(samples="size", correct="sum")
            .reset_index()
        )
        g["agreement_pct"] = 100 * g.correct / g.samples
        return g

    hs = aggregate(h, ["session"], "hand_correct").rename(
        columns={
            "samples": "hand_samples",
            "correct": "hand_correct",
            "agreement_pct": "hand_agreement_pct",
        }
    )
    cs = aggregate(c, ["session"], "command_correct").rename(
        columns={
            "samples": "command_samples",
            "correct": "command_correct",
            "agreement_pct": "command_agreement_pct",
        }
    )
    g = hs.merge(cs, on="session", how="outer")
    g.to_csv(out / "extended_command_by_session.csv", index=False)
    aggregate(c, ["action", "expected_command"], "command_correct").to_csv(
        out / "extended_command_by_action.csv", index=False
    )
    a.to_csv(out / "extended_command_intervals.csv", index=False)
    d.to_csv(out / "extended_labelled_samples.csv", index=False)
    summary = pd.DataFrame(
        [
            dict(
                metric=name,
                samples=len(frame),
                correct=int(frame[col].sum()),
                agreement_pct=100 * frame[col].mean(),
            )
            for name, frame, col in [
                ("hand_configuration", h, "hand_correct"),
                ("all_commands", c, "command_correct"),
                ("movement_only", c[c.move_expected], "command_correct"),
                ("stop_only", c[c.stop_expected], "command_correct"),
                ("dominant_command_per_interval", a, "correct"),
            ]
        ]
    )
    summary.to_csv(out / "extended_command_summary.csv", index=False)
    pd.DataFrame(
        [
            dict(
                event="unintended_motion",
                count=int(c.unintended_motion.sum()),
                eligible=int(c.stop_expected.sum()),
            ),
            dict(
                event="unintended_stop",
                count=int(c.unintended_stop.sum()),
                eligible=int(c.move_expected.sum()),
            ),
        ]
    ).to_csv(out / "extended_command_errors.csv", index=False)
    keys = list(COMMANDS)
    extras = sorted(set(c.actual_command) - set(keys))
    cols = keys + extras
    m = pd.crosstab(c.expected_command, c.actual_command).reindex(
        index=keys, columns=cols, fill_value=0
    )
    m.to_csv(out / "extended_command_confusion.csv")
    pct = m.div(m.sum(axis=1).replace(0, np.nan), axis=0) * 100
    fig, ax = plt.subplots(figsize=(6, 2.8))
    x = np.arange(len(g))
    ax.bar(
        x - 0.19,
        g.hand_agreement_pct,
        0.38,
        label="Hand configuration",
        color="#23649a",
    )
    ax.bar(
        x + 0.19,
        g.command_agreement_pct,
        0.38,
        label="Movement command",
        color="#d88a35",
    )
    ax.set(ylim=(0, 115), ylabel="Sample agreement (%)", xlabel="Recording session")
    ax.set_xticks(x, [f"S{i+1}" for i in x])
    ax.legend(loc="upper center", ncol=2, fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "embedded_agreement_by_session.pdf")
    fig.savefig(out / "embedded_agreement_by_session.png", dpi=300)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(6, 5))
    im = ax.imshow(pct.fillna(0), vmin=0, vmax=100, cmap="Blues")
    ax.set_xticks(range(len(cols)), cols)
    ax.set_yticks(range(len(keys)), [COMMANDS[k] for k in keys])
    ax.set(xlabel="Generated command", ylabel="Intended action")
    fig.colorbar(im, ax=ax, label="Percentage of intended command")
    for i in range(len(keys)):
        for j in range(len(cols)):
            if m.iloc[i, j]:
                ax.text(
                    j,
                    i,
                    f"{pct.iloc[i,j]:.0f}%",
                    ha="center",
                    va="center",
                    fontsize=8,
                    color="white" if pct.iloc[i, j] > 55 else "black",
                )
    fig.tight_layout()
    fig.savefig(out / "extended_command_confusion.pdf")
    fig.savefig(out / "extended_command_confusion.png", dpi=300)
    plt.close(fig)
    (out / "extended_command_notes.txt").write_text(
        "\n".join(
            notes
            + [
                "Label windows are half-open; overlapping samples counted once. Unlabelled/countdown samples excluded. Stationary labels without intended commands excluded. All recorded commands retained, including unarmed stops. Dominant command uses unique mode per interval; ties incorrect. Samples are temporally correlated. Command agreement is not physical trajectory accuracy."
            ]
        ),
        encoding="utf-8",
    )
    print(summary.to_string(index=False))
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--embedded", type=Path, default=Path("data/standalone"))
    p.add_argument("--out", type=Path, default=Path("figures/extended_commands"))
    a = p.parse_args()
    analyse(a.embedded, a.out)


if __name__ == "__main__":
    main()
