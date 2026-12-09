"""Publication plots for TheForce. Run: python -m analysis.generate_report_figures
Uses existing analysis.core and never modifies raw recordings.
"""

import argparse
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from . import core

BLUE, ORANGE = "#23649a", "#c56b24"
plt.rcParams.update(
    {
        "font.size": 10,
        "axes.labelsize": 10,
        "legend.fontsize": 9,
        "pdf.fonttype": 42,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.dpi": 150,
    }
)


def save(fig, out, name):
    fig.tight_layout()
    for ext in ("pdf", "png"):
        fig.savefig(
            out / f"{name}.{ext}", dpi=300, bbox_inches="tight", pad_inches=0.04
        )
    plt.close(fig)
    print("Saved", name)


def labelled(ss):
    blocks = []
    for s in ss:
        for l in s.labels:
            if l["hand"] not in core.STATES or s.proc.empty:
                continue
            r = core.cut(s.proc, l).copy()
            if r.empty:
                continue
            r["expected"] = l["hand"]
            r["session"] = s.id
            blocks.append(r)
    return pd.concat(blocks, ignore_index=True) if blocks else pd.DataFrame()


def confusion(d, out):
    if d.empty:
        return
    pred = d.confirmed.fillna("UNCONFIRMED")
    m = pd.crosstab(d.expected, pred).reindex(
        index=core.STATES, columns=core.STATES + ["UNCONFIRMED"], fill_value=0
    )
    m = m.loc[m.sum(axis=1) > 0]
    m = m.loc[:, (m.sum(axis=0) > 0) | m.columns.isin(core.STATES)]
    pct = m.div(m.sum(axis=1), axis=0) * 100
    short = lambda x: x.replace("HAND_", "").title()
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    im = ax.imshow(pct, cmap="Blues", vmin=0, vmax=100, aspect="auto")
    ax.set_xticks(
        range(len(m.columns)),
        [short(x) for x in m.columns],
        rotation=15 if len(m.columns) > 3 else 0,
    )
    ax.set_yticks(range(len(m)), [short(x) for x in m.index])
    ax.set(xlabel="Predicted state", ylabel="Expected state")
    for i in range(len(m)):
        for j in range(len(m.columns)):
            v = pct.iloc[i, j]
            ax.text(
                j,
                i,
                f"{v:.1f}%\n({m.iloc[i,j]:,})",
                ha="center",
                va="center",
                fontsize=9,
                color="white" if v > 55 else "black",
            )
    agreement = (pred == d.expected).mean() * 100
    ax.set_title(f"Sample agreement: {agreement:.1f}% (n={len(d):,})", fontsize=10)
    m.to_csv(out / "configuration_counts.csv")
    save(fig, out, "configuration_accuracy")
    # Per-session agreement preserves differences between runs.
    a = (
        d.assign(correct=pred == d.expected)
        .groupby("session", sort=False)
        .correct.agg(["mean", "size"])
    )
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    x = np.arange(len(a))
    ax.bar(x, a["mean"] * 100, color=BLUE)
    ax.set(ylim=(0, 110), ylabel="Sample agreement (%)")
    ax.set_xticks(x, [f"S{i+1}" for i in x])
    ax.set_xlabel("Recording session")
    for i, v in enumerate(a["mean"] * 100):
        ax.text(i, v + 2, f"{v:.1f}%", ha="center", fontsize=9)
    a.to_csv(out / "agreement_by_session.csv")
    save(fig, out, "agreement_by_session")


