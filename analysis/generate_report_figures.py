"""Publication plots for TheForce. Run: python -m analysis.generate_report_figures
Uses existing analysis.core and never modifies raw recordings.
"""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from . import core

BLUE, ORANGE = '#23649a', '#c56b24'
plt.rcParams.update({'font.size': 10, 'axes.labelsize': 10, 'legend.fontsize': 9,
                     'pdf.fonttype': 42, 'axes.spines.top': False,
                     'axes.spines.right': False, 'figure.dpi': 150})


def save(fig, out, name):
    fig.tight_layout()
    for ext in ('pdf', 'png'):
        fig.savefig(out / f'{name}.{ext}', dpi=300, bbox_inches='tight', pad_inches=.04)
    plt.close(fig)
    print('Saved', name)


def labelled(ss):
    blocks = []
    for s in ss:
        for l in s.labels:
            if l['hand'] not in core.STATES or s.proc.empty:
                continue
            r = core.cut(s.proc, l).copy()
            if r.empty:
                continue
            r['expected'] = l['hand']
            r['session'] = s.id
            blocks.append(r)
    return pd.concat(blocks, ignore_index=True) if blocks else pd.DataFrame()


def confusion(d, out):
    if d.empty: return
    pred = d.confirmed.fillna('UNCONFIRMED')
    m = pd.crosstab(d.expected, pred).reindex(index=core.STATES, columns=core.STATES+['UNCONFIRMED'], fill_value=0)
    m = m.loc[m.sum(axis=1)>0]
    m = m.loc[:, (m.sum(axis=0)>0) | m.columns.isin(core.STATES)]
    pct = m.div(m.sum(axis=1), axis=0)*100
    short = lambda x: x.replace('HAND_', '').title()
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    im = ax.imshow(pct, cmap='Blues', vmin=0, vmax=100, aspect='auto')
    ax.set_xticks(range(len(m.columns)), [short(x) for x in m.columns], rotation=15 if len(m.columns)>3 else 0)
    ax.set_yticks(range(len(m)), [short(x) for x in m.index])
    ax.set(xlabel='Predicted state', ylabel='Expected state')
    for i in range(len(m)):
        for j in range(len(m.columns)):
            v=pct.iloc[i,j]
            ax.text(j,i,f'{v:.1f}%\n({m.iloc[i,j]:,})',ha='center',va='center',fontsize=9,color='white' if v>55 else 'black')
    agreement=(pred==d.expected).mean()*100
    ax.set_title(f'Sample agreement: {agreement:.1f}% (n={len(d):,})',fontsize=10)
    m.to_csv(out/'configuration_counts.csv')
    save(fig,out,'configuration_accuracy')
    # Per-session agreement preserves differences between runs.
    a=d.assign(correct=pred==d.expected).groupby('session',sort=False).correct.agg(['mean','size'])
    fig,ax=plt.subplots(figsize=(3.5,2.4)); x=np.arange(len(a)); ax.bar(x,a['mean']*100,color=BLUE)
    ax.set(ylim=(0,110),ylabel='Sample agreement (%)'); ax.set_xticks(x,[f'S{i+1}' for i in x]); ax.set_xlabel('Recording session')
    for i,v in enumerate(a['mean']*100): ax.text(i,v+2,f'{v:.1f}%',ha='center',fontsize=9)
    a.to_csv(out/'agreement_by_session.csv'); save(fig,out,'agreement_by_session')


def thresholds(ss,d,out):
    if d.empty: return
    configs={(s.cfg.get('OPEN_THRESHOLD',35),s.cfg.get('CLOSED_THRESHOLD',75)) for s in ss if s.id in set(d.session)}
    if len(configs)!=1:
        print('Skipping threshold plot: mixed controller thresholds; select one version.'); return
    op,cl=next(iter(configs)); fig,axs=plt.subplots(2,1,figsize=(3.5,3.8),sharex=True)
    cols=['index_relative_deg','middle_relative_deg']
    for ax,how,thr,title in zip(axs,['max','min'],[op,cl],['(a) Open-state criterion','(b) Closed-state criterion']):
        for state,color in [('HAND_OPEN',ORANGE),('HAND_CLOSED',BLUE)]:
            q=d[d.expected==state][cols]; v=getattr(q,how)(axis=1).dropna()
            if len(v): ax.hist(v,bins=np.arange(0,185,5),density=True,alpha=.5,color=color,label=state.replace('HAND_','').title())
        ax.axvline(thr,color='black',ls='--',lw=1,label=f'{thr:g}° threshold'); ax.set(ylabel='Density (1/°)',title=title); ax.legend(loc='upper center',fontsize=8)
    axs[0].set_xlabel(''); axs[1].set_xlabel('Relative finger angle (°)'); axs[1].set_xlim(0,180)
    axs[0].text(.98,.75,'Maximum',transform=axs[0].transAxes,ha='right',fontsize=9)
    axs[1].text(.02,.75,'Minimum',transform=axs[1].transAxes,ha='left',fontsize=9)
    save(fig,out,'threshold_validation')


def alignment(ss,out):
    rows=[]
    for s in ss:
        for c in s.cals:
            for i,a in enumerate(c.get('attempts',[])):
                if a.get('stage')=='dynamic' and a.get('accepted') and len(a.get('errors',[]))==3:
                    rows.append(a['errors'])
    if not rows: return
    a=np.asarray(rows); fig,ax=plt.subplots(figsize=(3.5,2.6)); x=np.arange(3)
    if len(a)<=6:
        w=.8/len(a)
        for j,v in enumerate(a): ax.bar(x+(j-(len(a)-1)/2)*w,v,w,label=f'Fit {j+1}')
        ax.legend(ncol=min(3,len(a)),loc='upper center',bbox_to_anchor=(.5,1.19))
    else:
        ax.boxplot(a,positions=x,widths=.5); ax.scatter(np.tile(x,len(a)),a.ravel(),s=8,alpha=.5)
    ax.hlines(.30,.6,2.4,color='black',linestyles='--',lw=1); ax.text(2.4,.31,'Acceptance',ha='right',fontsize=8)
    ax.set_xticks(x,['Thumb','Index','Middle']); ax.set(ylabel='Calibration fit NRMSE',ylim=(0,max(.38,a.max()*1.15)))
    save(fig,out,'mounting_alignment')


