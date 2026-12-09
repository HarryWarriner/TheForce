"""Offline analysis of TheForce Phase 1 and testing recordings."""

import argparse, json, warnings
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.spatial.transform import Rotation as R

SENSORS = ["thumb", "index", "middle", "hand"]
STATES = ["HAND_OPEN", "HAND_CLOSED", "HAND_UNKNOWN"]
COMMANDS = list("xwsadqezc")
ROOT = Path(__file__).resolve().parents[1]


def read(p):
    try:
        return pd.read_csv(p)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return pd.DataFrame()


def js(p):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def vec(df, s, k="g"):
    return df[[f'{s}_{k}{a}_{"dps" if k=="g" else "g"}' for a in "xyz"]].to_numpy(float)


def rms(x):
    return float(np.sqrt(np.mean(np.asarray(x) ** 2))) if np.size(x) else np.nan


def intervals(p):
    rows = []
    for r in read(p / "action_labels.csv").to_dict("records"):
        rows.append(
            dict(
                start=float(r["start_s"]),
                end=float(r["end_s"]),
                label=r["action"],
                hand=r.get("expected_hand"),
                command=r.get("intended_command"),
                reference="",
                step=r.get("label_id"),
                note="",
            )
        )
    for step, g in (
        read(p / "test_steps.csv").groupby("step")
        if (p / "test_steps.csv").exists() and "step" in read(p / "test_steps.csv")
        else []
    ):
        a = g[g.event == "start"]
        b = g[g.event == "end"]
        o = g[g.event == "observation"]
        if a.empty or b.empty:
            continue
        r = a.iloc[0]
        ref = str(r.reference)
        h = {"open": "HAND_OPEN", "closed": "HAND_CLOSED"}.get(
            ref, ref if ref in STATES else None
        )
        rows.append(
            dict(
                start=float(r.elapsed_s),
                end=float(b.iloc[-1].elapsed_s),
                label=r.label,
                hand=h,
                command=ref if ref in COMMANDS else None,
                reference=ref,
                step=step,
                note=o.iloc[-1].note if len(o) else "",
            )
        )
    return rows


def cut(df, r, trim=0):
    if df.empty:
        return df
    return df[(df.elapsed_s >= r["start"] + trim) & (df.elapsed_s < r["end"])]


def sessions(root):
    return sorted(
        {p.parent for p in root.rglob("imu_data.csv")}
        | {p.parent for p in root.rglob("processed_data.csv")}
    )


class Session:
    def __init__(self, p, root):
        self.p = p
        self.id = str(p.relative_to(root)) if p != root else p.name
        self.kind = p.parent.name if p != root else "direct_session"
        self.raw = read(p / "imu_data.csv")
        self.proc = read(p / "processed_data.csv")
        self.cmd = read(p / "commands.csv")
        self.events = read(p / "events.csv")
        self.meta = js(p / "metadata.json")
        self.cfg = self.meta.get("config", {})
        self.dt = self.cfg.get("DT", 0.02)
        self.labels = intervals(p)
        self.cals = []
        for f in sorted(p.glob("calibration_*.json")):
            c = js(f)
            c["id"] = int(f.stem.split("_")[-1])
            self.cals.append(c)

    def row(self, **kw):
        return dict(session=self.id, test=self.kind, **kw)

    def cal_at(self, t):
        e = self.events
        if len(e) and "event" in e:
            a = e[(e.event == "calibration_complete") & (e.elapsed_s <= t)]
            if len(a):
                n = int(float(a.iloc[-1].detail))
                return next(
                    (c for c in self.cals if c["id"] == n and c.get("phase") == "run"),
                    None,
                )
        return (
            self.cals[0]
            if len(self.cals) == 1 and self.cals[0].get("phase") == "run"
            else None
        )


class Output:
    def __init__(self, out, figs):
        self.out = out
        self.figs = figs
        out.mkdir(parents=True, exist_ok=True)
        figs.mkdir(parents=True, exist_ok=True)
        self.notes = []

    def table(self, name, rows):
        df = pd.DataFrame(rows)
        df.to_csv(self.out / (name + ".csv"), index=False)
        return df

    def plot(self, name, fig):
        fig.tight_layout()
        fig.savefig(self.figs / (name + ".pdf"), bbox_inches="tight")
        fig.savefig(self.figs / (name + ".png"), dpi=180, bbox_inches="tight")
        plt.close(fig)

    def note(self, msg):
        self.notes.append(msg)
        print(msg)


