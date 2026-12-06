import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from . import config

SENSORS = ['thumb','index','middle','hand']

RAW = []

for sensor in SENSORS:
    for axis in ('ax_g','ay_g','az_g','gx_dps','gy_dps','gz_dps'):
        RAW.append(f'{sensor}_{axis}')

CORRECTED = []

for sensor in SENSORS:
    for axis in ('gx','gy','gz'):
        CORRECTED.append(f'{sensor}_corrected_{axis}_dps')

ANGLES = [
    'thumb_relative_deg',
    'index_relative_deg',
    'middle_relative_deg',
    'roll_deg',
    'pitch_deg',
    'yaw_deg'
]

class DataLogger:
    def __init__(self, session_type='daily_recordings', port=config.PORT):

        if Path(session_type).name != session_type:
            raise ValueError('Use a simple session folder name')

        if session_type in ('', '.', '..'):
            raise ValueError('Use a simple session folder name')

        self.start = time.monotonic_ns()

        current_time = datetime.now(timezone.utc)
        folder_name = current_time.strftime('%Y%m%dT%H%M%S_%fZ')

        self.directory = config.DATA_ROOT / session_type / folder_name
        self.directory.mkdir(parents=True, exist_ok=False)

        self.files = []

        imu_columns = [
            'sample_id',
            'host_parse_ns',
            'elapsed_s',
            'phase'
        ] + RAW
        processed_columns = [
            'sample_id',
            'elapsed_s'
        ] + CORRECTED + ANGLES + [
            'candidate',
            'confirmed',
            'armed',
            'processing_ms'
        ]

        command_columns = [
            'elapsed_s',
            'command',
            'event'
        ]

        event_columns = [
            'elapsed_s',
            'event',
            'detail'
        ]
        

        self.imu = self.writer('imu_data.csv', imu_columns)

        self.processed = self.writer(
            'processed_data.csv', processed_columns
        )
        self.commands = self.writer(
            'commands.csv', command_columns
        )
        self.events = self.writer(
            'events.csv', event_columns
        )

        self.count = 0
        self.last_flush = time.monotonic()

        config_values = {}

        for name, value in vars(config).items():
            if name.isupper():
                if isinstance(value, (int, float, str,list)):
                    config_values[name] = value

        self.metadata = {
            'start_utc': datetime.now(timezone.utc).isoformat(),
            'port': port,
            'timestamp_source': (
                'host monotonic clock at packet parsing; '
                'not sensor acquisition'
            ),
            'config': config_values
        }
        
        self.save_json('metadata.json',self.metadata)

    def writer(self, name, columns):
        path = self.directory / name

        file = path.open(
            'w', newline='', encoding='utf-8'
        )

        self.files.append(file)

        writer = csv.writer(file)
        writer.writerow(columns)
        
        return writer

    def elapsed(self, ns=None):
        if ns is None:
            ns = time.monotonic_ns()
        elapsed_ns = ns - self.start
        elapsed_seconds = elapsed_ns / 1e9

        return elapsed_seconds

    def raw(self, ns, phase, v):
        self.count += 1

        row = [
            self.count,
            ns,
            self.elapsed(ns),
            phase
        ]
        values = v.flatten()

        for value in values:
            row.append(value)

        self.imu.writerow(row)

        return self.count

    def result(
        self, sample_id, ns, corrected,
        angles, tilt, control, processing_ms
    ):
        row = [
            sample_id,
            self.elapsed(ns)
        ]

        for value in corrected.flatten():
            row.append(value)

        for angle in angles:
            row.append(angle)

        for angle in tilt:
            row.append(angle)

        row.append(control.candidate)
        row.append(control.confirmed)
        row.append(int(control.armed))
        row.append(processing_ms)

        self.processed.writerow(row)

    def command(self, command, ns, event='serial_write'):
        row = [
            self.elapsed(ns),
            command,
            event
        ]
        self.commands.writerow(row)

    def event(self, event, detail=''):
        row = [
            self.elapsed(),
            event,
            detail
        ]
        self.events.writerow(row)

    def save_json(self, name, obj):
        path = self.directory / name
        temporary_path = path.with_suffix('.tmp')

        json_data = json.dumps(obj, indent=2)

        temporary_path.write_text(
            json_data, encoding='utf-8'
        )

        temporary_path.replace(path)

    def flush(self, force=False):
        time_since_flush = time.monotonic() - self.last_flush

        if force or time_since_flush >= 1:
            for file in self.files:
                file.flush()

            self.last_flush = time.monotonic()

    def close(self, invalid=0):
        self.metadata['end_utc'] = datetime.now(timezone.utc).isoformat()
        self.metadata['duration_s'] = self.elapsed()
        self.metadata['valid_packets'] = self.count
        self.metadata['invalid_records'] = invalid

        try:
            self.save_json('metadata.json', self.metadata)

        finally:
            for file in self.files:
                file.close()
