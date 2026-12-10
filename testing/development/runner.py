"""Guided data collection using the existing Phase 1 controller (no changes to it)."""

import argparse
import csv
import random
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    label: str
    seconds: float
    reference: str = ""
    reset: bool = False


def protocol(n, repeats=None, seed=42, daily_minutes=15):
    def rep(seq, default):
        return [
            Step(f"Trial {i+1}: {s.label}", s.seconds, s.reference, s.reset)
            for i in range(repeats or default)
            for s in seq
        ]

    if n == 1:
        return rep([Step("Glove stationary on table", 60, "stationary")], 3)
    if n == 2:
        return rep(
            [
                Step(
                    "Recalibrate: stationary, rigid rotation, stationary",
                    0,
                    "calibration",
                    True,
                ),
                Step("Independent stationary hold", 30, "zero angular velocity"),
            ],
            5,
        )
    if n == 3:
        return rep(
            [
                Step(
                    "Recalibrate with straight fingers; rotate around multiple axes",
                    0,
                    "calibration",
                    True,
                ),
                Step("Independent rigid-hand multi-axis motion", 20, "rigid hand"),
            ],
            10,
        )
    if n == 4:
        return rep(
            [
                Step(x, 5, y)
                for x, y in [
                    ("Open horizontal", "open"),
                    ("Open tilted upwards", "open"),
                    ("Open vertical", "open"),
                    ("Open tilted sideways", "open"),
                    ("Open horizontal again", "open"),
                    ("Close hand", "closed"),
                    ("Tilt closed hand", "closed"),
                    ("Open hand", "open"),
                ]
            ],
            5,
        )
    if n == 5:
        return rep(
            [
                Step(f"Hold hand at {a} degrees using angle jig; pitch only", 5, str(a))
                for a in [0, 30, 60, 0, -30, -60, 0]
            ],
            5,
        )
    if n == 6:
        return rep(
            [
                Step("Open hand at varied orientation", 3, "HAND_OPEN"),
                Step("Partially flex fingers", 3, "HAND_UNKNOWN"),
                Step("Close hand at varied orientation", 3, "HAND_CLOSED"),
            ],
            30,
        )
    if n == 7:
        commands = {
            "w": "forward",
            "s": "backward",
            "a": "left",
            "d": "right",
            "q": "forward left",
            "e": "forward right",
            "z": "backward left",
            "c": "backward right",
            "x": "stop (open hand)",
        }
        seq = [
            Step("Request " + v, 4, k)
            for k, v in commands.items()
            for _ in range(repeats or 10)
        ]
        random.Random(seed).shuffle(seq)
        return seq
    if n == 8:
        return rep(
            [
                Step(
                    f"At {d} m, {env}; motors disabled; maintain STOP; log receiver separately",
                    30,
                    f"{d} m {env}",
                )
                for d, env in [
                    (0.5, "LOS"),
                    (1, "LOS"),
                    (3, "LOS"),
                    (5, "LOS"),
                    (10, "LOS"),
                    (5, "obstructed"),
                ]
            ],
            3,
        )
    if n == 9:
        return rep(
            [
                Step(x, 0, "STOP expected")
                for x in [
                    "Open hand while commanding motion",
                    "Partially flex fingers",
                    "Exceed tilt limit",
                    "Press Space to disarm",
                    "Interrupt sensor stream if possible without closing controller",
                    "Interrupt ESP-NOW link safely",
                    "Recalibrate while armed",
                    "Try closed hand before arming",
                ]
            ],
            5,
        )
    if n == 10:
        return rep(
            [
                Step(
                    f"Film robot moving {d}; use fixed floor reference; stop after 2 seconds",
                    2,
                    d,
                )
                for d in [
                    "forward",
                    "backward",
                    "left",
                    "right",
                    "forward left",
                    "forward right",
                    "backward left",
                    "backward right",
                ]
            ],
            5,
        )
    if n == 11:
        return [
            Step(
                "Representative usage; vary hand configurations, tilts and rest",
                daily_minutes * 60,
                "daily usage",
            )
        ]
    if n == 12:
        return rep(
            [
                Step("Stationary processing", 30, "stationary"),
                Step("Continuous varied hand movement", 30, "dynamic"),
            ],
            3,
        )
    raise ValueError(n)


TESTS = {
    "stationary": 1,
    "gyro_calibration": 2,
    "coordinate_alignment": 3,
    "relative_orientation": 4,
    "sensor_fusion": 5,
    "threshold_validation": 6,
    "control_accuracy": 7,
    "communication": 8,
    "failsafe": 9,
    "trajectory": 10,
    "daily_recordings": 11,
    "efficiency": 12,
}


