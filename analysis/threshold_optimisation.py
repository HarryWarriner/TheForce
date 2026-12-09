"""Offline threshold tuning for TheForce. Run: python -m analysis.threshold_optimisation"""

import argparse
from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
STATES = ["HAND_OPEN", "HAND_CLOSED", "HAND_UNKNOWN"]
NAMES = ["Open", "Closed", "Partial/unknown"]
BASE = (35, 75)


def read(path):
    try:
        return pd.read_csv(path)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return pd.DataFrame()


def labels(path):
    for r in read(path / "action_labels.csv").to_dict("records"):
        yield float(r["start_s"]), float(r["end_s"]), r.get("expected_hand")
    df = read(path / "test_steps.csv")
    if "step" not in df:
        return
    for _, g in df.groupby("step", sort=False):
        a, b = g[g.event == "start"], g[g.event == "end"]
        if len(a) and len(b):
            ref = str(a.iloc[0].reference)
            yield float(a.iloc[0].elapsed_s), float(b.iloc[-1].elapsed_s), {
                "open": STATES[0],
                "closed": STATES[1],
            }.get(ref, ref)


def load(root, trim):
    result = []
    for file in sorted(root.rglob("processed_data.csv")):
        p = file.parent
        df = read(file)
        cols = ["elapsed_s", "index_relative_deg", "middle_relative_deg"]
        if not len(df) or not set(cols).issubset(df.columns):
            continue
        df = df.sort_values(
            "sample_id" if "sample_id" in df else "elapsed_s", kind="stable"
        )
        t, index, middle = (
            pd.to_numeric(df[c], errors="coerce").to_numpy() for c in cols
        )
        if not np.isfinite(t).all() or np.any(np.diff(t) < 0):
            raise ValueError(f"Invalid chronological timestamps: {p}")
        y = np.full(len(df), -1, dtype=int)
        occupied = np.zeros(len(df), bool)
        conflict = np.zeros(len(df), bool)
        for start, end, state in labels(p):
            if state not in STATES:
                continue
            mask = (t >= start + trim) & (t < end)
            k = STATES.index(state)
            conflict |= mask & occupied & (y != k)
            y[mask] = k
            occupied |= mask
        y[conflict] = -1
        valid = np.isfinite(index) & np.isfinite(middle)
        y[~valid] = -1
        if not (y >= 0).any():
            continue
        # Controller resets its state on recalibration, not on label boundaries.
        reset = np.zeros(len(df), bool)
        reset[0] = True
        events = read(p / "events.csv")
        if {"event", "elapsed_s"}.issubset(events.columns):
            for v in events.loc[events.event == "calibration_start", "elapsed_s"]:
                i = np.searchsorted(t, float(v), side="left")
                if i < len(t):
                    reset[i] = True
        reset |= ~valid
        reset[1:] |= ~valid[:-1]
        meta = (
            json.loads((p / "metadata.json").read_text(encoding="utf-8"))
            if (p / "metadata.json").exists()
            else {}
        )
        cfg = meta.get("config", {})
        if (
            cfg.get("CONFIRM_SAMPLES", 5) != 5
            or cfg.get("OPEN_THRESHOLD", 35) != 35
            or cfg.get("CLOSED_THRESHOLD", 75) != 75
        ):
            print(
                f"WARNING: {p.name} recorded with different settings; replay uses fixed V1 baseline."
            )
        result.append(
            dict(
                id=p.relative_to(root).as_posix(),
                kind=p.parent.name,
                date=meta.get("start_utc", p.name),
                lo=np.minimum(index, middle),
                hi=np.maximum(index, middle),
                reset=reset,
                y=y,
                valid=valid,
                recorded=(
                    df["confirmed"]
                    .fillna("")
                    .map({s: i for i, s in enumerate(STATES)})
                    .fillna(3)
                    .to_numpy(int)
                    if "confirmed" in df
                    else None
                ),
            )
        )
    return sorted(result, key=lambda s: s["date"])


def replay(s, op, cl):
    """Exact five-sample candidate/confirmed rule; unlabelled rows retain history."""
    cand = np.where(s["hi"] <= op, 0, np.where(s["lo"] > cl, 1, 2))
    cand[~s["valid"]] = 2
    idx = np.arange(len(cand))
    new = s["reset"].copy()
    new[1:] |= cand[1:] != cand[:-1]
    starts = np.maximum.accumulate(np.where(new, idx, 0))
    streak = idx - starts + 1
    # An event represents a newly confirmed state or a calibration reset.
    event = np.maximum.accumulate(np.where((streak == 5) | s["reset"], idx, 0))
    confirmed = np.where(streak[event] == 5, cand[event], 3)
    gate = (cand == 1) & (confirmed == 1) & s["valid"]
    return confirmed, gate


def counts(ss, op, cl):
    matrix = np.zeros((3, 4), dtype=np.int64)
    false_gate = np.zeros(3, dtype=np.int64)
    for s in ss:
        pred, gate = replay(s, op, cl)
        y = s["y"]
        m = y >= 0
        matrix += np.bincount(y[m] * 4 + pred[m], minlength=12).reshape(3, 4)
        false_gate += np.bincount(y[m], weights=gate[m], minlength=3).astype(np.int64)
    return matrix, false_gate