def orientation(s,out,start,end,name):
    p=s.proc; p=p[(p.elapsed_s>=start)&(p.elapsed_s<=end)]
    if p.empty: return
    fig,axs=plt.subplots(2,1,figsize=(7.1,3.7),sharex=True)
    for ax,cols,names in [(axs[0],['index_relative_deg','middle_relative_deg'],['Index','Middle']),(axs[1],['roll_deg','pitch_deg'],['Roll','Pitch'])]:
        for col,n,c in zip(cols,names,[BLUE,ORANGE]): ax.plot(p.elapsed_s-start,p[col],label=n,color=c,lw=.9)
        ax.legend(loc='upper right',ncol=2); ax.grid(axis='y',alpha=.15)
        for i,l in enumerate(s.labels):
            a=max(start,l['start']); b=min(end,l['end'])
            if b<=a: continue
            ax.axvspan(a-start,b-start,color=BLUE,alpha=.06 if i%2==0 else .12)
            if ax==axs[0]: ax.text((a+b)/2-start,1.025,l['label'],ha='center',va='bottom',fontsize=8,transform=ax.get_xaxis_transform(),rotation=25 if b-a<8 else 0)
    for k,ls in [('OPEN_THRESHOLD','--'),('CLOSED_THRESHOLD',':')]:
        v=s.cfg.get(k,35 if k.startswith('OPEN') else 75); axs[0].axhline(v,color='grey',ls=ls,lw=.8); axs[0].text(.01,v,f'{v:g}°',transform=axs[0].get_yaxis_transform(),va='bottom',fontsize=8)
    axs[0].set(ylabel='Relative angle (°)',ylim=(0,180)); axs[1].set(ylabel='Hand angle (°)',xlabel='Host elapsed time within excerpt (s)',xlim=(0,end-start)); save(fig,out,name)


def excerpts(ss,out,args):
    # Explicit selection is preferred; otherwise first open-tilt interval is used.
    if args.session is not None:
        if not 1<=args.session<=len(ss): raise ValueError('--session must be a listed session number')
        s=ss[args.session-1]
        if s.proc.empty: return
        start=args.start if args.start is not None else float(s.proc.elapsed_s.min()); end=args.end if args.end is not None else start+60
        if end<=start: raise ValueError('--end must exceed --start')
        orientation(s,out,start,end,'relative_orientation'); return
    for s in ss:
        if s.proc.empty: continue
        for l in s.labels:
            if 'open' in l['label'].lower() and 'tilt' in l['label'].lower():
                start=max(float(s.proc.elapsed_s.min()),l['start']-10); end=min(float(s.proc.elapsed_s.max()),l['end']+10)
                orientation(s,out,start,end,'relative_orientation'); print('Excerpt:',s.id,start,end); return


def drift(ss,out):
    # Open-labelled holds only; interval medians, not continuous drift estimates.
    fig,ax=plt.subplots(figsize=(3.5,2.7)); plotted=False
    for i,s in enumerate(ss):
        points=[]
        for l in s.labels:
            if l['hand']!='HAND_OPEN': continue
            r=core.cut(s.proc,l)
            if len(r): points.append(((l['start']+l['end'])/2,r[['index_relative_deg','middle_relative_deg']].max(axis=1).median()))
        if points:
            a=np.array(points); ax.plot(a[:,0],a[:,1],'.-',lw=.8,label=f'S{i+1}'); plotted=True
    if plotted:
        ts={s.cfg.get('OPEN_THRESHOLD',35) for s in ss}
        if len(ts)==1: ax.axhline(next(iter(ts)),color='black',ls='--',lw=.8,label='Open threshold')
        ax.set(xlabel='Host elapsed time (s)',ylabel='Median maximum angle (°)'); ax.legend(fontsize=8); save(fig,out,'open_hand_residuals')
    else: plt.close(fig)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--data',type=Path,default=core.ROOT/'data/raw'); p.add_argument('--out',type=Path,default=core.ROOT/'figures/report'); p.add_argument('--session',type=int); p.add_argument('--start',type=float); p.add_argument('--end',type=float); args=p.parse_args()
    paths=core.sessions(args.data); ss=[core.Session(x,args.data) for x in paths]
    if not ss: p.error('No recordings found')
    args.out.mkdir(parents=True,exist_ok=True)
    for i,s in enumerate(ss,1): print(f'S{i}: {s.id}')
    d=labelled(ss); confusion(d,args.out); thresholds(ss,d,args.out); alignment(ss,args.out); excerpts(ss,args.out,args); drift(ss,args.out)
    # Existing validated analysis routines supply additional plots when evidence exists.
    o=core.Output(args.out/'metrics',args.out/'supporting')
    for fn in [core.dataset_summary,core.sensor_noise,core.calibration_analysis,core.alignment_analysis,core.fusion_comparison,core.command_accuracy,core.efficiency_analysis,core.communication_analysis,core.failsafe_analysis,core.trajectory_analysis]: fn(ss,o)
    (args.out/'report_notes.txt').write_text('Sample-level agreement; not independent trials. Host timestamps are not device acquisition times. Calibration fit is not independent validation.\n'+'\n'.join(o.notes),encoding='utf-8')

if __name__=='__main__': main()
