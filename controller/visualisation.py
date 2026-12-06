from collections import deque
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from matplotlib.widgets import Button

from .config import (
    WINDOW,
    DT,
    NAMES,
    OPEN_THRESHOLD,
    CLOSED_THRESHOLD
)
from .control_logic import NAMES_CMD

class Visualisation:
    def __init__(self, app):
        self.app = app

        self.times = deque(maxlen=WINDOW)
        self.history = []

        for i in range(6):
            self.history.append(deque(maxlen=WINDOW))

        self.fig, axes = plt.subplots(2,2,figsize=(13,8))
        self.axes = axes.flatten()
        self.lines = []

        self.fig.suptitle('Robotic glove - relative orientation')

        self.setup_graphs()
        self.setup_interface()

    def setup_graphs(self):
        for i in range(4):
            ax = self.axes[i]

            if i < 3:
                ax.set_title(NAMES[i] + ' - relative rotation')
            else:
                ax.set_title(NAMES[i] + ' - orientation change')

            ax.set_xlabel('Elapsed time (s)')
            ax.set_ylabel('Angle (degrees)')
            ax.grid(alpha=0.3)

            if i < 3:
                ax.set_ylim(0, 180)

                ax.axhspan(
                    0, OPEN_THRESHOLD,
                    color='green',
                    alpha=0.12
                )

                ax.axhline(
                    CLOSED_THRESHOLD,
                    color='orange',
                    linestyle='--'
                )

                line = ax.plot(
                    [], [], label='Relative rotation'
                )[0]

                self.lines.append(line)

            else:
                ax.set_ylim(-180, 180)

                for name in ['Roll', 'Pitch', 'Yaw']:
                    line = ax.plot([], [], label=name)[0]
                    self.lines.append(line)

            ax.legend(loc='upper left')

    def setup_interface(self):
        self.fig.tight_layout(rect=[0, 0.13, 1, 0.95])

        self.status = self.fig.text(
            0.02, 0.075, 'Starting'
        )

        self.state = self.fig.text(
            0.02, 0.035, 'Calibrating'
        )

        self.cmd = self.fig.text(
            0.45, 0.035, 'Robot: STOP'
        )

        button_axes = self.fig.add_axes(
            [0.76, 0.025, 0.21, 0.055]
        )

        self.button = Button(button_axes, 'Recalibrate')

        self.button.on_clicked(self.recalibrate)

        self.fig.canvas.mpl_connect(
            'key_press_event', self.key_pressed
        )

    def recalibrate(self, event):
        self.app.reset()

    def key_pressed(self, event):
        self.app.key(event.key)

    def clear(self):
        self.times.clear()

        for history in self.history:
            history.clear()

    def add(self, t, angles, tilt):
        self.times.append(t)

        values = []

        for angle in angles:
            values.append(angle)

        for angle in tilt:
            values.append(angle)

        for history, value in zip(self.history, values):
            history.append(value)

    def update(self, frame):
        try:
            self.app.tick()

        except Exception as exc:
            self.status.set_text(f'ERROR: {exc}')
            self.ani.event_source.stop()
            self.app.close()
            raise

        times = list(self.times)

        for line, history in zip(self.lines, self.history):
            line.set_data(times, list(history))

        if len(self.times) > 0:
            end = self.times[-1]
        else:
            end = 0

        window_duration = WINDOW * DT

        start = max(0, end - window_duration)
        end = max(window_duration, end)

        for ax in self.axes:
            ax.set_xlim(start, end)

        self.status.set_text(self.app.status)

        confirmed = self.app.control.confirmed

        if not confirmed:
            confirmed = 'Calibrating'

        self.state.set_text(str(confirmed))

        command = self.app.io.last_command
        command_name = NAMES_CMD.get(command, 'STOP')

        self.cmd.set_text('Robot: ' + command_name)

        return self.lines

    def run(self):
        self.ani = FuncAnimation(
            self.fig,
            self.update,
            interval=50,
            blit=False,
            cache_frame_data=False
        )

        plt.show()