def metrics(ss, op, cl, weight):
    m, g = counts(ss, op, cl)
    n = m.sum(axis=1)
    good = np.diag(m[:, :3])
    rates = np.divide(good, n, out=np.full(3, np.nan), where=n > 0)
    nonclosed = n[0] + n[2]
    false = (m[0, 1] + m[2, 1]) / nonclosed if nonclosed else np.nan
    gate = (g[0] + g[2]) / nonclosed if nonclosed else np.nan
    balanced = np.nanmean(rates)
    return dict(
        open_threshold=op,
        closed_threshold=cl,
        samples=int(n.sum()),
        open_samples=int(n[0]),
        closed_samples=int(n[1]),
        partial_samples=int(n[2]),
        agreement=good.sum() / n.sum(),
        balanced_agreement=balanced,
        open_agreement=rates[0],
        closed_agreement=rates[1],
        partial_agreement=rates[2],
        false_closed_rate=false,
        false_gate_rate=gate,
        false_closed_samples=int(m[0, 1] + m[2, 1]),
        false_gate_samples=int(g[0] + g[2]),
        cost=1 - balanced + weight * false,
    )


def save(fig, path):
    fig.tight_layout()
    fig.savefig(path.with_suffix(".pdf"), bbox_inches="tight")
    fig.savefig(path.with_suffix(".png"), dpi=300, bbox_inches="tight")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw")
    parser.add_argument(
        "--out", type=Path, default=ROOT / "figures/report/threshold_optimisation"
    )
    parser.add_argument(
        "--validation",
        action="append",
        help="Session ID substring to hold out; repeat for several sessions",
    )
    parser.add_argument("--false-weight", type=float, default=5)
    parser.add_argument("--step", type=int, default=1)
    parser.add_argument(
        "--min-gap",
        type=int,
        default=15,
        help="Minimum separation between open and closed thresholds (degrees)",
    )
    parser.add_argument(
        "--trim",
        type=float,
        default=0,
        help="Exclude first N seconds of each label from scoring, not replay",
    )
    args = parser.parse_args()
    if (
        args.step < 1
        or args.false_weight < 0
        or args.trim < 0
        or not 1 <= args.min_gap <= 40
    ):
        parser.error("Invalid step, weight or trim")
    ss = load(args.data, args.trim)
    if len(ss) < 2:
        parser.error("Need at least two labelled recording sessions")
    if args.validation:
        val = [s for s in ss if any(x in s["id"] for x in args.validation)]
    elif any(
        s["kind"] in ("06_threshold_validation", "threshold_validation") for s in ss
    ) and any(s["kind"] in ("11_daily_recording", "daily_recordings") for s in ss):
        val = [s for s in ss if s["kind"] in ("11_daily_recording", "daily_recordings")]
    else:
        val = ss[-1:]
    dev = [s for s in ss if s["id"] not in {v["id"] for v in val}]
    if not dev or not val:
        parser.error("Both development and validation sets must contain sessions")
    for name, group in [("Development", dev), ("Validation", val)]:
        observed = set(np.concatenate([s["y"][s["y"] >= 0] for s in group]))
        if not {0, 1}.issubset(observed):
            parser.error(
                f"{name} requires labelled open and closed samples; choose a different --validation split"
            )
        print(name + ":")
        print("\n".join("  " + s["id"] for s in group))
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    for s in ss:
        pred, _ = replay(s, *BASE)
        if s["recorded"] is not None:
            print(f"V1 replay match {s['id']}: {100*np.mean(pred==s['recorded']):.2f}%")
    opens = sorted(set(range(25, 61, args.step)) | {35, 60})
    closes = sorted(set(range(60, 111, args.step)) | {75, 110})
    rows = [
        metrics(dev, o, c, args.false_weight)
        for o in opens
        for c in closes
        if c - o >= args.min_gap
    ]
    sweep = pd.DataFrame(rows)
    sweep.to_csv(out / "threshold_grid.csv", index=False)
    # Ties: prefer fewer false closed samples, then smaller change from V1.
    ranked = sweep.assign(
        distance=(sweep.open_threshold - 35).abs() + (sweep.closed_threshold - 75).abs()
    ).sort_values(
        ["cost", "false_closed_rate", "distance", "closed_threshold", "open_threshold"],
        ascending=[True, True, True, False, True],
    )
    best = ranked.iloc[0]
    pair = (int(best.open_threshold), int(best.closed_threshold))
    compare = []
    per = []
    for split, group in [("development", dev), ("validation", val)]:
        for version, threshold in [("V1", BASE), ("Candidate", pair)]:
            compare.append(
                dict(
                    split=split,
                    version=version,
                    **metrics(group, *threshold, args.false_weight),
                )
            )
            for s in group:
                per.append(
                    dict(
                        split=split,
                        version=version,
                        session=s["id"],
                        **metrics([s], *threshold, args.false_weight),
                    )
                )
            m, g = counts(group, *threshold)
            pd.DataFrame(m, index=NAMES, columns=NAMES + ["Unconfirmed"]).to_csv(
                out / f"confusion_{split}_{version}.csv"
            )
    comparison = pd.DataFrame(compare)
    comparison.to_csv(out / "threshold_comparison.csv", index=False)
    pd.DataFrame(per).to_csv(out / "threshold_by_session.csv", index=False)
    pd.DataFrame(
        [
            dict(
                session=s["id"],
                split=(
                    "validation" if s["id"] in {v["id"] for v in val} else "development"
                ),
            )
            for s in ss
        ]
    ).to_csv(out / "session_split.csv", index=False)
    # Plot development heatmaps only: validation is not searched.
    for col, name, title, cmap in [
        (
            "balanced_agreement",
            "threshold_sensitivity",
            "Balanced agreement (%)",
            "viridis",
        ),
        (
            "false_closed_rate",
            "false_activation_sensitivity",
            "False closed-state rate (%)",
            "magma_r",
        ),
    ]:
        z = sweep.pivot(
            index="closed_threshold", columns="open_threshold", values=col
        ).reindex(index=closes, columns=opens)
        fig, ax = plt.subplots(figsize=(5.4, 3.8))
        im = ax.pcolormesh(
            opens, closes, 100 * z.to_numpy(), shading="nearest", cmap=cmap
        )
        ax.scatter(
            *BASE, marker="x", s=70, color="white", linewidths=2, label="V1 (35°, 75°)"
        )
        ax.scatter(
            *pair,
            marker="o",
            s=90,
            facecolors="none",
            edgecolors="cyan",
            linewidths=2,
            label=f"Candidate ({pair[0]}°, {pair[1]}°)",
        )
        ax.set(
            xlabel="Open threshold (°)",
            ylabel="Closed threshold (°)",
            title="Development recordings",
        )
        ax.legend(
            fontsize=8,
            loc="upper left",
            facecolor="white",
            framealpha=1,
            labelcolor="black",
        )
        fig.colorbar(im, ax=ax, label=title)
        save(fig, out / name)
    v = comparison[comparison.split == "validation"].set_index("version")
    cols = [
        "open_agreement",
        "closed_agreement",
        "partial_agreement",
        "balanced_agreement",
        "false_closed_rate",
        "false_gate_rate",
    ]
    names = ["Open", "Closed", "Partial", "Balanced", "False closed", "False gate"]
    keep = [i for i, c in enumerate(cols) if v[c].notna().all()]
    x = np.arange(len(keep))
    fig, ax = plt.subplots(figsize=(7, 3.5))
    for j, (version, row) in enumerate(v.iterrows()):
        ax.bar(
            x + (j - 0.5) * 0.36,
            [100 * row[cols[i]] for i in keep],
            0.36,
            label=version,
        )
    ax.set_xticks(x, [names[i] for i in keep], rotation=20, ha="right")
    ax.set(ylabel="Rate (%)", ylim=(0, 105), title="Held-out recording comparison")
    ax.legend()
    save(fig, out / "threshold_comparison")
    print(
        f"\nCandidate: OPEN_THRESHOLD={pair[0]}, CLOSED_THRESHOLD={pair[1]} (not deployed)"
    )
    print(
        comparison[
            [
                "split",
                "version",
                "agreement",
                "balanced_agreement",
                "false_closed_rate",
                "false_gate_rate",
            ]
        ].to_string(index=False)
    )
    notes = f"""Baseline: {BASE}; candidate: {pair}; confirmation: 5 samples (nominal 100 ms); minimum threshold gap: {args.min_gap} degrees.\nCost = 1 - mean recall over available classes + {args.false_weight} * false closed rate.\nFalse closed rate: confirmed closed among labelled open/partial samples. False gate rate additionally requires current candidate closed; neither is actual motion or an armed command.\nSelection uses development sessions only; validation sessions are not searched. Existing recordings were previously inspected, so validation is retrospective, not blind. Collect fresh sessions for prospective confirmation.\nMetrics are sample-level, pooled across sessions; consecutive samples are dependent. Missing classes are excluded from balanced agreement, and are not validated.\nLabel trim: {args.trim} s. No direction, arming, timeout or motor replay. Calibration reset history is reconstructed from events; compare V1 replay agreement printed above.\nThe estimator is unchanged. Threshold tuning cannot resolve orientation drift. Do not deploy without independent tests with motors disabled first.\n"""
    (out / "threshold_notes.txt").write_text(notes, encoding="utf-8")
    if (
        v.loc["Candidate", "false_closed_rate"] > v.loc["V1", "false_closed_rate"]
        or v.loc["Candidate", "false_gate_rate"] > v.loc["V1", "false_gate_rate"]
    ):
        print(
            "WARNING: candidate increases false closed or false gate rate on validation. Do not adopt on agreement alone."
        )
    print(f"Outputs: {out}")


if __name__ == "__main__":
    main()