def dataset_summary(ss, o):
    rows = []
    states = []
    for s in ss:
        r = s.raw
        p = s.proc
        dur = s.meta.get("duration_s", float(r.elapsed_s.max()) if len(r) else np.nan)
        rows.append(
            s.row(
                date=str(s.meta.get("start_utc", ""))[:10],
                duration_s=dur,
                raw_packets=len(r),
                raw_values=len(r) * 24,
                processed_samples=len(p),
                invalid_records=s.meta.get("invalid_records", np.nan),
                labelled_seconds=sum(max(0, x["end"] - x["start"]) for x in s.labels),
                labels=len(s.labels),
                armed_samples=int(p.armed.sum()) if len(p) else 0,
            )
        )
        if len(p):
            for k, v in p.confirmed.fillna("UNCONFIRMED").value_counts().items():
                states.append(s.row(state=k, samples=v))
    d = o.table("dataset_summary", rows)
    o.table("state_distribution", states)
    if len(d):
        fig, ax = plt.subplots(figsize=(6, 3))
        d.groupby("date").duration_s.sum().div(60).plot.bar(ax=ax)
        ax.set(ylabel="Recorded minutes", xlabel="UTC date")
        o.plot("dataset_coverage", fig)


def sampling_analysis(ss, o):
    rows = []
    fig, ax = plt.subplots(figsize=(6, 3))
    plotted = False
    for s in ss:
        r = s.raw
        if len(r) < 2:
            continue
        dt = np.diff(r.elapsed_s) * 1000
        span = r.elapsed_s.iloc[-1] - r.elapsed_s.iloc[0]
        rows.append(
            s.row(
                host_rate_hz=(len(r) - 1) / span if span > 0 else np.nan,
                mean_ms=dt.mean(),
                median_ms=np.median(dt),
                std_ms=dt.std(),
                p95_ms=np.percentile(dt, 95),
                max_ms=dt.max(),
                host_id_gaps=int(np.maximum(np.diff(r.sample_id) - 1, 0).sum()),
                timestamp_source="host parse; not device acquisition",
            )
        )
        if not plotted:
            ax.hist(dt, bins=60)
            plotted = True
            ax.set_title(s.id, fontsize=8)
    o.table("sampling_metrics", rows)
    if plotted:
        ax.set(xlabel="Host packet interval (ms)", ylabel="Count")
        o.plot("sampling_intervals", fig)
    else:
        plt.close(fig)


def sensor_noise(ss, o):
    rows = []
    plotted = False
    for s in ss:
        for l in s.labels:
            if not (
                "stationary" in str(l["reference"]).lower()
                or l["label"].lower() == "stationary"
                or "stationary on table" in l["label"].lower()
                or l["reference"] == "zero angular velocity"
            ):
                continue
            r = cut(s.raw, l, 1)
            if not len(r):
                continue
            for sensor in SENSORS:
                for k, unit in [("a", "g"), ("g", "deg/s")]:
                    v = vec(r, sensor, k)
                    for i, a in enumerate("xyz"):
                        rows.append(
                            s.row(
                                step=l["step"],
                                sensor=sensor,
                                axis=a,
                                unit=unit,
                                mean=v[:, i].mean(),
                                std=v[:, i].std(),
                                samples=len(v),
                            )
                        )
                rows.append(
                    s.row(
                        step=l["step"],
                        sensor=sensor,
                        axis="acc_norm",
                        unit="g",
                        mean=np.linalg.norm(vec(r, sensor, "a"), axis=1).mean(),
                        std=np.linalg.norm(vec(r, sensor, "a"), axis=1).std(),
                        samples=len(r),
                    )
                )
            if not plotted:
                fig, axs = plt.subplots(2, 1, sharex=True, figsize=(7, 4))
                t = r.elapsed_s - l["start"]
                for ax, k, y in zip(
                    axs, ["a", "g"], ["Acceleration (g)", "Angular velocity (deg/s)"]
                ):
                    ax.plot(t, vec(r, "hand", k))
                    ax.set_ylabel(y)
                    ax.legend(list("xyz"))
                axs[-1].set_xlabel("Time within interval (s)")
                o.plot("sensor_noise", fig)
                plotted = True
    o.table("sensor_statistics", rows)
    if not rows:
        o.note(
            "Sensor noise: no explicitly stationary intervals; not treating open-hand holds as stationary."
        )


