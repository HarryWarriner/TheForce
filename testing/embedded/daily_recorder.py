"""Standalone glove recording with manual ground-truth labels."""

import argparse
import math
import time
from collections import deque

import matplotlib.pyplot as plt
from matplotlib.widgets import Button

from .telemetry_logger import Logger, parse

from controller.config import (
    PORT,
    OPEN_THRESHOLD,
    CLOSED_THRESHOLD,
    TILT_THRESHOLD,
    TILT_RELEASE,
    MAX_ROLL,
    MAX_PITCH
)


# ==========================================
# CONFIGURATION
# ==========================================

COUNTDOWN = 2.0
TELEMETRY_TIMEOUT = 1.0
PLOT_WINDOW = 10.0
GUI_INTERVAL = 50

# Label, expected hand configuration, intended command.
# These are annotations only, not movement commands.

ACTIONS = [
    ('Stationary', '', ''),
    ('Open hand', 'HAND_OPEN', 'x'),
    ('Closed neutral', 'HAND_CLOSED', 'x'),
    ('Partial hand', 'HAND_UNKNOWN', 'x'),
    ('Forward', 'HAND_CLOSED', 'w'),
    ('Backward', 'HAND_CLOSED', 's'),
    ('Left', 'HAND_CLOSED', 'a'),
    ('Right', 'HAND_CLOSED', 'd'),
    ('Forward left', 'HAND_CLOSED', 'q'),
    ('Forward right', 'HAND_CLOSED', 'e'),
    ('Backward left', 'HAND_CLOSED', 'z'),
    ('Backward right', 'HAND_CLOSED', 'c'),
    ('Open hand tilt', 'HAND_OPEN', 'x'),
    ('Wrist rotation', '', ''),
    ('Free movement', '', ''),
]


# ==========================================
# TELEMETRY LOGGER
# ==========================================

class DailyLogger(Logger):

    def __init__(self, *args, **kwargs):

        self.plot_sample = None

        super().__init__(*args, **kwargs)

    def accept(self, line, is_rx=False):

        # Record all telemetry using the existing logger.
        super().accept(line, is_rx)

        if is_rx or not line.startswith('T,'):
            return

        try:
            seq, us, phase, armed, cmd, angles, processing, raw = parse(line)

        except ValueError:
            return

        # Store latest processed angles for visualisation.
        self.plot_sample = (
            self.latest[0],
            phase,
            tuple(angles)
        )


# ==========================================
# MAIN
# ==========================================

def main():

    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        '--port',
        default=PORT
    )

    parser.add_argument(
        '--receiver-port',
        default=None
    )

    parser.add_argument(
        '--minutes',
        type=float,
        default=None
    )

    parser.add_argument(
        '--root',
        default='data/standalone'
    )

    args = parser.parse_args()

    if args.minutes is not None:

        if not math.isfinite(args.minutes) or args.minutes <= 0:
            parser.error('--minutes must be positive')

    print('==========================================')
    print('TheForce - Standalone Daily Recorder')
    print('==========================================')

    print('Calibration and arming are performed on the glove.')
    print('This application does not send movement commands.')
    print('Physically disconnect the robot motors before recording.')

    confirmation = input(
        'Confirm motors disconnected by typing YES: '
    ).strip()

    if confirmation != 'YES':
        return

    log = DailyLogger(
        args.port,
        'daily_recordings',
        args.root,
        args.receiver_port
    )

    try:

        log.enable()

        run_gui(log, args.minutes)

    finally:

        log.close()


# ==========================================
# RECORDING GUI
# ==========================================

