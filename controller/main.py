import argparse
import time
from .config import PORT
from .serial_manager import SerialManager
from .calibration import Calibration
from .sensor_fusion import SensorFusion
from .control_logic import ControlLogic
from .data_logger import DataLogger
from .visualisation import Visualisation

class App:
    def __init__(self, port, session):
        self.io = SerialManager(port)
        try:
            self.log = DataLogger(session,port)
        except Exception:
            self.io.close()
            raise
        self.cal = Calibration()
        self.control = ControlLogic()
        self.fusion = None
        self.last_packet = float('-inf')
        self.tilt = None
        self.status = self.cal.status
        self.calibration_id = 1
        self.closed = False
        self.log.event('calibration_start',self.calibration_id)
        try:
            self.ui = Visualisation(self)
        except Exception:
            self.close()
            raise
        print('Recording:',self.log.directory)

    def send(self, cmd, force=False):
        ns = self.io.send(cmd,force)
        if ns is not None: self.log.command(cmd,ns)

    def save_calibration(self):
        self.log.save_json(f'calibration_{self.calibration_id:03d}.json',self.cal.snapshot())

    def reset(self):
        if self.closed: return
        self.control.armed = False
        self.send('x',True)
        self.save_calibration()
        self.calibration_id += 1
        self.cal = Calibration()
        self.control = ControlLogic()
        self.fusion = None
        self.tilt = None
        self.last_packet = float('-inf')
        self.status = self.cal.status
        self.io.ser.reset_input_buffer()
        self.io.buffer.clear()
        self.ui.clear()
        self.log.event('calibration_start',self.calibration_id)

    def key(self,key):
        if self.closed: return
        if key == ' ':
            self.control.armed = False
            self.send('x',True)
            self.log.event('disarm')
            self.status = 'Disarmed — E to arm with open hand'
        elif key == 'e':
            if self.control.arm(self.cal.phase=='run',time.monotonic()-self.last_packet):
                self.status = 'ARMED — Space to disarm'
                self.log.event('arm')
        elif key == 'm':
            self.log.event('manual_marker')
            self.log.flush(True)

    def tick(self):
        if self.closed: return
        for ns,v in self.io.packets():
            self.last_packet = ns/1e9
            sample_id = self.log.raw(ns,self.cal.phase,v)
            if self.cal.phase != 'run':
                before = len(self.cal.events)
                self.cal.update(v)
                self.status = self.cal.status
                if len(self.cal.events)!=before:
                    self.save_calibration()
                    self.log.event('calibration_attempt',str(self.cal.events[-1]))
                if self.cal.phase=='run':
                    self.fusion = SensorFusion(self.cal)
                    self.log.event('calibration_complete',self.calibration_id)
                continue
            start = time.perf_counter_ns()
            corrected,angles,self.tilt = self.fusion.update(v)
            self.control.observe(angles)
            ms = (time.perf_counter_ns()-start)/1e6
            self.log.result(sample_id,ns,corrected,angles,self.tilt,self.control,ms)
            self.ui.add(self.log.elapsed(ns),angles,self.tilt)
        was_armed = self.control.armed
        cmd = self.control.command(self.tilt,self.cal.phase=='run',time.monotonic()-self.last_packet)
        if was_armed and not self.control.armed:
            self.status = 'Data timeout — disarmed'
            self.log.event('data_timeout')
        self.send(cmd)
        self.log.flush()

    def close(self):
        if self.closed: return
        self.closed = True
        try:
            self.io.close()
        finally:
            try:
                self.save_calibration()
            finally:
                self.log.close(self.io.invalid)


def main():
    print("Starting glove controller...")

    p = argparse.ArgumentParser()
    p.add_argument('--port', default=PORT)
    p.add_argument('--session', default='11_daily_recording')
    args = p.parse_args()

    print(f"Connecting to {args.port}...")

    app = App(args.port, args.session)

    try:
        print("Opening visualisation...")
        app.ui.run()
    finally:
        app.close()


if __name__ == '__main__':
    main()