def main():
    p = argparse.ArgumentParser(description="Guided development test")
    p.add_argument("--test", required=True, choices=TESTS)
    p.add_argument("--port", default=None)
    p.add_argument("--repeats", type=int)
    p.add_argument("--minutes", type=float, default=15)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument(
        "--allow-motion",
        action="store_true",
        help="Permit manual E arming; only with safe physical setup",
    )
    args = p.parse_args()
    name = args.test
    n = TESTS[name]
    from controller.main import App
    from controller.config import PORT
    import matplotlib.pyplot as plt

    if args.port is None:
        args.port = PORT
    if (args.repeats is not None and args.repeats < 1) or args.minutes <= 0:
        p.error("Positive repeats/minutes required")
    if args.allow_motion and n not in (7, 9, 10, 11):
        p.error("Motion not permitted for this test")
    steps = protocol(n, args.repeats, args.seed, args.minutes)
    app = App(args.port, name)
    # Fix old Phase 1 axes iterator too, without replacing user's files.
    app.ui.axes = app.ui.fig.axes[:4]
    f = (app.log.directory / "test_steps.csv").open("w", newline="", encoding="utf-8")
    w = csv.writer(f)
    w.writerow(["step", "label", "reference", "event", "elapsed_s", "note"])
    app.log.save_json(
        "test_protocol.json",
        {
            "test": n,
            "seed": args.seed,
            "allow_motion": args.allow_motion,
            "steps": [vars(s) for s in steps],
        },
    )
    fig = app.ui.fig
    prompt = fig.text(0.02, 0.105, "", fontsize=9, wrap=True)
    idx = 0
    started = None
    state = "waiting"
    original_tick = app.tick
    original_key = app.key

    def record(event, note=""):
        s = steps[idx]
        w.writerow([idx + 1, s.label, s.reference, event, app.log.elapsed(), note])
        f.flush()
        app.log.event("test_" + event, f"{idx+1}: {s.label}; {note}")
        app.log.flush(True)

    def stop():
        app.control.armed = False
        app.send("x", True)

    def show():
        if idx >= len(steps):
            prompt.set_text("Test finished. Close window to finalise files.")
            return
        s = steps[idx]
        if state == "waiting":
            text = "Prepare: " + s.label + " | Enter to start"
        elif state == "active":
            text = (
                s.label
                + " | "
                + (
                    f"{max(0,s.seconds-(time.monotonic()-started)):.1f}s remaining"
                    if s.seconds
                    else "Enter to finish"
                )
            )
        else:
            text = "Step finished: P pass / F fail / Enter next (no judgement)"
        prompt.set_text(f"{idx+1}/{len(steps)} | " + text)

    def finish():
        nonlocal state
        stop()
        record("end")
        state = "review"
        show()

    def advance(note):
        nonlocal idx, state, started
        record("observation", note)
        idx += 1
        state = "waiting"
        started = None
        if idx >= len(steps):
            stop()
        show()

    def key(k):
        nonlocal state, started
        if k == "e" and (
            not args.allow_motion or state != "active" or idx >= len(steps)
        ):
            return
        if idx >= len(steps):
            if k == " ":
                original_key(k)
            return
        if k == "enter":
            if state == "waiting":
                if app.cal.phase != "run" and not steps[idx].reset:
                    print("Complete calibration first.")
                    return
                stop()
                record("start")
                started = time.monotonic()
                state = "active"
                if steps[idx].reset:
                    app.reset()
                show()
            elif state == "active":
                finish()
            else:
                advance("not assessed")
        elif state == "review" and k in ("p", "f"):
            advance("pass" if k == "p" else "fail")
        else:
            original_key(k)

    def tick():
        original_tick()
        if idx >= len(steps):
            return
        if state == "active":
            s = steps[idx]
            if s.reset and app.cal.phase == "run":
                finish()
            elif s.seconds and time.monotonic() - started >= s.seconds:
                finish()
            elif s.seconds:
                show()

    app.tick = tick
    app.key = key
    print(
        "Complete calibration. Enter starts each step; P/F records manual observation; Enter skips judgement. Space disarms."
    )
    print(
        "Motors must be physically disabled for sensing and communication tests. For movement tests use a clear area, low speed and accessible power cutoff."
    )
    show()
    try:
        app.ui.run()
    finally:
        try:
            if idx < len(steps) and state == "active":
                record("aborted")
        finally:
            f.close()
            app.close()
            plt.close(fig)


if __name__ == "__main__":
    main()
