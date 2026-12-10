"""Manual ground-truth labels with a non-blocking two-second countdown."""

import argparse
import csv
import math
import time

from controller.config import PORT
from controller.main import App
import matplotlib.pyplot as plt
from matplotlib.widgets import Button

# Label, expected hand configuration, intended command (not a motor command).
ACTIONS = [
    ("Stationary", "", ""),
    ("Open hand", "HAND_OPEN", "x"),
    ("Closed neutral", "HAND_CLOSED", "x"),
    ("Partial hand", "HAND_UNKNOWN", "x"),
    ("Forward", "HAND_CLOSED", "w"),
    ("Backward", "HAND_CLOSED", "s"),
    ("Left", "HAND_CLOSED", "a"),
    ("Right", "HAND_CLOSED", "d"),
    ("Forward left", "HAND_CLOSED", "q"),
    ("Forward right", "HAND_CLOSED", "e"),
    ("Backward left", "HAND_CLOSED", "z"),
    ("Backward right", "HAND_CLOSED", "c"),
    ("Open hand tilt", "HAND_OPEN", "x"),
    ("Wrist rotation", "", ""),
    ("Free movement", "", ""),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=PORT)
    parser.add_argument(
        "--minutes",
        type=float,
        default=None,
        help="Optional session limit after calibration",
    )
    parser.add_argument(
        "--allow-motion",
        action="store_true",
        help="Permit manual arming with E during action intervals",
    )
    args = parser.parse_args()
    if args.minutes is not None and (
        not math.isfinite(args.minutes) or args.minutes <= 0
    ):
        parser.error("--minutes must be positive")
    app = App(args.port, "11_daily_recording")
    fig = app.ui.fig
    original_tick, original_key, original_reset, original_close = (
        app.tick,
        app.key,
        app.reset,
        app.close,
    )
    app.ui.axes = fig.axes[:4]
    f = (app.log.directory / "action_labels.csv").open(
        "w", newline="", encoding="utf-8"
    )
    writer = csv.writer(f)
    writer.writerow(
        [
            "label_id",
            "start_s",
            "end_s",
            "duration_s",
            "action",
            "expected_hand",
            "intended_command",
            "end_reason",
        ]
    )
    f.flush()
    pending = active = None
    deadline = start = None
    label_id = 0
    session_start = None
    closed = False
    buttons = []
    fig.set_size_inches(14, 10)
    fig.subplots_adjust(
        left=0.07, right=0.97, bottom=0.40, top=0.92, hspace=0.45, wspace=0.25
    )
    app.ui.status.set_position((0.02, 0.08))
    app.ui.state.set_position((0.02, 0.045))
    app.ui.cmd.set_position((0.45, 0.045))
    app.ui.button.ax.set_position([0.78, 0.025, 0.19, 0.055])
    prompt = fig.text(
        0.5,
        0.355,
        "Complete calibration first",
        ha="center",
        fontsize=15,
        weight="bold",
    )
    fig.text(
        0.5,
        0.325,
        "Choose action → prepare for 2 seconds → perform on GO → Stop action",
        ha="center",
        fontsize=10,
    )
    fig.text(
        0.5,
        0.112,
        "Labels are manual annotations, not movement commands. Space disarms.",
        ha="center",
        fontsize=10,
    )

    def stop_motor():
        app.control.armed = False
        app.send("x", True)

    def stop_action(reason="stop_button"):
        nonlocal pending, active, deadline, start
        if active is not None:
            end = app.log.elapsed()
            writer.writerow([label_id, start, end, end - start, *active, reason])
            f.flush()
            app.log.event("action_end", f"{label_id}: {active[0]} ({reason})")
        elif pending is not None:
            app.log.event("action_cancelled", pending[0])
        pending = active = deadline = start = None
        stop_motor()
        app.log.flush(True)
        prompt.set_text("Unlabelled — recording continues")
        fig.canvas.draw_idle()

    def select(action):
        nonlocal pending, deadline
        if app.cal.phase != "run":
            prompt.set_text("Complete calibration first")
            return
        if active is not None or pending is not None:
            stop_action("action_changed")
        else:
            stop_motor()
        pending = action
        deadline = time.monotonic() + 2.0
        app.log.event("action_countdown", action[0])
        prompt.set_text(f"Prepare: {action[0]} — 2")
        fig.canvas.draw_idle()

    for i, action in enumerate(ACTIONS):
        row, col = divmod(i, 5)
        button = Button(
            fig.add_axes([0.025 + col * 0.195, 0.265 - row * 0.05, 0.185, 0.043]),
            action[0],
        )
        button.on_clicked(lambda event, a=action: select(a))
        buttons.append(button)
    stop_button = Button(
        fig.add_axes([0.35, 0.122, 0.30, 0.043]),
        "STOP ACTION",
        color="#efb1b1",
        hovercolor="#e58b8b",
    )
    stop_button.on_clicked(lambda event: stop_action())
    buttons.append(stop_button)

    def tick():
        nonlocal pending, active, deadline, start, label_id, session_start
        original_tick()
        now = time.monotonic()
        if app.cal.phase != "run":
            prompt.set_text("Complete calibration first")
            return
        if session_start is None:
            session_start = now
            prompt.set_text("Unlabelled — choose an action")
        if args.minutes is not None and now - session_start >= args.minutes * 60:
            stop_action("session_limit")
            plt.close(fig)
            return
        if pending is not None:
            remaining = deadline - now
            if remaining > 0:
                prompt.set_text(f"Prepare: {pending[0]} — {math.ceil(remaining)}")
            else:
                active, pending = pending, None
                start = app.log.elapsed()
                label_id += 1
                app.log.event("action_start", f"{label_id}: {active[0]}")
                app.log.flush(True)
                prompt.set_text(f"GO — {active[0]}")
        elif active is not None:
            prompt.set_text(f"GO — {active[0]} | {app.log.elapsed()-start:.1f} s")

    def key(k):
        if k == "e" and (not args.allow_motion or active is None):
            return
        if k == " ":
            stop_action("space_disarm")
        original_key(k)

    def reset():
        stop_action("recalibration")
        original_reset()

    def close():
        nonlocal closed
        if closed:
            return
        closed = True
        try:
            stop_action("session_closed")
        finally:
            try:
                f.close()
            finally:
                original_close()

    app.tick, app.key, app.reset, app.close = tick, key, reset, close
    print(
        "Complete calibration, then select an action. Wait for GO. Stop action ends the label, not the recording."
    )
    print(
        "Motor power should be disconnected for sensing tests. Motion is disabled by default."
    )
    try:
        app.ui.run()
    finally:
        app.close()


if __name__ == "__main__":
    main()
