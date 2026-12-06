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
        timestamp = self.io.send(cmd, force)

        if timestamp is not None:
            self.log.command(cmd, timestamp)

    def save_calibration(self):
        filename = f'calibration_{self.calibration_id:03d}.json'
        calibration_data = self.cal.snapshot()

        self.log.save_json(filename, calibration_data)

    def reset(self):
        if self.closed:
            return

        self.control.armed = False
        self.send('x', True)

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

        self.log.event('calibration_start', self.calibration_id)

    def key(self, key):
        if self.closed:
            return

        if key == ' ':
            self.control.armed = False
            self.send('x', True)

            self.log.event('disarm')

            self.status = 'Disarmed - E to arm with open hand'

        elif key == 'e':
            ready = self.cal.phase == 'run'
            age = time.monotonic() - self.last_packet

            armed = self.control.arm(ready, age)

            if armed:
                self.status = 'ARMED - Space to disarm'
                self.log.event('arm')

        elif key == 'm':
            self.log.event('manual_marker')
            self.log.flush(True)

    def process_calibration(self,v):
        previous_events = len(self.cal.events)

        self.cal.update(v)
        self.status = self.cal.status

        current_events = len(self.cal.events)

        if current_events != previous_events:
            self.save_calibration()

            latest_event = self.cal.events[-1]

            self.log.event(
                'calibration_attempt',
                str(latest_event)
            )

        if self.cal.phase == 'run':
            self.fusion = SensorFusion(self.cal)

            self.log.event(
                'calibration_complete',
                self.calibration_id
            )

    def process_measurements(self, sample_id, ns, v):
        start = time.perf_counter_ns()

        corrected, angles, self.tilt = self.fusion.update(v)

        self.control.observe(angles)

        elapsed_ns = time.perf_counter_ns() - start
        processing_ms = elapsed_ns / 1e6

        self.log.result(
            sample_id,
            ns,
            corrected,
            angles,
            self.tilt,
            self.control,
            processing_ms
        )

        elapsed_seconds = self.log.elapsed(ns)

        self.ui.add(
            elapsed_seconds,
            angles,
            self.tilt
        )

    def tick(self):
        if self.closed: 
            return
        
        for ns,v in self.io.packets():
            self.last_packet = ns / 1e9

            sample_id = self.log.raw(
                ns,
                self.cal.phase,
                v
            )

            if self.cal.phase != 'run':
                self.process_calibration(v)
                continue

            self.process_measurements(
                sample_id,
                ns,
                v
            )

        was_armed = self.control.armed

        ready = self.cal.phase == 'run'
        age = time.monotonic() - self.last_packet

        command = self.control.command(
            self.tilt,
            ready,
            age
        )

        if was_armed and not self.control.armed:
            self.status = 'Data timeout - disarmed'
            self.log.event('data_timeout')

        self.send(command)
        self.log.flush()

    def close(self):
        if self.closed: 
            return
        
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

    parser = argparse.ArgumentParser()

    parser.add_argument('--port', default=PORT)

    parser.add_argument(
        '--session',
        default='daily_recordings'
    )

    args = parser.parse_args()

    print(f"Connecting to {args.port}...")

    app = App(args.port, args.session)

    try:
        print("Opening visualisation...")
        app.ui.run()

    finally:
        app.close()


if __name__ == '__main__':
    main()