def before_after_plot(d, sensors, columns, ylabel, o, name):
    means = d.groupby("sensor")[columns].mean().reindex(sensors)
    fig, ax = plt.subplots(figsize=(3.45, 2.25))
    x = np.arange(len(means))
    for j, (col, label, color) in enumerate(
        zip(columns, ["Before", "After"], ["#23649a", "#c56b24"])
    ):
        ax.bar(x + (j - 0.5) * 0.34, means[col], 0.34, label=label, color=color)
    ax.set_xticks(x, [v.title() for v in sensors], fontsize=9)
    ax.set_ylabel(ylabel, fontsize=9)
    ax.legend(frameon=False, ncol=2, loc="upper center", fontsize=9)
    ax.set_ylim(0, means.max().max() * 1.28)
    ax.grid(axis="y", alpha=0.15)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    o.plot(name, fig)


def calibration_analysis(ss, o):
    bias = []
    attempts = []
    rows = []
    for s in ss:
        for c in s.cals:
            for a in c.get("attempts", []):
                attempts.append(
                    s.row(
                        calibration=c["id"],
                        stage=a.get("stage"),
                        accepted=a.get("accepted"),
                        reason=a.get("reason", ""),
                    )
                )
            if c.get("phase") == "run":
                for sensor, b in zip(SENSORS, c["bias"]):
                    bias.append(
                        s.row(
                            calibration=c["id"],
                            sensor=sensor,
                            gx=b[0],
                            gy=b[1],
                            gz=b[2],
                        )
                    )
        for l in s.labels:
            if (
                l["reference"] != "zero angular velocity"
                and "independent stationary hold" not in l["label"].lower()
            ):
                continue
            c = s.cal_at(l["start"])
            r = cut(s.raw, l, 1)
            if c is None or r.empty:
                continue
            for i, sensor in enumerate(SENSORS):
                v = vec(r, sensor)
                before = rms(v)
                after = rms(v - np.array(c["bias"][i]))
                rows.append(
                    s.row(
                        step=l["step"],
                        sensor=sensor,
                        before_rmse_dps=before,
                        after_rmse_dps=after,
                        reduction_pct=100 * (1 - after / before) if before else np.nan,
                        samples=len(r),
                    )
                )
    b = o.table("gyro_bias", bias)
    o.table("calibration_attempts", attempts)
    d = o.table("calibration_metrics", rows)
    if len(b):
        fig, ax = plt.subplots(figsize=(6, 3))
        b.groupby("sensor")[["gx", "gy", "gz"]].mean().plot.bar(ax=ax)
        ax.set_ylabel("Mean estimated bias (deg/s)")
        o.plot("gyro_bias", fig)
    if len(d):
        before_after_plot(
            d,
            SENSORS,
            ["before_rmse_dps", "after_rmse_dps"],
            "Gyro RMSE (°/s)",
            o,
            "calibration_comparison",
        )
    else:
        o.note(
            "Calibration: independent stationary holds needed for before/after validation."
        )