def thresholds(ss, d, out):
    if d.empty:
        return
    configs = {
        (s.cfg.get("OPEN_THRESHOLD", 35), s.cfg.get("CLOSED_THRESHOLD", 75))
        for s in ss
        if s.id in set(d.session)
    }
    if len(configs) != 1:
        print(
            "Skipping threshold plot: mixed controller thresholds; select one version."
        )
        return
    op, cl = next(iter(configs))
    fig, axs = plt.subplots(2, 1, figsize=(3.5, 3.8), sharex=True)
    cols = ["index_relative_deg", "middle_relative_deg"]
    for ax, how, thr, title in zip(
        axs,
        ["max", "min"],
        [op, cl],
        ["(a) Open-state criterion", "(b) Closed-state criterion"],
    ):
        for state, color in [("HAND_OPEN", ORANGE), ("HAND_CLOSED", BLUE)]:
            q = d[d.expected == state][cols]
            v = getattr(q, how)(axis=1).dropna()
            if len(v):
                ax.hist(
                    v,
                    bins=np.arange(0, 185, 5),
                    density=True,
                    alpha=0.5,
                    color=color,
                    label=state.replace("HAND_", "").title(),
                )
        ax.axvline(thr, color="black", ls="--", lw=1, label=f"{thr:g}° threshold")
        ax.set(ylabel="Density (1/°)", title=title)
        ax.legend(loc="upper center", fontsize=8)
    axs[0].set_xlabel("")
    axs[1].set_xlabel("Relative finger angle (°)")
    axs[1].set_xlim(0, 180)
    axs[0].text(
        0.98, 0.75, "Maximum", transform=axs[0].transAxes, ha="right", fontsize=9
    )
    axs[1].text(
        0.02, 0.75, "Minimum", transform=axs[1].transAxes, ha="left", fontsize=9
    )
    save(fig, out, "threshold_validation")


def alignment(ss, out):
    rows = []
    for s in ss:
        for c in s.cals:
            for i, a in enumerate(c.get("attempts", [])):
                if (
                    a.get("stage") == "dynamic"
                    and a.get("accepted")
                    and len(a.get("errors", [])) == 3
                ):
                    rows.append(a["errors"])
    if not rows:
        return
    a = np.asarray(rows)
    fig, ax = plt.subplots(figsize=(3.5, 2.6))
    x = np.arange(3)
    if len(a) <= 6:
        w = 0.8 / len(a)
        for j, v in enumerate(a):
            ax.bar(x + (j - (len(a) - 1) / 2) * w, v, w, label=f"Fit {j+1}")
        ax.legend(ncol=min(3, len(a)), loc="upper center", bbox_to_anchor=(0.5, 1.19))
    else:
        ax.boxplot(a, positions=x, widths=0.5)
        ax.scatter(np.tile(x, len(a)), a.ravel(), s=8, alpha=0.5)
    ax.hlines(0.30, 0.6, 2.4, color="black", linestyles="--", lw=1)
    ax.text(2.4, 0.31, "Acceptance", ha="right", fontsize=8)
    ax.set_xticks(x, ["Thumb", "Index", "Middle"])
    ax.set(ylabel="Calibration fit NRMSE", ylim=(0, max(0.38, a.max() * 1.15)))
    save(fig, out, "mounting_alignment")


def orientation(s, out, start, end, name):
    p = s.proc
    p = p[(p.elapsed_s >= start) & (p.elapsed_s <= end)]
    if p.empty:
        return False
    fig, axs = plt.subplots(2, 1, figsize=(3.45, 3.0), sharex=True)
    for ax, cols, names in [
        (axs[0], ["index_relative_deg", "middle_relative_deg"], ["Index", "Middle"]),
        (axs[1], ["roll_deg", "pitch_deg"], ["Roll", "Pitch"]),
    ]:
        for col, n, c in zip(cols, names, [BLUE, ORANGE]):
            ax.plot(p.elapsed_s - start, p[col], label=n, color=c, lw=1)
        ax.legend(
            loc="lower left",
            bbox_to_anchor=(0, 1.01),
            ncol=2,
            frameon=False,
            borderaxespad=0,
            fontsize=9,
        )
        ax.grid(axis="y", alpha=0.15)
        for l in s.labels:
            a = max(start, l["start"])
            b = min(end, l["end"])
            if b <= a or l["hand"] not in core.STATES:
                continue
            if l["hand"] == "HAND_CLOSED":
                ax.axvspan(a - start, b - start, color=ORANGE, alpha=0.14)
    for k, ls in [("OPEN_THRESHOLD", "--"), ("CLOSED_THRESHOLD", ":")]:
        v = s.cfg.get(k, 35 if k.startswith("OPEN") else 75)
        axs[0].axhline(v, color="grey", ls=ls, lw=0.8)
    axs[0].set(ylabel="Finger angle (°)", ylim=(0, 180))
    axs[1].set(
        ylabel="Hand angle (°)", xlabel="Excerpt time (s)", xlim=(0, end - start)
    )
    save(fig, out, name)
    print("Excerpt:", s.id, start, end, "(orange shading = labelled closed hand)")
    (out / "relative_orientation_excerpt.txt").write_text(
        f"Session: {s.id}\nStart: {start:.3f} s\nEnd: {end:.3f} s\nShading: labelled closed-hand intervals.\n",
        encoding="utf-8",
    )
    return True


