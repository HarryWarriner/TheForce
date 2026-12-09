"""Read-only acceleration magnitude and gravity-gate analysis.
Run from repo root: python -m analysis.accelerometer_analysis
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt

SENSORS = ["thumb", "index", "middle", "hand"]
LOW, HIGH = 0.85, 1.15
ROOT = Path(__file__).resolve().parents[1]


def labels(folder):
    p = folder / "action_labels.csv"

    if p.exists():
        for r in pd.read_csv(p).to_dict("records"):
            yield (float(r["start_s"]), float(r["end_s"]), str(r["action"]), "")

    p = folder / "test_steps.csv"

    if p.exists():
        d = pd.read_csv(p)

        for _, g in d.groupby("step", sort=False):
            a, b = g[g.event == "start"], g[g.event == "end"]

            if len(a) and len(b):
                r = a.iloc[0]

                yield (
                    float(r.elapsed_s),
                    float(b.iloc[-1].elapsed_s),
                    str(r.label),
                    str(r.reference),
                )


def condition(label, ref):
    l, r = label.lower(), ref.lower()

    if "stationary" in l or "stationary" in r or r == "zero angular velocity":
        return "Stationary"

    if (
        "dynamic" in l
        or r == "dynamic"
        or "free movement" in l
        or "wrist rotation" in l
    ):
        return "Dynamic"

    if "angle jig" in l:
        return "Pitch reference"

    if "rigid hand" in r or "open hand tilt" in l or "open tilt" in l:
        return "Whole-hand rotation"

    if r in list("wsadqezc") or l in [
        "forward",
        "backward",
        "left",
        "right",
        "forward left",
        "forward right",
        "backward left",
        "backward right",
    ]:
        return "Directional trial"

    return "Other labelled"


def save(fig, out, name):
    fig.tight_layout()

    for ext in ["pdf", "png"]:
        fig.savefig(out / f"{name}.{ext}", dpi=300, bbox_inches="tight")

    plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__)

    p.add_argument("--raw", type=Path, default=ROOT / "data/raw")

    p.add_argument("--standalone", type=Path, default=ROOT / "data/standalone")

    p.add_argument("--out", type=Path, default=ROOT / "figures/accelerometer")

    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    blocks = []
    intervals = []
    notes = []

    for version, root in [("Python", a.raw), ("Embedded", a.standalone)]:
        for path in sorted(root.rglob("imu_data.csv")):
            session = str(path.parent.relative_to(root))
            d = pd.read_csv(path)

            if "phase" not in d or "elapsed_s" not in d:
                notes.append(f"Skipped {version}/{session}: no phase/time")
                continue

            d = d[d.phase == "run"].copy()

            for s in SENSORS:
                d[s] = np.linalg.norm(
                    d[[f"{s}_a{k}_g" for k in "xyz"]].to_numpy(float), axis=1
                )

            d = d.replace([np.inf, -np.inf], np.nan).dropna(subset=SENSORS)

            if d.empty:
                continue

            d["version"] = version
            d["session"] = session

            for s in SENSORS:
                d[s + "_gate"] = (d[s] > LOW) & (d[s] < HIGH)

            for s in SENSORS[:3]:
                d[s + "_correction"] = d[s + "_gate"] & d["hand_gate"]

            d["hand_correction"] = d["hand_gate"]

            allrun = d.copy()
            allrun["condition"] = "All run samples"
            blocks.append(allrun)

            # Assign each sample at most one label; daily recordings may duplicate test_steps.
            used = pd.Series(False, index=d.index)

            for start, end, label, ref in labels(path.parent):
                mask = (d.elapsed_s >= start) & (d.elapsed_s < end) & ~used

                q = d.loc[mask].copy()
                used |= mask

                if q.empty:
                    continue

                q["condition"] = condition(label, ref)
                blocks.append(q)

                intervals.append((version, session, label, q["condition"].iloc[0], q))

    if not blocks:
        p.error("No valid run-phase IMU data found")

    data = pd.concat(blocks, ignore_index=True)

    stats = []
    gates = []
    bysession = []

    for (v, c), g in data.groupby(["version", "condition"]):
        for s in SENSORS:
            x = g[s]

            stats.append(
                dict(
                    version=v,
                    condition=c,
                    sensor=s,
                    samples=len(x),
                    mean_g=x.mean(),
                    std_g=x.std(ddof=0),
                    min_g=x.min(),
                    max_g=x.max(),
                    p95_g=x.quantile(0.95),
                    outside_pct=100 * (~g[s + "_gate"]).mean(),
                )
            )

            n = int(g[s + "_correction"].sum())

            gates.append(
                dict(
                    version=v,
                    condition=c,
                    estimator=s,
                    samples=len(g),
                    accepted=n,
                    rejected=len(g) - n,
                    acceptance_pct=100 * n / len(g),
                )
            )

            for session, h in g.groupby("session"):
                bysession.append(
                    dict(
                        version=v,
                        condition=c,
                        session=session,
                        estimator=s,
                        samples=len(h),
                        acceptance_pct=100 * h[s + "_correction"].mean(),
                    )
                )

    st = pd.DataFrame(stats)
    ga = pd.DataFrame(gates)

    st.to_csv(a.out / "accelerometer_statistics.csv", index=False)

    ga.to_csv(a.out / "gravity_correction_metrics.csv", index=False)

    pd.DataFrame(bysession).to_csv(
        a.out / "gravity_correction_by_session.csv", index=False
    )

    # Keep pooled outputs for exploratory analysis, but isolate controlled Test 12.
    controlled = [
        r
        for r in intervals
        if r[0] == "Embedded"
        and Path(r[1]).parts[0].lower() in ("12_efficiency", "efficiency")
        and r[3] in ("Stationary", "Dynamic")
    ]

    sessions = sorted({r[1] for r in controlled})

    complete = [
        session
        for session in sessions
        if all(
            any(r[1] == session and r[3] == c for r in controlled)
            for c in ("Stationary", "Dynamic")
        )
    ]

    controlled_stats = []
    controlled_gates = []

    for c in ("Stationary", "Dynamic"):
        pieces = [r[4] for r in controlled if r[3] == c]

        if not pieces:
            continue

        g = pd.concat(pieces, ignore_index=True)

        for sensor in SENSORS:
            x = g[sensor]
            n = int(g[sensor + "_correction"].sum())

            controlled_stats.append(
                dict(
                    version="Embedded",
                    condition=c,
                    sensor=sensor,
                    samples=len(x),
                    mean_g=x.mean(),
                    std_g=x.std(ddof=0),
                    min_g=x.min(),
                    max_g=x.max(),
                    p95_g=x.quantile(0.95),
                    outside_pct=100 * (~g[sensor + "_gate"]).mean(),
                )
            )

            controlled_gates.append(
                dict(
                    version="Embedded",
                    condition=c,
                    estimator=sensor,
                    samples=len(g),
                    accepted=n,
                    rejected=len(g) - n,
                    acceptance_pct=100 * n / len(g),
                )
            )

    pd.DataFrame(controlled_stats).to_csv(
        a.out / "accelerometer_statistics_test12.csv", index=False
    )

    pd.DataFrame(controlled_gates).to_csv(
        a.out / "gravity_correction_metrics_test12.csv", index=False
    )

    notes.append(
        "Test 12 CSVs contain only explicitly labelled "
        "stationary/dynamic embedded efficiency intervals; "
        "pooled CSVs remain separate."
    )

    # FIGURE STYLING AND GENERATION

    for v in data.version.unique():
        g = ga[ga.version == v]

        cs = [
            c
            for c in [
                "Stationary",
                "Dynamic",
                "Whole-hand rotation",
                "Directional trial",
                "Pitch reference",
                "All run samples",
            ]
            if c in set(g.condition)
        ]

        fig, ax = plt.subplots(figsize=(6.8, 3.2))

        x = np.arange(len(cs))
        width = 0.19

        for i, s in enumerate(SENSORS):
            h = g[g.estimator == s].set_index("condition").reindex(cs)

            ax.bar(x + (i - 1.5) * width, h.acceptance_pct, width, label=s.title())

        ax.set_xticks(x, [c.replace(" ", "\n", 1) for c in cs], fontsize=8)

        ax.set(ylabel="Gravity-gate acceptance (%)", ylim=(0, 110))

        ax.legend(ncol=4, loc="upper center", frameon=False)

        ax.grid(axis="y", alpha=0.15)
        ax.set_axisbelow(True)

        save(fig, a.out, "gravity_correction_acceptance_" + v.lower())

    # Both excerpts must originate from the same controlled experiment session.
    chosen = []

    if complete:
        session = complete[0]

        for c in ("Stationary", "Dynamic"):
            match = sorted(
                (r for r in controlled if r[1] == session and r[3] == c),
                key=lambda r: r[4].elapsed_s.iloc[0],
            )

            chosen.append(match[0])

        fig, axs = plt.subplots(2, 1, figsize=(3.45, 3.05), sharex=True, sharey=True)

        for ax, (_, session, label, c, q) in zip(axs, chosen):
            t = q.elapsed_s - q.elapsed_s.iloc[0]

            ax.axhspan(LOW, HIGH, alpha=0.12, color="grey")

            ax.axhline(LOW, ls="--", lw=0.8, color="grey")

            ax.axhline(HIGH, ls="--", lw=0.8, color="grey")

            ax.plot(t, q.hand, lw=0.8, color="#23649a")

            ax.set_title(c, loc="left", fontsize=10)

            ax.grid(axis="y", alpha=0.15)
            ax.tick_params(labelsize=9)

            notes.append(
                f"Test 12 excerpt {c}: {session}, {label}, "
                f"{q.elapsed_s.iloc[0]:.3f}–"
                f"{q.elapsed_s.iloc[-1]:.3f} s"
            )

        lo = min(LOW, min(q.hand.min() for _, _, _, _, q in chosen))

        hi = max(HIGH, max(q.hand.max() for _, _, _, _, q in chosen))

        pad = 0.05 * (hi - lo)

        axs[0].set_ylim(lo - pad, hi + pad)

        axs[-1].set_xlabel("Interval time (s)", fontsize=10)

        fig.supylabel("Hand acceleration magnitude (g)", fontsize=10)

        save(fig, a.out, "accelerometer_magnitude")

    else:
        msg = (
            "Figure 5 not generated: no embedded Test 12 session "
            "with both stationary and dynamic labelled run samples. "
            "No daily recording substituted."
        )

        notes.append(msg)
        print(msg)

    notes += [
        "Strict gates: 0.85 < norm < 1.15 g. "
        "Hand correction needs hand gate; each relative finger "
        "correction needs both hand and finger gates. "
        "Rates inferred from recorded rounded samples, not "
        "instrumentation of actual correction calls.",
        "Run phase only. All-run rows overlap labelled rows; "
        "do not sum them. Stationary/dynamic are explicit activity "
        "labels, not inferred from open/closed state. "
        "Entire labelled interval included; samples are correlated. "
        "Embedded telemetry may be decimated; rates apply to "
        "recorded samples only.",
        "Magnitude gating does not prove gravity-only acceleration. "
        "Python and embedded results kept separate; "
        "no raw recordings modified.",
    ]

    (a.out / "accelerometer_notes.txt").write_text(
        "\n".join(notes) + "\n", encoding="utf-8"
    )

    print(ga.to_string(index=False))
    print("Saved:", a.out)


if __name__ == "__main__":
    main()