def alignment_analysis(ss, o):
    fit = []
    rows = []
    for s in ss:
        for c in s.cals:
            for n, a in enumerate(c.get("attempts", [])):
                if a.get("stage") == "dynamic":
                    for sensor, e in zip(SENSORS[:3], a.get("errors", [])):
                        fit.append(
                            s.row(
                                calibration=c["id"],
                                attempt=n + 1,
                                sensor=sensor,
                                fit_nrmse=e,
                                accepted=a.get("accepted"),
                                valid_samples=a.get("valid_samples"),
                            )
                        )
        for l in s.labels:
            if l["reference"] != "rigid hand":
                continue
            c = s.cal_at(l["start"])
            r = cut(s.raw, l, 1)
            if c is None or r.empty:
                continue
            h = vec(r, "hand") - c["bias"][3]
            mask = np.linalg.norm(h, axis=1) > 15
            h = h[mask]
            denom = np.sum(h * h)
            if not denom:
                continue
            for i, sensor in enumerate(SENSORS[:3]):
                w = (vec(r, sensor) - c["bias"][i])[mask]
                aligned = w @ np.array(c["mounting_matrices"][i]).T
                rows.append(
                    s.row(
                        step=l["step"],
                        sensor=sensor,
                        before_nrmse=np.sqrt(np.sum((w - h) ** 2) / denom),
                        after_nrmse=np.sqrt(np.sum((aligned - h) ** 2) / denom),
                        samples=len(h),
                    )
                )
    d = o.table("alignment_fit", fit)
    v = o.table("alignment_metrics", rows)
    if len(d):
        fig, ax = plt.subplots(figsize=(6, 3))
        d.groupby("sensor").fit_nrmse.mean().plot.bar(ax=ax)
        ax.axhline(0.3, ls="--", label="Index/middle acceptance")
        ax.legend()
        ax.set_ylabel("Calibration fit NRMSE")
        o.plot("mounting_alignment_fit", fig)
    if len(v):
        before_after_plot(
            v,
            SENSORS[:3],
            ["before_nrmse", "after_nrmse"],
            "Alignment NRMSE",
            o,
            "mounting_alignment_validation",
        )
    else:
        o.note(
            "Alignment: fit errors available, independent rigid-hand validation not yet available."
        )


def orientation_analysis(ss, o):
    rows = []
    plotted = False
    for s in ss:
        p = s.proc
        for l in s.labels:
            r = cut(p, l)
            if r.empty:
                continue
            for sensor in SENSORS[:3]:
                v = r[sensor + "_relative_deg"]
                rows.append(
                    s.row(
                        step=l["step"],
                        action=l["label"],
                        expected_hand=l["hand"],
                        sensor=sensor,
                        samples=len(v),
                        median_deg=v.median(),
                        std_deg=v.std(),
                        min_deg=v.min(),
                        max_deg=v.max(),
                    )
                )
        if len(p) and s.labels and not plotted:
            fig, axs = plt.subplots(2, 1, sharex=True, figsize=(9, 5))
            for sensor in SENSORS[:3]:
                axs[0].plot(
                    p.elapsed_s, p[sensor + "_relative_deg"], label=sensor, lw=0.8
                )
            for axis in ["roll", "pitch", "yaw"]:
                axs[1].plot(p.elapsed_s, p[axis + "_deg"], label=axis, lw=0.8)
            for a in axs:
                for l in s.labels:
                    a.axvspan(l["start"], l["end"], alpha=0.07)
                    a.axvline(l["start"], lw=0.5, color="grey")
                a.set_ylabel("Angle (deg)")
                a.legend(ncol=3)
            axs[0].axhline(s.cfg.get("OPEN_THRESHOLD", 35), ls="--", color="grey")
            axs[0].axhline(s.cfg.get("CLOSED_THRESHOLD", 75), ls=":", color="grey")
            axs[1].set_xlabel("Host elapsed time (s)")
            o.plot("relative_orientation", fig)
            plotted = True
    o.table("orientation_metrics", rows)


def threshold_analysis(ss, o):
    rows = []
    allpairs = []
    dist = []
    for s in ss:
        for l in s.labels:
            if l["hand"] not in STATES:
                continue
            r = cut(s.proc, l)
            if r.empty:
                continue
            pred = r.confirmed.fillna("UNCONFIRMED")
            ok = pred == l["hand"]
            rows.append(
                s.row(
                    step=l["step"],
                    action=l["label"],
                    expected=l["hand"],
                    samples=len(r),
                    correct=int(ok.sum()),
                    accuracy=ok.mean(),
                    majority=pred.mode().iloc[0],
                )
            )
            allpairs.extend(zip([l["hand"]] * len(r), pred))
            dist.append(
                pd.DataFrame(
                    {
                        "expected": l["hand"],
                        "max_finger": r[
                            ["index_relative_deg", "middle_relative_deg"]
                        ].max(axis=1),
                        "min_finger": r[
                            ["index_relative_deg", "middle_relative_deg"]
                        ].min(axis=1),
                    }
                )
            )
    o.table("hand_accuracy_by_interval", rows)
    if allpairs:
        matrix(o, "hand_confusion_matrix", allpairs, STATES, STATES + ["UNCONFIRMED"])
        d = pd.concat(dist)
        fig, axs = plt.subplots(1, 2, figsize=(8, 3))
        for ax, col in zip(axs, ["max_finger", "min_finger"]):
            for name, g in d.groupby("expected"):
                ax.hist(
                    g[col],
                    bins=np.arange(0, 185, 5),
                    alpha=0.45,
                    density=True,
                    label=name,
                )
            ax.set(xlabel=col + " angle (deg)", ylabel="Density")
            ax.legend(fontsize=7)
        o.plot("threshold_distributions", fig)


