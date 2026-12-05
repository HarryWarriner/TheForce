import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from . import config

SENSORS = ['thumb','index','middle','hand']
RAW = [f'{s}_{a}' for s in SENSORS for a in ('ax_g','ay_g','az_g','gx_dps','gy_dps','gz_dps')]
CORRECTED = [f'{s}_corrected_{a}_dps' for s in SENSORS for a in ('gx','gy','gz')]
ANGLES = ['thumb_relative_deg','index_relative_deg','middle_relative_deg','roll_deg','pitch_deg','yaw_deg']

class DataLogger:
    def __init__(self, session_type='11_daily_recording', port=config.PORT):
        if Path(session_type).name != session_type or session_type in ('','.','..'):
            raise ValueError('Use a simple session folder name')
        self.start = time.monotonic_ns()
        self.directory = config.DATA_ROOT / session_type / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
        self.directory.mkdir(parents=True, exist_ok=False)
        self.files = []
        self.imu = self.writer('imu_data.csv', ['sample_id','host_parse_ns','elapsed_s','phase']+RAW)
        self.processed = self.writer('processed_data.csv', ['sample_id','elapsed_s']+CORRECTED+ANGLES+['candidate','confirmed','armed','processing_ms'])
        self.commands = self.writer('commands.csv',['elapsed_s','command','event'])
        self.events = self.writer('events.csv',['elapsed_s','event','detail'])
        self.count = 0
        self.last_flush = time.monotonic()
        self.metadata = dict(start_utc=datetime.now(timezone.utc).isoformat(), port=port, timestamp_source='host monotonic clock at packet parsing; not sensor acquisition', config={k:v for k,v in vars(config).items() if k.isupper() and isinstance(v,(int,float,str,list))})
        self.save_json('metadata.json',self.metadata)

    def writer(self, name, columns):
        f = (self.directory/name).open('w', newline='', encoding='utf-8')
        self.files.append(f)
        w = csv.writer(f)
        w.writerow(columns)
        return w

    def elapsed(self, ns=None):
        return ((time.monotonic_ns() if ns is None else ns)-self.start)/1e9

    def raw(self, ns, phase, v):
        self.count += 1
        self.imu.writerow([self.count,ns,self.elapsed(ns),phase,*v.flatten()])
        return self.count

    def result(self, sample_id, ns, corrected, angles, tilt, control, processing_ms):
        self.processed.writerow([sample_id,self.elapsed(ns),*corrected.flatten(),*angles,*tilt,control.candidate,control.confirmed,int(control.armed),processing_ms])

    def command(self, command, ns, event='serial_write'):
        self.commands.writerow([self.elapsed(ns),command,event])

    def event(self, event, detail=''):
        self.events.writerow([self.elapsed(),event,detail])

    def save_json(self,name,obj):
        path = self.directory/name
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(obj,indent=2),encoding='utf-8')
        tmp.replace(path)

    def flush(self, force=False):
        if force or time.monotonic()-self.last_flush >= 1:
            for f in self.files: f.flush()
            self.last_flush = time.monotonic()

    def close(self, invalid=0):
        self.metadata.update(end_utc=datetime.now(timezone.utc).isoformat(), duration_s=self.elapsed(), valid_packets=self.count, invalid_records=invalid)
        try:
            self.save_json('metadata.json',self.metadata)
        finally:
            for f in self.files: f.close()
