"""Terminal guided experiments; logger is independent of robot control."""
import argparse, random, time
from .telemetry_logger import Logger
D={'w':'forward','s':'backward','a':'left','d':'right','q':'forward left','e':'forward right','z':'backward left','c':'backward right','x':'stop'}

def number(prompt,optional=False):
    while True:
        v=input(prompt).strip()
        if optional and not v: return ''
        try: return float(v)
        except ValueError: print('Enter a number.')

def wait_ready(log):
    while True:
        input('Complete calibration using the physical button. Press Enter to check telemetry: ')
        if log.error: raise RuntimeError(log.error)
        if log.latest and log.ready and log.elapsed()-log.latest[0]<1: return
        print(f'No recent READY telemetry. Valid records: {log.valid}; invalid: {log.invalid}.',flush=True)
        if log.last_status: print('Last status:',log.last_status,flush=True)
        log.retry_telemetry()

def timed(log,w,i,label,ref,duration):
    input(f'\n{i}: {label}. Prepare, then Enter for countdown (stay stopped until GO). ')
    for k in (3,2,1): print(k,flush=True); time.sleep(1)
    print('GO',flush=True); start=log.elapsed(); log.write(w,[i,label,ref,'start',start,''])
    try:
        if duration:
            until=time.monotonic()+duration
            while time.monotonic()<until: time.sleep(min(.1,max(0,until-time.monotonic())))
        else: input('Perform action, then Enter when complete: ')
    except BaseException:
        log.write(w,[i,label,ref,'aborted',log.elapsed(),'interrupted']); raise
    end=log.elapsed(); log.write(w,[i,label,ref,'end',end,'']); print('END — manually stop/open hand or disarm now!',flush=True)
    return start,end

TESTS = {'control_accuracy': 7, 'communication': 8, 'failsafe': 9, 'trajectory': 10, 'daily_recordings': 11, 'efficiency': 12}

def main():
    p=argparse.ArgumentParser(description="Guided embedded test"); p.add_argument("--test", required=True, choices=TESTS); p.add_argument('--port',default='COM10'); p.add_argument('--receiver-port'); p.add_argument('--repeats',type=int); p.add_argument('--minutes',type=float,default=15); p.add_argument('--seed',type=int,default=42); p.add_argument('--root',default='data/standalone'); p.add_argument('--allow-motion',action='store_true'); a=p.parse_args()
    name = a.test
    n = TESTS[name]
    if a.repeats is not None and a.repeats<1 or a.minutes<=0: p.error('Positive repeats/minutes required')
    if n==10 and not a.allow_motion: p.error('Physical trajectory test requires --allow-motion and safe area')
    if n in (7,8,11,12) and a.allow_motion: p.error('Keep motors physically disconnected for this test')
    print('WARNING: logger cannot stop robot. Physical button/power cutoff required. '+('Use low speed and clear area.' if a.allow_motion else 'Physically disconnect motors before proceeding.'))
    if input('Confirm safe setup by typing YES: ').strip()!='YES': return
    log=Logger(a.port,name,a.root,a.receiver_port)
    try:
        w=log.writer('test_steps.csv',['step','label','reference','event','elapsed_s','note']); log.enable(); wait_ready(log)
        if n==7:
            seq=list(D)*(a.repeats or 10); random.Random(a.seed).shuffle(seq)
            print('Arm with open hand using physical button. Keep motors disconnected throughout.',flush=True)
            while True:
                input('Press Enter after arming: ')
                if log.latest and log.ready and log.latest[2]==1 and log.elapsed()-log.latest[0]<1: break
                print('Not armed or no fresh telemetry. Open hand, tap button, retry.',flush=True)
                if not log.ready: wait_ready(log)
            for i,c in enumerate(seq,1):
                while not (log.latest and log.ready and log.latest[2]==1 and log.elapsed()-log.latest[0]<1):
                    print('Glove not armed or telemetry stale. Recover/calibrate if needed, then arm with open hand.',flush=True)
                    wait_ready(log)
                    input('Arm with physical button, then Enter: ')
                timed(log,w,i,'Request '+D[c]+(' with open hand' if c=='x' else ' with closed hand'),c,4)
        elif n==8:
            print('This test records receiver serial evidence only. For quantitative PDR/RTT use the separate radio probe protocol.')
            for i,(d,e) in enumerate([(0.5,'LOS'),(1,'LOS'),(3,'LOS'),(5,'LOS'),(10,'LOS'),(5,'obstructed')]*(a.repeats or 3),1): timed(log,w,i,f'{d} m {e}; keep disarmed',f'{d} m {e}',30)
        elif n==9:
            m=log.writer('failsafe_measurements.csv',['action','manual_observation','stop_time_ms','measurement_method'])
            actions=['Open hand during command','Partially flex fingers during command','Exceed tilt limit','Press physical button to disarm','Hold button to recalibrate','Interrupt transmitter power safely','Attempt arming with closed hand']
            for i,s in enumerate(actions*(a.repeats or 5),1):
                timed(log,w,i,s,'STOP expected',0); obs=input('Observation (PASS/FAIL + details): '); ms=number('Measured stop time ms (blank if not measured): ',True); method=input('Measurement method (blank if none): '); log.write(m,[s,obs,ms,method]); log.write(w,[i,s,'STOP expected','observation',log.elapsed(),obs]); wait_ready(log)
        elif n==10:
            m=log.writer('trajectory_measurements.csv',['direction','dx_m','dy_m','duration_s','rotation_deg'])
            for i,c in enumerate([k for k in D if k!='x']*(a.repeats or 5),1):
                timed(log,w,i,'Film '+D[c]+' using floor reference; manually stop after 2 seconds',D[c],2)
                input('Disarm robot and confirm stopped, then Enter: ')
                dx=number('Measured right displacement m (signed): '); dy=number('Measured forward displacement m (signed): '); dur=number('Actual movement duration from video s: '); rot=number('Measured yaw change deg (signed, blank if unavailable): ',True); log.write(m,[D[c],dx,dy,dur,rot])
        elif n==11:
            labels=log.writer('action_labels.csv',['label_id','start_s','end_s','duration_s','action','expected_hand','intended_command','end_reason']); end=time.monotonic()+a.minutes*60; i=0
            print('Motors disconnected. Choose labels in short blocks; logging continues between blocks.')
            while time.monotonic()<end:
                c=input('Action: o=open, p=partial, k=closed neutral, w/s/a/d/q/e/z/c=closed tilt, x=open stop, u=unlabelled, quit=end: ').strip().lower()
                if c=='quit': break
                if c not in ('o','p','k','u',*D): continue
                sec=number('Seconds for action: ')
                if sec<=0: continue
                i+=1; label={'o':'open','p':'partial','k':'closed neutral','u':'unlabelled'}.get(c,D.get(c,'')); ref='HAND_OPEN' if c in ('o','x') else 'HAND_UNKNOWN' if c=='p' else '' if c=='u' else 'HAND_CLOSED'
                st,en=timed(log,w,i,label,ref,sec)
                if ref: log.write(labels,[i,st,en,en-st,label,ref,c if c in D else 'x' if c in ('o','p','k') else '', 'timer'])
        elif n==12:
            for i,s in enumerate(['stationary','dynamic']*(a.repeats or 3),1): timed(log,w,i,s+' processing; remain disarmed',s,30)
    except KeyboardInterrupt: print('\nInterrupted; manually disarm/stop.')
    finally: log.close()


if __name__ == '__main__':
    main()