def matrix(o, name, pairs, labels, predlabels):
    d = pd.DataFrame(pairs, columns=["expected", "predicted"])
    m = pd.crosstab(d.expected, d.predicted).reindex(
        index=labels, columns=predlabels, fill_value=0
    )
    m.to_csv(o.out / (name + ".csv"))
    fig, ax = plt.subplots(figsize=(6, 4))
    im = ax.imshow(m, cmap="Blues")
    ax.set_xticks(range(len(predlabels)), predlabels, rotation=35, ha="right")
    ax.set_yticks(range(len(labels)), labels)
    ax.set(xlabel="Predicted", ylabel="Expected")
    for i in range(len(labels)):
        for j in range(len(predlabels)):
            ax.text(
                j,
                i,
                str(m.iloc[i, j]),
                ha="center",
                va="center",
                color="white" if m.iloc[i, j] > m.to_numpy().max() / 2 else "black",
                fontsize=8,
            )
    fig.colorbar(im, ax=ax)
    o.plot(name, fig)


def command_accuracy(ss, o):
    rows = []
    pairs = []
    for s in ss:
        for l in s.labels:
            if l["command"] not in COMMANDS:
                continue
            p = cut(s.proc, l)
            c = cut(s.cmd, l)
            if p.empty or not p.armed.any() or c.empty:
                continue
            # Only compare commands transmitted while last processed state was armed.
            q = pd.merge_asof(
                c.sort_values("elapsed_s"),
                s.proc[["elapsed_s", "armed"]].sort_values("elapsed_s"),
                on="elapsed_s",
                direction="backward",
                tolerance=0.25,
            )
            q = q[q.armed == 1]
            if q.empty:
                continue
            pred = q.command.mode().iloc[0]
            pairs.append((l["command"], pred))
            rows.append(
                s.row(
                    step=l["step"],
                    expected=l["command"],
                    majority_transmitted=pred,
                    correct=int(pred == l["command"]),
                    writes=len(q),
                    write_agreement=(q.command == l["command"]).mean(),
                )
            )
    o.table("command_accuracy", rows)
    if pairs:
        matrix(o, "command_confusion_matrix", pairs, COMMANDS, COMMANDS)
    else:
        o.note(
            "Command accuracy: no armed labelled intervals with serial writes; disarmed STOP excluded."
        )