def excerpts(ss, out, args):
    if args.session is not None:
        if not 1 <= args.session <= len(ss):
            raise ValueError("--session must be a listed session number")
        s = ss[args.session - 1]
        if s.proc.empty:
            return
        start = args.start if args.start is not None else float(s.proc.elapsed_s.min())
        end = args.end if args.end is not None else start + 60
        if end <= start:
            raise ValueError("--end must exceed --start")
        orientation(s, out, start, end, "relative_orientation")
        return
    # Accept both the original and reorganised Test 04 directory names.
    expected = ["HAND_OPEN"] * 5 + ["HAND_CLOSED"] * 2 + ["HAND_OPEN"]
    for s in ss:
        if (
            s.kind.lower() not in ("04_relative_orientation", "relative_orientation")
            or s.proc.empty
        ):
            continue
        labs = sorted(
            [l for l in s.labels if l["hand"] in core.STATES and l["end"] > l["start"]],
            key=lambda l: l["start"],
        )
        for i in range(len(labs) - 7):
            group = labs[i : i + 8]
            if [l["hand"] for l in group] != expected:
                continue
            if not all(not core.cut(s.proc, l).empty for l in group):
                continue
            if orientation(
                s, out, group[0]["start"], group[-1]["end"], "relative_orientation"
            ):
                return
    # Do not silently substitute a daily recording or invent a sequence.
    msg = "No complete eight-interval Test 04 sequence found; inspect test_steps.csv or use --session --start --end."
    print(msg)
    (out / "relative_orientation_excerpt.txt").write_text(msg + "\n", encoding="utf-8")


def drift(ss, out):
    # Open-labelled holds only; interval medians, not continuous drift estimates.
    fig, ax = plt.subplots(figsize=(3.5, 2.7))
    plotted = False
    for i, s in enumerate(ss):
        points = []
        for l in s.labels:
            if l["hand"] != "HAND_OPEN":
                continue
            r = core.cut(s.proc, l)
            if len(r):
                points.append(
                    (
                        (l["start"] + l["end"]) / 2,
                        r[["index_relative_deg", "middle_relative_deg"]]
                        .max(axis=1)
                        .median(),
                    )
                )
        if points:
            a = np.array(points)
            ax.plot(a[:, 0], a[:, 1], ".-", lw=0.8, label=f"S{i+1}")
            plotted = True
    if plotted:
        ts = {s.cfg.get("OPEN_THRESHOLD", 35) for s in ss}
        if len(ts) == 1:
            ax.axhline(
                next(iter(ts)), color="black", ls="--", lw=0.8, label="Open threshold"
            )
        ax.set(xlabel="Host elapsed time (s)", ylabel="Median maximum angle (°)")
        ax.legend(fontsize=8)
        save(fig, out, "open_hand_residuals")
    else:
        plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=core.ROOT / "data/raw")
    p.add_argument("--out", type=Path, default=core.ROOT / "figures/report")
    p.add_argument("--session", type=int)
    p.add_argument("--start", type=float)
    p.add_argument("--end", type=float)
    args = p.parse_args()
    paths = core.sessions(args.data)
    ss = [core.Session(x, args.data) for x in paths]
    if not ss:
        p.error("No recordings found")
    args.out.mkdir(parents=True, exist_ok=True)
    for i, s in enumerate(ss, 1):
        print(f"S{i}: {s.id}")
    d = labelled(ss)
    confusion(d, args.out)
    thresholds(ss, d, args.out)
    alignment(ss, args.out)
    excerpts(ss, args.out, args)
    drift(ss, args.out)
    # Existing validated analysis routines supply additional plots when evidence exists.
    o = core.Output(args.out / "metrics", args.out / "supporting")
    for fn in [
        core.dataset_summary,
        core.sensor_noise,
        core.calibration_analysis,
        core.alignment_analysis,
        core.fusion_comparison,
        core.command_accuracy,
        core.efficiency_analysis,
        core.communication_analysis,
        core.failsafe_analysis,
        core.trajectory_analysis,
    ]:
        fn(ss, o)
    (args.out / "report_notes.txt").write_text(
        "Sample-level agreement; not independent trials. Host timestamps are not device acquisition times. Calibration fit is not independent validation.\n"
        + "\n".join(o.notes),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
