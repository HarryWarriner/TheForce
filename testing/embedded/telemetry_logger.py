"""Read embedded outputs. Never generate movement or arm commands."""
import csv, json, math, time, threading
from pathlib import Path
from datetime import datetime, timezone

SENSORS=('thumb','index','middle','hand')
RAW=[f'{s}_{a}_{u}' for s in SENSORS for a,u in [('ax','g'),('ay','g'),('az','g'),('gx','dps'),('gy','dps'),('gz','dps')]]
COMMANDS='xwsadqezc'

def parse(line):
    p=line.strip().split(',')
    if len(p)!=37 or p[0]!='T': raise ValueError('Not a 37-field telemetry record')
    seq,us,phase,armed=map(int,p[1:5]); cmd=p[5]
    angles=list(map(float,p[6:12])); processing=int(p[12]); raw=list(map(float,p[13:]))
    if not (0<=seq<2**32 and 0<=us<2**32 and phase in range(4) and armed in (0,1) and cmd in COMMANDS and processing>=0 and all(map(math.isfinite,angles+raw))): raise ValueError('Invalid telemetry values')
    return seq,us,phase,armed,cmd,angles,processing,raw

class Logger:
    def __init__(self, port, name, root='data/standalone', receiver_port=None):
        import serial
        self.start=time.monotonic(); self.utc=datetime.now(timezone.utc).isoformat(); self.path=Path(root)/name/datetime.now().strftime('%Y%m%d_%H%M%S_%f'); self.path.mkdir(parents=True)
        self.files=[]; self.lock=threading.Lock(); self.stop=threading.Event(); self.valid=0; self.invalid=0; self.ready=False; self.latest=None; self.error=None; self.receiver=None; self.threads=[]
        self.raw=self.writer('imu_data.csv',['sample_id','host_parse_ns','elapsed_s','phase']+RAW)
        self.proc=self.writer('processed_data.csv',['sample_id','elapsed_s','device_us','phase','armed','command','thumb_relative_deg','index_relative_deg','middle_relative_deg','roll_deg','pitch_deg','yaw_deg','processing_ms','candidate_derived'])
        self.status=self.writer('status.csv',['elapsed_s','message']); self.commands=self.writer('commands.csv',['elapsed_s','command','event'])
        self.rx=self.writer('receiver_lines.csv',['elapsed_s','line'])
        self.ser=serial.Serial(port,115200,timeout=.1,write_timeout=.5)
        try:
            if receiver_port: self.receiver=serial.Serial(receiver_port,115200,timeout=.1)
        except Exception:
            self.ser.close(); raise
        self.port=port; self.receiver_port=receiver_port
        self.last_status=None; self.last_status_time=0; self.last_status_key=None
        for source,is_rx in [(self.ser,False),(self.receiver,True)]:
            if source:
                th=threading.Thread(target=self.read_loop,args=(source,is_rx),daemon=True); th.start(); self.threads.append(th)
    def elapsed(self): return time.monotonic()-self.start
    def writer(self,name,header):
        f=(self.path/name).open('w',newline='',encoding='utf-8'); self.files.append(f); w=csv.writer(f); w.writerow(header); f.flush(); return w
    def write(self,w,row):
        with self.lock:
            w.writerow(row)
            for f in self.files: f.flush()
    def read_loop(self,source,is_rx):
        buf=bytearray()
        try:
            while not self.stop.is_set():
                b=source.read(source.in_waiting or 1)
                if not b: continue
                buf.extend(b)
                while b'\n' in buf:
                    line,_,rest=buf.partition(b'\n'); buf=bytearray(rest); self.accept(line.decode('utf-8','replace').strip(),is_rx)
                if len(buf)>8192: buf.clear(); self.invalid+=1
        except Exception as e:
            if not self.stop.is_set(): self.error=str(e); print('\nSerial reader error:',e)
    def accept(self,line,is_rx=False):
        t=self.elapsed()
        if is_rx: self.write(self.rx,[t,line]); return
        if not line.startswith('T,'):
            if line:
                self.write(self.status,[t,line])
                if line.startswith('# STATUS:'):
                    self.last_status=line; self.last_status_time=t
                    key=line.split('|')[0].strip()
                    if 'FAULT' in key: key += ' '+line.split('Fault:')[-1].strip()
                    if key!=self.last_status_key:
                        self.last_status_key=key
                        if not ('READY - DISARMED' in key or 'ARMED -' in key): print('\n'+line,flush=True)
                if 'SENSOR FAULT' in line or 'CALIBRATION' in line or 'WAITING FOR' in line: self.ready=False
            return
        try: seq,us,phase,armed,cmd,a,processing,raw=parse(line)
        except ValueError: self.invalid+=1; return
        self.valid+=1; self.ready=phase==3; self.latest=(t,phase,armed,cmd)
        candidate='HAND_OPEN' if max(a[1:3])<=35 else 'HAND_CLOSED' if min(a[1:3])>80 else 'HAND_UNKNOWN'
        self.write(self.raw,[seq,time.monotonic_ns(),t,'run' if phase==3 else 'calibration']+raw)
        if phase==3:
            self.write(self.proc,[seq,t,us,phase,armed,cmd,*a,processing/1000,candidate]); self.write(self.commands,[t,cmd,'embedded_sample_not_tx'])
    def enable(self):
        print('Waiting for glove telemetry...',flush=True)
        time.sleep(3)
        if not self.valid: self.ser.write(b'T')
        print('Telemetry requested. Calibrate with the physical button.',flush=True)
    def retry_telemetry(self):
        # Toggle only when recent periodic human-readable output suggests raw mode is off.
        if self.latest and self.elapsed()-self.latest[0]<2: return
        if self.last_status and self.elapsed()-self.last_status_time<2 and 'FAULT' not in self.last_status and 'Raw telemetry ON' not in self.last_status:
            self.ser.write(b'T')
            print('Requested telemetry again; wait two seconds.',flush=True)
            time.sleep(2)
    def close(self):
        self.stop.set()
        for th in self.threads: th.join(1)
        self.ser.close()
        if self.receiver: self.receiver.close()
        for f in self.files: f.close()
        (self.path/'metadata.json').write_text(json.dumps(dict(start_utc=self.utc,duration_s=self.elapsed(),valid_packets=self.valid,invalid_records=self.invalid,source='embedded telemetry',port=self.port,receiver_port=self.receiver_port,config={'DT':.02,'OPEN_THRESHOLD':35,'CLOSED_THRESHOLD':80,'gyro_range_dps':1000},reader_error=self.error),indent=2))
        print('Saved:',self.path)