def fusion_comparison(ss, o):
    rows = []
    plotted = False
    for s in ss:
        refs = []
        for l in s.labels:
            if "angle jig" not in l["label"]:
                continue
            try:
                refs.append((l, float(l["reference"])))
            except ValueError:
                pass
        if not refs or s.raw.empty or s.proc.empty:
            continue
        # Reinitialise at each calibration, integrate all run samples (including transitions).
        for c in s.cals:
            if c.get("phase") != "run":
                continue
            e = s.events
            if e.empty:
                continue
            ce = e[
                (e.event == "calibration_complete")
                & (pd.to_numeric(e.detail, errors="coerce") == c["id"])
            ]
            if ce.empty:
                continue
            start = ce.elapsed_s.iloc[0]
            nxt = e[(e.event == "calibration_start") & (e.elapsed_s > start)]
            end = nxt.elapsed_s.min() if len(nxt) else np.inf
            r = s.raw[
                (s.raw.phase == "run")
                & (s.raw.elapsed_s >= start)
                & (s.raw.elapsed_s < end)
            ].merge(s.proc[["sample_id", "pitch_deg"]], on="sample_id", how="inner")
            if r.empty:
                continue
            init = R.from_quat(c["initial_hand_quaternion_xyzw"])
            gravity = init.inv().apply([0, 0, 1])
            rot = R.identity()
            gyro = []
            acc = []
            for w, a in zip(vec(r, "hand") - c["bias"][3], vec(r, "hand", "a")):
                rot = rot * R.from_rotvec(np.radians(w) * s.dt)
                gyro.append(rot.as_euler("xyz", degrees=True)[1])
                # Under pitch-only motion, gravity in initial frame has x=-sin(pitch).
                # Solve g_current = Ry(-pitch) g_initial; valid for pitch-only reference tests.
                acc.append(
                    np.degrees(
                        np.arctan2(gravity[0], gravity[2]) - np.arctan2(a[0], a[2])
                    )
                )
            r = r.assign(
                gyro=gyro, acc=(np.array(acc) + 180) % 360 - 180, fused=r.pitch_deg
            )
            ref = np.full(len(r), np.nan)
            for l, target in refs:
                mask = (r.elapsed_s >= l["start"] + 1) & (r.elapsed_s < l["end"])
                ref[mask] = target
                if not mask.any():
                    continue
                for method in ["gyro", "acc", "fused"]:
                    err = r.loc[mask, method].to_numpy() - target
                    rows.append(
                        s.row(
                            calibration=c["id"],
                            step=l["step"],
                            reference_deg=target,
                            method=method,
                            rmse_deg=rms(err),
                            mean_error_deg=err.mean(),
                            max_abs_error_deg=np.abs(err).max(),
                            std_deg=r.loc[mask, method].std(),
                            samples=mask.sum(),
                        )
                    )
            if np.isfinite(ref).any() and not plotted:
                fig, ax = plt.subplots(figsize=(8, 4))
                for method in ["gyro", "acc", "fused"]:
                    ax.plot(r.elapsed_s, r[method], label=method, lw=0.8)
                ax.plot(r.elapsed_s, ref, "k.", ms=1, label="Reference holds")
                ax.legend()
                ax.set(xlabel="Host elapsed time (s)", ylabel="Pitch (deg)")
                o.plot("fusion_comparison", fig)
                plotted = True
    o.table("fusion_metrics", rows)
    if not rows:
        o.note(
            "Fusion: labelled pitch-jig test 05 needed; no absolute accuracy inferred from daily recordings."
        )


def communication_analysis(ss, o):
    rows = []
    manual = []
    for s in ss:
        for l in s.labels:
            if "LOS" not in l["reference"] and "obstructed" not in l["reference"]:
                continue
            c = cut(s.cmd, l)
            rows.append(
                s.row(
                    step=l["step"],
                    condition=l["reference"],
                    serial_writes=len(c),
                    duration_s=l["end"] - l["start"],
                    note="Host writes only; not ESP-NOW packets",
                )
            )
        for r in read(s.p / "communication_measurements.csv").to_dict("records"):
            sent = float(r["sent_packets"])
            recv = float(r["received_packets"])
            valid = sent > 0 and 0 <= recv <= sent
            manual.append(s.row(**r, pdr=recv / sent if valid else np.nan))
    o.table("communication_serial_writes", rows)
    d = o.table("communication_metrics", manual)
    if len(d):
        fig, ax = plt.subplots(figsize=(6, 3))
        d.groupby("condition").pdr.mean().mul(100).plot.bar(ax=ax)
        ax.set_ylabel("Packet delivery (%)")
        o.plot("communication_reliability", fig)
    else:
        o.note(
            "Communication: matching transmitter/receiver packet counts required for PDR. Serial writes are not wireless delivery."
        )


def failsafe_analysis(ss, o):
    rows = []
    for s in ss:
        for l in s.labels:
            if l["reference"] == "STOP expected":
                rows.append(
                    s.row(
                        step=l["step"], action=l["label"], manual_observation=l["note"]
                    )
                )
        for r in read(s.p / "failsafe_measurements.csv").to_dict("records"):
            rows.append(s.row(**r))
    o.table("failsafe_metrics", rows)
    if not rows:
        o.note("Fail-safe: no test 09 observations or independent stop measurements.")


