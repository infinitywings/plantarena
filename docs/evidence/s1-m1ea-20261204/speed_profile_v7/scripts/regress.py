"""Read-only attribution of smoke_v7 wall time per 6-frame PLC scan interval."""
import json,gzip,sys,bisect,os
import numpy as np
A=sys.argv[1];S=os.path.dirname(A);att=os.path.basename(A)
rows=[]
for line in open(os.path.join(S,att+'_motion_client_trace.jsonl')):
    d=json.loads(line)
    if d['event']=='plc_command':rows.append((d['frame'],d['wall_s']))
rows.sort()
F=np.array([r[0] for r in rows]);W=np.array([r[1] for r in rows])
ok=np.diff(F)==6
lo=F[:-1];hi=F[1:];wall=np.diff(W)*1e3
n=len(lo)
def idx_of(frame):  # interval i with lo[i] < frame <= hi[i]
    i=bisect.bisect_left(hi,frame)
    return i if i<n and lo[i]<frame<=hi[i] else None
# dry exchanges (happen before the job scan of the same frame)
dry=np.zeros(n);dryc=np.zeros(n)
with gzip.open(os.path.join(A,'dry_plc_trace.jsonl.gz'),'rt') as f:
    for line in f:
        d=json.loads(line);i=idx_of(d['frame'])
        if i is not None:dry[i]+=d['exchange_ms'];dryc[i]+=1
# wet steps (after the job scan in the frame): frame 12k belongs to the interval starting at it
wet=np.zeros(n)
for k in range(1,int(F[-1]//12)+1):
    i=idx_of(12*k+1)
    if i is not None:wet[i]+=1
# recorder captures
rec=np.zeros(n)
for fr in json.load(open(os.path.join(A,'native_recording.json')))['frames']:
    i=idx_of(round(fr['tick']/5)+1)
    if i is not None:rec[i]+=1
# ROS 2 job acks (blocking, in the job scan of decided_frame)
ack=np.zeros(n);moving=np.zeros(n)
for e in json.load(open(os.path.join(A,'robot_motion_events.json'))):
    i=idx_of(e['decided_frame'])
    if i is not None and e.get('ros2_ack_wall_ms'):ack[i]+=e['ros2_ack_wall_ms']
    a=e['frame'];b=a+round(e.get('duration_s',0)*120)
    ia=bisect.bisect_left(hi,a);ib=bisect.bisect_left(hi,b)
    moving[ia:ib+1]=1
# enabled bodies on the deck
ch=[(0,18)]
for e in json.load(open(os.path.join(A,'boundary_supply_events.json'))):
    if e['event']=='body_supplied':ch.append((e['tick']/5,1))
for uid,r in json.load(open(os.path.join(A,'boundary_removals.json'))).items():ch.append((r['tick']/5,-1))
ch.sort();tf=[c[0] for c in ch];cum=np.cumsum([c[1] for c in ch])
bodies=np.array([cum[bisect.bisect_right(tf,x)-1] for x in lo])
sim_s=lo/120.
m=ok&(wall<2000)
X=np.column_stack([np.ones(m.sum()),dry[m],wet[m],rec[m],ack[m],moving[m],bodies[m],sim_s[m]/1000])
names=['const','dry_exchange_ms','wet_step','capture','ros2_ack_ms','robot_moving','enabled_bodies','sim_ks']
coef,res,rk,sv=np.linalg.lstsq(X,wall[m],rcond=None)
pred=X@coef;r2=1-((wall[m]-pred)**2).sum()/((wall[m]-wall[m].mean())**2).sum()
print('intervals',m.sum(),'mean wall ms/interval',wall[m].mean(),'R2',round(r2,3))
for nme,c in zip(names,coef):print(f'  {nme:16s} {c:9.3f}')
print('totals over the run (s): dry exchange',dry.sum()/1e3,' wet steps',wet.sum(),' captures',rec.sum(),' ack',ack.sum()/1e3,' wall',wall.sum()/1e3)
print('mean wall ms/frame robot moving vs idle',wall[m&(moving==1)].mean()/6,wall[m&(moving==0)].mean()/6)
for b in sorted(set(bodies.tolist())):
    s=m&(bodies==b)
    if s.sum()>200:print(f'  bodies {b:3.0f}: intervals {s.sum():6d} ms/frame {wall[s].mean()/6:6.1f} (minus dry {(wall[s]-dry[s]).mean()/6:6.1f})')
# big outliers
o=np.argsort(wall)[-8:]
for i in o:print('  outlier frame',lo[i],'ms',round(wall[i]),'dry',round(dry[i]),'wet',wet[i],'rec',rec[i],'ack',round(ack[i]))
