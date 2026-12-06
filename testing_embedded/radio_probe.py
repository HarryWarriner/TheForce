"""Receiver-only Test 08. Denominator is 600 attempted packets, not API accepts."""
import argparse,csv,time
from pathlib import Path
from datetime import datetime
from collections import defaultdict

def main():
    import serial
    p=argparse.ArgumentParser();p.add_argument('--receiver-port',required=True);p.add_argument('--condition',required=True);p.add_argument('--root',default='data/standalone');p.add_argument('--repeats',type=int,default=3);p.add_argument('--window',type=int,default=65);a=p.parse_args()
    if a.window<35 or a.repeats<1:p.error('window >=35 and repeats >=1 required')
    if input('Diagnostic sketches uploaded and motors physically disconnected? Type YES: ')!='YES':return
    with serial.Serial(a.receiver_port,115200,timeout=.15) as s:
        time.sleep(2)
        for trial in range(1,a.repeats+1):
            input(f'{a.condition}, trial {trial}/{a.repeats}. Sender idle; press Enter to start capture, THEN walk to position and tap glove button: ')
            folder=Path(a.root)/'08_radio_probe'/datetime.now().strftime('%Y%m%d_%H%M%S_%f');folder.mkdir(parents=True)
            s.reset_input_buffer();runs=defaultdict(dict);drops=[];fault=False;start=time.monotonic();buf=bytearray()
            print(f'Capturing for {a.window}s. Tap once; do not start a second run.')
            with (folder/'probe_lines.csv').open('w', newline='', encoding='utf-8') as f:
                w=csv.writer(f);w.writerow(['host_elapsed_s','board','line'])
                while time.monotonic()-start<a.window:
                    buf.extend(s.read(s.in_waiting or 1))
                    while b'\n' in buf:
                        raw,_,rest=buf.partition(b'\n');buf=bytearray(rest);line=raw.decode('utf-8', errors='replace').strip();w.writerow([time.monotonic()-start,'receiver',line]);v=line.split(',')
                        try:
                            if v[0]=='READY':drops.append(int(v[1]))
                            elif v[0]=='INIT_FAILED':fault=True
                            elif v[0]=='RX' and len(v)==5:
                                run,seq,rssi=map(int,v[1:4]);key=(v[4],run)
                                if 0<=seq<600:runs[key][seq]=rssi
                        except (ValueError,IndexError):fault=True
                    f.flush()
            # Sender green confirms 600 attempts, all API calls accepted. Yellow means errors.
            confirmation=input('Did sender finish ONE run with solid GREEN before capture ended? Type YES, otherwise NO: ')
            valid=confirmation=='YES' and len(runs)<=1 and len(drops)>=2 and max(drops)==min(drops) and not fault
            n=len(next(iter(runs.values()))) if len(runs)==1 else 0
            note='12-byte broadcast diagnostic; denominator 600 attempted/API accepted (sender green manually confirmed); no latency; not deployed command PDR'
            if not valid:note+='; invalid trial, see raw log and confirmation'
            with (folder/'communication_measurements.csv').open('w', newline='', encoding='utf-8') as f:
                w=csv.writer(f);w.writerow(['condition','attempted_packets','sent_packets','received_packets','latency_ms','valid','note']);w.writerow([a.condition,600 if confirmation=='YES' else '',600 if confirmation=='YES' else 0,n,'',valid,note])
            print(f'Received {n}/600 unique packets; valid={valid}; delivery={100*n/600:.2f}%' if valid else 'Invalid trial: retain log and repeat.');print('Saved:',folder)
if __name__=='__main__':main()
