"""Analyse embedded recordings separately from Python-controller experiments."""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
D={'w':'forward','s':'backward','a':'left','d':'right','q':'forward left','e':'forward right','z':'backward left','c':'backward right','x':'stop'}

def read(p):
    try: return pd.read_csv(p)
    except (FileNotFoundError,pd.errors.EmptyDataError): return pd.DataFrame()

def save(fig,out,name):
    fig.tight_layout(); fig.savefig(out/(name+'.pdf')); fig.savefig(out/(name+'.png'),dpi=180); plt.close(fig)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',default='data/standalone'); p.add_argument('--out',default='figures/standalone'); a=p.parse_args(); out=Path(a.out); out.mkdir(parents=True,exist_ok=True)
    trials=[]; efficiency=[]; daily=[]; traj=[]; fails=[]; notes=[]
    for f in sorted(Path(a.root).rglob('processed_data.csv')):
        s=f.parent; kind=s.parent.name; df=read(f); steps=read(s/'test_steps.csv'); session=str(s.relative_to(a.root))
        if df.empty: notes.append(session+': no ready telemetry'); continue
        for i,g in steps.groupby('step') if not steps.empty else []:
            start=g[g.event=='start']; end=g[g.event=='end']
            if start.empty or end.empty: continue
            st=start.iloc[0]; en=end.iloc[-1]; q=df[(df.elapsed_s>=st.elapsed_s)&(df.elapsed_s<en.elapsed_s)]; ref=str(st.reference)
            if (kind == 'control_accuracy' or kind.startswith('07')) and ref in D:
                # No exclusion of disarmed samples: inhibition is itself an outcome.
                r=q[q.armed==1]; mode=r.command.mode(); pred=mode.iloc[0] if len(mode)==1 else 'ambiguous' if len(mode)>1 else 'missing/unarmed'
                trials.append(dict(session=session,step=i,expected=ref,predicted=pred,correct=int(pred==ref),samples=len(q),armed_samples=len(r),armed_sample_agreement=(r.command==ref).mean() if len(r) else np.nan,all_sample_agreement=(q.command==ref).mean() if len(q) else np.nan))
            if (kind == 'efficiency' or kind.startswith('12')) and len(q):
                v=q.processing_ms; seq=q.sample_id.to_numpy(dtype=np.int64); us=q.device_us.to_numpy(dtype=np.int64); ds=np.diff(seq); du=np.diff(us)%2**32; good=(ds==1)&(du>0)&(du<1000000); gaps=ds[ds>1]-1
                efficiency.append(dict(session=session,condition=ref,samples=len(q),mean_ms=v.mean(),p95_ms=v.quantile(.95),max_ms=v.max(),mean_budget_pct=v.mean()/20*100,processing_over_20ms=int((v>20).sum()),adjacent_device_rate_hz=1e6/du[good].mean() if good.any() else np.nan,adjacent_intervals=int(good.sum()),missing_sequence_records=int(gaps.sum()),sequence_discontinuities=int((ds<=0).sum())))
        if (kind == 'daily_recordings' or kind.startswith('11')):
            for l in read(s/'action_labels.csv').to_dict('records'):
                q=df[(df.elapsed_s>=l['start_s'])&(df.elapsed_s<l['end_s'])]; h=l['expected_hand']
                if len(q): daily.append(dict(session=session,action=l['action'],expected_hand=h,samples=len(q),candidate_agreement=(q.candidate_derived==h).mean(),false_closed_samples=int(((q.candidate_derived=='HAND_CLOSED')&(h!='HAND_CLOSED')).sum())))
        for r in read(s/'trajectory_measurements.csv').to_dict('records'):
            angle={'right':0,'forward right':45,'forward':90,'forward left':135,'left':180,'backward left':225,'backward':270,'backward right':315}[r['direction']]; x,y=r['dx_m'],r['dy_m']; dist=np.hypot(x,y); traj.append(dict(session=session,**r,distance_m=dist,direction_error_deg=(np.degrees(np.arctan2(y,x))-angle+180)%360-180 if dist else np.nan,speed_m_s=dist/r['duration_s'] if r['duration_s']>0 else np.nan))
        for r in read(s/'failsafe_measurements.csv').to_dict('records'): fails.append(dict(session=session,**r))
    for name,rows in [('command_accuracy',trials),('embedded_efficiency',efficiency),('daily_candidate_accuracy',daily),('trajectory_metrics',traj),('failsafe_metrics',fails)]: pd.DataFrame(rows).to_csv(out/(name+'.csv'),index=False)
    if trials:
        d=pd.DataFrame(trials); keys=list(D); cols=keys+['ambiguous','missing/unarmed']; m=pd.crosstab(d.expected,d.predicted).reindex(index=keys,columns=cols,fill_value=0); m.to_csv(out/'command_confusion_counts.csv'); fig,ax=plt.subplots(figsize=(8,5)); im=ax.imshow(m,cmap='Blues'); ax.set_xticks(range(len(cols)),cols,rotation=45,ha='right'); ax.set_yticks(range(len(keys)),keys); ax.set(xlabel='Generated command (trial majority)',ylabel='Intended command');
        for i in range(len(keys)):
            for j in range(len(cols)): ax.text(j,i,str(m.iloc[i,j]),ha='center',va='center',color='white' if m.iloc[i,j]>m.to_numpy().max()/2 else 'black',fontsize=8)
        save(fig,out,'command_confusion_matrix'); print('Trial agreement:',d.correct.mean(),'N:',len(d))
    if efficiency:
        d=pd.DataFrame(efficiency); fig,ax=plt.subplots(figsize=(6,3)); d.groupby('condition')[['mean_ms','p95_ms','max_ms']].mean().plot.bar(ax=ax); ax.set_ylabel('Embedded processing (ms)'); save(fig,out,'embedded_processing_time')
    if traj:
        d=pd.DataFrame(traj); fig,ax=plt.subplots(figsize=(5,5)); ax.quiver(np.zeros(len(d)),np.zeros(len(d)),d.dx_m,d.dy_m,angles='xy',scale_units='xy',scale=1); ax.update_datalim(np.c_[d.dx_m,d.dy_m]); ax.autoscale(); ax.set_aspect('equal'); ax.set(xlabel='Right displacement (m)',ylabel='Forward displacement (m)'); save(fig,out,'robot_displacement')
    radio=[]
    for f in sorted(set(Path(a.root).glob('08_radio_probe/*/communication_measurements.csv')) | set(Path(a.root).glob('radio_probe/*/communication_measurements.csv'))):
        for r in read(f).to_dict('records'):
            r['session']=str(f.parent.relative_to(a.root)); r['pdr_pct']=100*r['received_packets']/r['sent_packets'] if str(r['valid']).lower()=='true' and r['sent_packets']>0 else np.nan; radio.append(r)
    if radio:
        d=pd.DataFrame(radio); d.to_csv(out/'communication_metrics.csv',index=False); v=d.dropna(subset=['pdr_pct'])
        if len(v):
            fig,ax=plt.subplots(figsize=(6,3)); v.groupby('condition').pdr_pct.mean().plot.bar(ax=ax); ax.set(ylabel='Diagnostic delivery (%)',ylim=(0,105)); save(fig,out,'communication_reliability')
    notes+=['Commands are sampled embedded outputs, not transmitted or received packet counts. Ties/unarmed-only trials are not correct.','Candidate hand state derived from rounded angles; firmware confirmed state is not in the telemetry.','Device timestamps mark completed acquisition; adjacent sequence timing excludes dropped telemetry. Processing time excludes IMU acquisition and serial output. Missing sequences may be telemetry loss, not missed acquisition.','Host timestamps used to label trials; serial buffering limits transition-latency measurement.','Physical stop times and trajectories require independent measurements. No PDR from ordinary serial logs.']
    (out/'notes.txt').write_text('\n'.join(notes)); print('Saved',out)
if __name__=='__main__': main()
