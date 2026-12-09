"""Consolidate actual IMU recordings, excluding radio-only and backup copies.
Run from repository root: python -m analysis.dataset_coverage
"""

import argparse, csv, json, hashlib, re
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt


def read_csv(p):
    return pd.read_csv(p) if p.exists() and p.stat().st_size > 2 else pd.DataFrame()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--embedded", default="data/standalone")
    ap.add_argument("--out", default="figures/dataset")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    seen = set()
    notes = []
    for source, root in [("Python", Path(args.raw)), ("Embedded", Path(args.embedded))]:
        for p in sorted(root.rglob("imu_data.csv")):
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            if digest in seen:
                notes.append(f"Duplicate excluded: {p}")
                continue
            seen.add(digest)
            try:
                d = read_csv(p)
                meta_path = p.parent / "metadata.json"
                m = (
                    json.loads(meta_path.read_text(encoding="utf-8-sig"))
                    if meta_path.exists()
                    else {}
                )
                channels = [
                    f"{s}_{a}_{u}"
                    for s in ("thumb", "index", "middle", "hand")
                    for a, u in [
                        ("ax", "g"),
                        ("ay", "g"),
                        ("az", "g"),
                        ("gx", "dps"),
                        ("gy", "dps"),
                        ("gz", "dps"),
                    ]
                ]
                if not set(channels).issubset(d.columns):
                    notes.append(f"Unexpected schema excluded: {p}")
                    continue
                valid = (
                    d[channels]
                    .apply(pd.to_numeric, errors="coerce")
                    .replace([float("inf"), -float("inf")], float("nan"))
                    .notna()
                    .all(axis=1)
                )
                n = int(valid.sum())
                times = (
                    pd.to_numeric(d.loc[valid, "elapsed_s"], errors="coerce").dropna()
                    if "elapsed_s" in d
                    else pd.Series(dtype=float)
                )
                start = (
                    m.get("start_utc")
                    or m.get("started_utc")
                    or m.get("start_time_utc")
                    or m.get("start_time")
                )
                date = (
                    pd.to_datetime(start, utc=True, errors="coerce")
                    if start
                    else pd.NaT
                )
                if pd.isna(date):
                    match = re.match(r"(\d{8})", p.parent.name)
                    date = (
                        pd.to_datetime(match.group(1), format="%Y%m%d", errors="coerce")
                        if match
                        else pd.NaT
                    )
                if pd.isna(date):
                    notes.append(f"Unknown session date: {p}")
                labels = read_csv(p.parent / "action_labels.csv")
                steps = read_csv(p.parent / "test_steps.csv")
                completed = (
                    int((steps["event"] == "end").sum()) if "event" in steps else 0
                )
                duration = m.get("duration_s")
                duration = (
                    float(duration)
                    if duration is not None
                    else (float(times.max() - times.min()) if len(times) > 1 else 0.0)
                )
                rows.append(
                    dict(
                        source=source,
                        session=str(p.parent),
                        date=(
                            date.strftime("%Y-%m-%d")
                            if not pd.isna(date)
                            else "unknown"
                        ),
                        duration_s=duration,
                        duration_basis=(
                            "metadata" if "duration_s" in m else "observed span"
                        ),
                        valid_packets=n,
                        inertial_values=n * 24,
                        run_samples=(
                            int((d.loc[valid, "phase"].astype(str) == "run").sum())
                            if "phase" in d
                            else None
                        ),
                        invalid_records=m.get("invalid_records", None),
                        invalid_csv_rows=int((~valid).sum()),
                        action_labels=len(labels),
                        completed_test_steps=completed,
                    )
                )
            except Exception as e:
                notes.append(f"Could not read {p}: {e}")
    if not rows:
        raise SystemExit("No readable IMU sessions found.")
    df = pd.DataFrame(rows)
    df.to_csv(out / "dataset_sessions.csv", index=False)
    metrics = [
        "duration_s",
        "valid_packets",
        "inertial_values",
        "run_samples",
        "invalid_records",
        "invalid_csv_rows",
        "action_labels",
        "completed_test_steps",
    ]

    def summarize(g):
        r = g[metrics].sum(min_count=1).to_dict()
        r.update(
            sessions=len(g),
            collection_days=g.loc[g.date != "unknown", "date"].nunique(),
            unknown_invalid_sessions=int(g.invalid_records.isna().sum()),
        )
        return r

    summary = pd.DataFrame(
        [dict(source=k, **summarize(g)) for k, g in df.groupby("source")]
        + [dict(source="Total", **summarize(df))]
    )
    summary.to_csv(out / "final_dataset_summary.csv", index=False)
    daily = df.groupby(["date", "source"], as_index=False).agg(
        sessions=("session", "size"),
        duration_s=("duration_s", "sum"),
        valid_packets=("valid_packets", "sum"),
    )
    daily.to_csv(out / "dataset_coverage_by_day.csv", index=False)
    chart = (
        daily.pivot(index="date", columns="source", values="duration_s").fillna(0) / 60
    )
    ax = chart.plot.bar(
        stacked=True, figsize=(3.6, 2.6), rot=0, color=["#23649a", "#c56b24"]
    )
    ax.set_xticklabels(
        [
            pd.Timestamp(x).strftime("%d %b") if x != "unknown" else x
            for x in chart.index
        ],
        rotation=35,
        ha="right",
        fontsize=9,
    )
    ax.set_ylabel("Session duration (min)")
    ax.set_xlabel("Recording date (UTC)")
    ax.legend(frameon=False, ncol=2, fontsize=9)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.2)
    ax.figure.tight_layout()
    for ext in ["pdf", "png"]:
        ax.figure.savefig(out / f"dataset_coverage.{ext}", dpi=300, bbox_inches="tight")
    plt.close(ax.figure)
    notes += [
        "Dates use metadata UTC where available, otherwise folder date; sessions assigned to start date.",
        "Duration includes calibration and pauses; not continuous active sensing time. Embedded telemetry is decimated.",
        "Radio diagnostic packets excluded. Exact identical raw files deduplicated; edited copies may require manual exclusion.",
        "Action labels and completed test steps are separate counts, not necessarily distinct intervals. Missing invalid-record counts are unknown, not zero.",
    ]
    (out / "dataset_notes.txt").write_text("\n".join(notes), encoding="utf-8")
    print(summary.to_string(index=False))
    print("Saved:", out)


if __name__ == "__main__":
    main()