def trajectory_analysis(ss, o):
    rows = []
    angles = {
        "right": 0,
        "forward right": 45,
        "forward": 90,
        "forward left": 135,
        "left": 180,
        "backward left": 225,
        "backward": 270,
        "backward right": 315,
    }
    for s in ss:
        for r in read(s.p / "trajectory_measurements.csv").to_dict("records"):
            dx = float(r["dx_m"])
            dy = float(r["dy_m"])
            duration = float(r["duration_s"])
            a = angles[str(r["direction"]).lower()]
            d = np.hypot(dx, dy)
            err = (
                (np.degrees(np.arctan2(dy, dx)) - a + 180) % 360 - 180 if d else np.nan
            )
            rows.append(
                s.row(
                    **r,
                    distance_m=d,
                    speed_m_s=d / duration if duration > 0 else np.nan,
                    direction_error_deg=err,
                )
            )
    d = o.table("trajectory_metrics", rows)
    if len(d):
        fig, ax = plt.subplots(figsize=(5, 5))
        ax.quiver(
            np.zeros(len(d)),
            np.zeros(len(d)),
            d.dx_m,
            d.dy_m,
            angles="xy",
            scale_units="xy",
            scale=1,
        )
        ax.update_datalim(np.c_[d.dx_m, d.dy_m])
        ax.autoscale()
        ax.set_aspect("equal")
        ax.set(xlabel="Right displacement (m)", ylabel="Forward displacement (m)")
        o.plot("robot_displacement", fig)
    else:
        o.note(
            "Trajectory: independent video-derived displacement measurements required."
        )


def efficiency_analysis(ss, o):
    rows = []
    data = []
    for s in ss:
        p = s.proc
        if p.empty:
            continue
        v = p.processing_ms.dropna()
        budget = s.dt * 1000
        if v.empty:
            continue
        rows.append(
            s.row(
                samples=len(v),
                mean_ms=v.mean(),
                median_ms=v.median(),
                p95_ms=v.quantile(0.95),
                max_ms=v.max(),
                mean_budget_pct=100 * v.mean() / budget,
                over_budget=int((v > budget).sum()),
            )
        )
        data.append(v.to_numpy())
    o.table("efficiency_metrics", rows)
    if data:
        fig, ax = plt.subplots(figsize=(6, 3))
        ax.hist(np.concatenate(data), bins=60)
        ax.set(xlabel="Recorded processing time (ms)", ylabel="Samples")
        o.plot("processing_time", fig)


TASKS = {
    f.__name__: f
    for f in [
        dataset_summary,
        sampling_analysis,
        sensor_noise,
        calibration_analysis,
        alignment_analysis,
        orientation_analysis,
        threshold_analysis,
        command_accuracy,
        fusion_comparison,
        communication_analysis,
        failsafe_analysis,
        trajectory_analysis,
        efficiency_analysis,
    ]
}


def run(task=None):
    p = argparse.ArgumentParser(description="TheForce offline analysis")
    p.add_argument("--data", type=Path, default=ROOT / "data/raw")
    p.add_argument("--out", type=Path, default=ROOT / "data/processed")
    p.add_argument("--figures", type=Path, default=ROOT / "figures/report")
    p.add_argument(
        "--task",
        choices=["all", *TASKS],
        default=task or "all",
        help="Analysis to run (default: all)",
    )
    args = p.parse_args()
    task = None if args.task == "all" else args.task
    root = args.data.resolve()
    paths = sessions(root)
    if not paths:
        p.error(f"No session CSV files found in {root}")
    ss = [Session(x, root) for x in paths]
    o = Output(args.out, args.figures)
    failures = []
    for name in ([task] if task else TASKS):
        print("Running", name)
        try:
            TASKS[name](ss, o)
        except Exception as exc:
            failures.append(name)
            o.note(f"ERROR {name}: {type(exc).__name__}: {exc}")
    (o.out / ("analysis_notes_" + (task or "all") + ".txt")).write_text(
        "\n".join(o.notes) + "\n", encoding="utf-8"
    )
    print(f"Analysed {len(ss)} sessions. Tables: {o.out}; figures: {o.figs}")
    if failures:
        raise SystemExit(1)
