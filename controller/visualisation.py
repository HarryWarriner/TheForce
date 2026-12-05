from collections import deque
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from matplotlib.widgets import Button
from .config import *
from .control_logic import NAMES_CMD

class Visualisation:
    def __init__(self, app):
        self.app = app
        self.times = deque(maxlen=WINDOW)
        self.history = [deque(maxlen=WINDOW) for _ in range(6)]
        self.fig, axes = plt.subplots(2,2,figsize=(13,8))
        self.axes = axes.flatten()
        self.lines = []
        self.fig.suptitle('Robotic glove — relative orientation')
        for i, ax in enumerate(self.axes):
            ax.set_title(NAMES[i] + (' — relative rotation' if i<3 else ' — orientation change'))
            ax.set_xlabel('Host elapsed time (s)')
            ax.set_ylabel('Angle (degrees)')
            ax.grid(alpha=.3)
            if i<3:
                ax.set_ylim(0,180)
                ax.axhspan(0,OPEN_THRESHOLD,color='green',alpha=.12)
                ax.axhline(CLOSED_THRESHOLD,color='orange',linestyle='--')
                self.lines.append(ax.plot([],[],label='Relative rotation')[0])
            else:
                ax.set_ylim(-180,180)
                for name in ['Roll','Pitch','Yaw']:
                    self.lines.append(ax.plot([],[],label=name)[0])
            ax.legend(loc='upper left')
        self.fig.tight_layout(rect=[0,.13,1,.95])
        self.status = self.fig.text(.02,.075,'Starting')
        self.state = self.fig.text(.02,.035,'Calibrating')
        self.cmd = self.fig.text(.45,.035,'Robot: STOP')
        self.button = Button(self.fig.add_axes([.76,.025,.21,.055]),'Recalibrate')
        self.button.on_clicked(lambda event: app.reset())
        self.fig.canvas.mpl_connect('key_press_event',lambda event: app.key(event.key))

    def clear(self):
        self.times.clear()
        for h in self.history: h.clear()

    def add(self,t,angles,tilt):
        self.times.append(t)
        for h,v in zip(self.history,[*angles,*tilt]): h.append(v)

    def update(self, frame):
        try:
            self.app.tick()
        except Exception as exc:
            self.status.set_text(f'ERROR: {exc}')
            self.ani.event_source.stop()
            self.app.close()
            raise
        for line,h in zip(self.lines,self.history): line.set_data(list(self.times),list(h))
        end = self.times[-1] if self.times else 0
        for ax in self.axes: ax.set_xlim(max(0,end-WINDOW*DT),max(WINDOW*DT,end))
        self.status.set_text(self.app.status)
        self.state.set_text(str(self.app.control.confirmed or 'Calibrating'))
        self.cmd.set_text('Robot: '+NAMES_CMD.get(self.app.io.last_command,'STOP'))
        return self.lines

    def run(self):
        self.ani = FuncAnimation(self.fig,self.update,interval=50,blit=False,cache_frame_data=False)
        plt.show()