def run_gui(log, minutes):

    # ======================================
    # CSV FILES
    # ======================================

    labels = log.writer(
        'action_labels.csv',
        [
            'label_id',
            'start_s',
            'end_s',
            'duration_s',
            'action',
            'expected_hand',
            'intended_command',
            'end_reason'
        ]
    )

    events = log.writer(
        'annotation_events.csv',
        [
            'elapsed_s',
            'event',
            'detail'
        ]
    )

    def event(name, detail=''):

        log.write(
            events,
            [log.elapsed(), name, detail]
        )

    event(
        'display_thresholds',
        f'open={OPEN_THRESHOLD}, '
        f'closed={CLOSED_THRESHOLD}, '
        f'activation={TILT_THRESHOLD}, '
        f'release={TILT_RELEASE}, '
        f'max_roll={MAX_ROLL}, '
        f'max_pitch={MAX_PITCH}'
    )

    # ======================================
    # RECORDING STATE
    # ======================================

    pending = None
    active = None

    deadline = None
    start = None

    label_id = 0

    session_start = None

    closed = False

    # ======================================
    # PLOT DATA
    # ======================================

    times = deque(maxlen=2000)

    values = [
        deque(maxlen=2000)
        for _ in range(6)
    ]

    last_plot_time = None

    # ======================================
    # FIGURE SETUP
    # ======================================

    fig, axes = plt.subplots(
        2, 2,
        figsize=(14, 10)
    )

    fig.canvas.manager.set_window_title(
        'TheForce - Standalone Daily Recorder'
    )

    fig.subplots_adjust(
        left=.08,
        right=.96,
        bottom=.40,
        top=.91,
        hspace=.45,
        wspace=.25
    )

    fig.suptitle(
        'TheForce - Standalone Daily Recording',
        fontsize=18,
        weight='bold'
    )

    # ======================================
    # GRAPH CONFIGURATION
    # ======================================

    plot_config = [

        (
            'Finger relative angles',
            [
                (0, 'Thumb (monitoring only)'),
                (1, 'Index'),
                (2, 'Middle')
            ]
        ),

        (
            'Hand roll',
            [(3, 'Roll')]
        ),

        (
            'Hand pitch',
            [(4, 'Pitch')]
        ),

        (
            'Hand yaw',
            [(5, 'Yaw')]
        )
    ]

    lines = []

    for i, (ax, (title, channels)) in enumerate(
        zip(axes.flat, plot_config)
    ):

        ax.set_title(title)

        ax.set_xlabel('Elapsed time (s)')

        ax.set_ylabel('Angle (degrees)')

        ax.grid(
            True,
            alpha=0.25
        )

        ax.set_xlim(
            0,
            PLOT_WINDOW
        )

        # Create live sensor traces.

        for index, name in channels:

            line, = ax.plot(
                [],
                [],
                label=name,
                linewidth=1.5
            )

            lines.append(
                (index, line)
            )

        # ==================================
        # FINGER THRESHOLDS
        # ==================================

        if i == 0:

            ax.set_ylim(
                0,
                180
            )

            # Open region

            ax.axhspan(
                0,
                OPEN_THRESHOLD,
                color='green',
                alpha=0.12
            )

            # Closed region

            ax.axhspan(
                CLOSED_THRESHOLD,
                180,
                color='orange',
                alpha=0.12
            )

            # Open threshold

            ax.axhline(
                OPEN_THRESHOLD,
                color='green',
                linestyle='--',
                linewidth=1.2,
                label=f'Open: {OPEN_THRESHOLD}°'
            )

            # Closed threshold

            ax.axhline(
                CLOSED_THRESHOLD,
                color='orange',
                linestyle='--',
                linewidth=1.2,
                label=f'Closed: {CLOSED_THRESHOLD}°'
            )

            ax.set_yticks(
                sorted(set([
                    0,
                    OPEN_THRESHOLD,
                    CLOSED_THRESHOLD,
                    90,
                    135,
                    180
                ]))
            )

        # ==================================
        # ROLL AND PITCH THRESHOLDS
        # ==================================

        elif i in (1, 2):

            if i == 1:

                limit = MAX_ROLL

                lower = -180
                upper = 180

            else:

                limit = MAX_PITCH

                lower = -90
                upper = 90

            ax.set_ylim(
                lower,
                upper
            )

            # Neutral region

            ax.axhspan(
                -TILT_RELEASE,
                TILT_RELEASE,
                color='green',
                alpha=0.12
            )

            # Unsafe orientation regions

            ax.axhspan(
                lower,
                -limit,
                color='red',
                alpha=0.08
            )

            ax.axhspan(
                limit,
                upper,
                color='red',
                alpha=0.08
            )

            for sign in (-1, 1):

                # Direction activation threshold

                ax.axhline(
                    sign * TILT_THRESHOLD,
                    color='orange',
                    linestyle='--',
                    linewidth=1.2,
                    label=(
                        f'Activation: ±{TILT_THRESHOLD}°'
                        if sign == 1
                        else None
                    )
                )

                # Direction release threshold

                ax.axhline(
                    sign * TILT_RELEASE,
                    color='green',
                    linestyle=':',
                    linewidth=1.2,
                    label=(
                        f'Release: ±{TILT_RELEASE}°'
                        if sign == 1
                        else None
                    )
                )

                # Safety limit

                ax.axhline(
                    sign * limit,
                    color='red',
                    linestyle='--',
                    linewidth=1.2,
                    label=(
                        f'Limit: ±{limit}°'
                        if sign == 1
                        else None
                    )
                )

            # Zero reference

            ax.axhline(
                0,
                color='grey',
                linewidth=0.7,
                alpha=0.6
            )

        # ==================================
        # YAW
        # ==================================

        else:

            ax.set_ylim(
                -180,
                180
            )

            ax.axhline(
                0,
                color='grey',
                linestyle=':',
                linewidth=1
            )

        # Prevent live measurements from
        # changing the vertical axis limits.

        ax.set_autoscaley_on(False)

        ax.legend(
            loc='upper right',
            fontsize=8
        )

    # ======================================
    # STATUS DISPLAYS
    # ======================================

    prompt = fig.text(
        .5,
        .355,
        'Waiting for glove calibration',
        ha='center',
        fontsize=16,
        weight='bold'
    )

    fig.text(
        .5,
        .325,
        'Choose action → Prepare for 2 seconds → '
        'Perform on GO → Stop action',
        ha='center',
        fontsize=10
    )

    status = fig.text(
        .025,
        .078,
        'Waiting for telemetry...',
        fontsize=11
    )

    packet_status = fig.text(
        .025,
        .045,
        '',
        fontsize=10
    )

    command_status = fig.text(
        .65,
        .078,
        'Command: --',
        fontsize=12,
        weight='bold'
    )

    duration_status = fig.text(
        .65,
        .045,
        'Recording: 0.0 s',
        fontsize=10
    )

    fig.text(
        .5,
        .11,
        'Calibrate and arm using the glove. '
        'STOP ACTION ends the label only.',
        ha='center',
        fontsize=10
    )

    buttons = []

    # ======================================
    # TELEMETRY STATE
    # ======================================

    def telemetry_fresh():

        latest = log.latest

        return (
            latest is not None
            and log.elapsed() - latest[0]
            < TELEMETRY_TIMEOUT
        )

    def glove_ready():

        latest = log.latest

        return (
            latest is not None
            and telemetry_fresh()
            and log.ready
            and latest[1] == 3
            and log.error is None
        )

    # ======================================
    # STOP ACTION
    # ======================================

    def stop_action(reason='stop_button'):

        nonlocal pending, active
        nonlocal deadline, start

        if active is not None:

            end = log.elapsed()

            log.write(
                labels,
                [
                    label_id,
                    start,
                    end,
                    end - start,
                    *active,
                    reason
                ]
            )

            event(
                'action_end',
                f'{label_id}: {active[0]} ({reason})'
            )

        elif pending is not None:

            event(
                'action_cancelled',
                f'{pending[0]} ({reason})'
            )

        pending = None
        active = None
        deadline = None
        start = None

        prompt.set_text(
            'Unlabelled - recording continues'
        )

        prompt.set_color('black')

        fig.canvas.draw_idle()

    # ======================================
    # SELECT ACTION
    # ======================================

    def select_action(action):

        nonlocal pending, deadline

        if not glove_ready():

            prompt.set_text(
                'Complete calibration on the glove first'
            )

            prompt.set_color('orange')

            return

        if active is not None or pending is not None:

            stop_action(
                'action_changed'
            )

        pending = action

        deadline = (
            time.monotonic() + COUNTDOWN
        )

        event(
            'action_countdown',
            action[0]
        )

        prompt.set_text(
            f'Prepare: {action[0]} - 2'
        )

        prompt.set_color('orange')

        fig.canvas.draw_idle()

    # ======================================
    # ACTION BUTTONS
    # ======================================

    for i, action in enumerate(ACTIONS):

        row, col = divmod(i, 5)

        button_ax = fig.add_axes([
            .025 + col * .195,
            .265 - row * .05,
            .185,
            .043
        ])

        button = Button(
            button_ax,
            action[0]
        )

        button.on_clicked(
            lambda event, a=action: select_action(a)
        )

        buttons.append(button)

    # Stop button

    stop_button = Button(
        fig.add_axes([
            .35,
            .122,
            .30,
            .043
        ]),
        'STOP ACTION',
        color='#efb1b1',
        hovercolor='#e58b8b'
    )

    stop_button.on_clicked(
        lambda event: stop_action()
    )

    buttons.append(stop_button)

    # ======================================
    # RESET PLOTS
    # ======================================

    def reset_plots():

        nonlocal last_plot_time

        times.clear()

        for channel in values:
            channel.clear()

        last_plot_time = None

        for index, line in lines:
            line.set_data([], [])

    # ======================================
    # LIVE PLOT UPDATE
    # ======================================

    def update_plots():

        nonlocal last_plot_time

        sample = log.plot_sample

        if sample is None:
            return

        timestamp, phase, angles = sample

        if timestamp == last_plot_time:
            return

        last_plot_time = timestamp

        if phase != 3:
            return

        times.append(timestamp)

        for i, angle in enumerate(angles):

            values[i].append(angle)

        # Remove samples outside the plot window.

        while (
            times
            and timestamp - times[0] > PLOT_WINDOW
        ):

            times.popleft()

            for channel in values:

                channel.popleft()

        # Update sensor traces.

        for index, line in lines:

            line.set_data(
                list(times),
                list(values[index])
            )

        # Only update the horizontal axis.
        # Vertical limits remain fixed.

        for ax in axes.flat:

            ax.set_xlim(
                max(0, timestamp - PLOT_WINDOW),
                max(PLOT_WINDOW, timestamp)
            )

    # ======================================
    # MAIN GUI UPDATE LOOP
    # ======================================

    def tick():

        nonlocal pending, active, deadline
        nonlocal start, label_id, session_start

        if closed:
            return

        now = time.monotonic()

        latest = log.latest

        # ----------------------------------
        # Packet statistics
        # ----------------------------------

        packet_status.set_text(
            f'Valid packets: {log.valid} | '
            f'Invalid packets: {log.invalid}'
        )

        duration_status.set_text(
            f'Recording: {log.elapsed():.1f} s'
        )

        # ----------------------------------
        # Session time limit
        # ----------------------------------

        if (
            session_start is not None
            and minutes is not None
            and now - session_start >= minutes * 60
        ):

            stop_action(
                'session_limit'
            )

            plt.close(fig)

            return

        # ----------------------------------
        # Serial error
        # ----------------------------------

        if log.error is not None:

            stop_action(
                'serial_error'
            )

            status.set_text(
                'Serial reader error'
            )

            status.set_color('red')

            prompt.set_text(
                str(log.error)
            )

            print(
                'Serial reader error:',
                log.error
            )

            plt.close(fig)

            return

        # ----------------------------------
        # Telemetry connection
        # ----------------------------------

        if not telemetry_fresh():

            if active is not None or pending is not None:

                stop_action(
                    'telemetry_lost'
                )

            reset_plots()

            status.set_text(
                'Waiting for telemetry'
            )

            status.set_color('red')

            command_status.set_text(
                'Command: --'
            )

            prompt.set_text(
                'No recent glove telemetry'
            )

            prompt.set_color('red')

            fig.canvas.draw_idle()

            return

        # ----------------------------------
        # Calibration
        # ----------------------------------

        if not glove_ready():

            if active is not None or pending is not None:

                stop_action(
                    'recalibration'
                )

            reset_plots()

            status.set_text(
                'Glove calibrating'
            )

            status.set_color('orange')

            command_status.set_text(
                'Command: --'
            )

            prompt.set_text(
                'Complete calibration using the glove button'
            )

            prompt.set_color('orange')

            fig.canvas.draw_idle()

            return

        # ----------------------------------
        # Start session after calibration
        # ----------------------------------

        if session_start is None:

            session_start = now

            event(
                'session_ready'
            )

            prompt.set_text(
                'Unlabelled - choose an action'
            )

            prompt.set_color('black')

        # ----------------------------------
        # Armed state and command
        # ----------------------------------

        armed = bool(latest[2])

        command = latest[3]

        if armed:

            status.set_text(
                'Glove: ARMED'
            )

            status.set_color('green')

        else:

            status.set_text(
                'Glove: READY - DISARMED'
            )

            status.set_color('orange')

        command_status.set_text(
            f'Command: {command}'
        )

        # ----------------------------------
        # Action countdown
        # ----------------------------------

        if pending is not None:

            remaining = deadline - now

            if remaining > 0:

                prompt.set_text(
                    f'Prepare: {pending[0]} - '
                    f'{math.ceil(remaining)}'
                )

                prompt.set_color('orange')

            else:

                active = pending

                pending = None
                deadline = None

                start = log.elapsed()

                label_id += 1

                event(
                    'action_start',
                    f'{label_id}: {active[0]}'
                )

                prompt.set_text(
                    f'GO - {active[0]}'
                )

                prompt.set_color('green')

        # ----------------------------------
        # Active recording
        # ----------------------------------

        elif active is not None:

            prompt.set_text(
                f'GO - {active[0]} | '
                f'{log.elapsed() - start:.1f} s'
            )

            prompt.set_color('green')

        # ----------------------------------
        # Unlabelled recording
        # ----------------------------------

        else:

            prompt.set_text(
                'Unlabelled - choose an action'
            )

            prompt.set_color('black')

        update_plots()

        fig.canvas.draw_idle()

    # ======================================
    # KEYBOARD CONTROLS
    # ======================================

    def key(event):

        if event.key in (' ', 'space'):

            stop_action(
                'space_pressed'
            )

        elif event.key == 'escape':

            plt.close(fig)

    # ======================================
    # SHUTDOWN
    # ======================================

    def close(event=None):

        nonlocal closed

        if closed:
            return

        closed = True

        timer.stop()

        stop_action(
            'session_closed'
        )

        print('Recording ended.')
        print('Manually disarm the glove.')

    fig.canvas.mpl_connect(
        'key_press_event',
        key
    )

    fig.canvas.mpl_connect(
        'close_event',
        close
    )

    # ======================================
    # GUI TIMER
    # ======================================

    timer = fig.canvas.new_timer(
        interval=GUI_INTERVAL
    )

    timer.add_callback(tick)

    timer.start()

    print('Calibrate using the physical glove button.')
    print('Select an action and wait for GO.')
    print('Space ends the current annotation.')
    print('Escape closes the recording.')

    try:

        plt.show()

    finally:

        close()


if __name__ == '__main__':

    main()