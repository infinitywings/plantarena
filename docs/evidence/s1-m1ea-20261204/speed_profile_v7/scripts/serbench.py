"""Read-only: re-serialise a window of stored witness records and time json.dumps + gzip, per simulated frame.
usage: serbench.py <attempt dir> <first frame> <frames>"""
import gzip,io,json,sys,time,os
root=sys.argv[1];F0=int(sys.argv[2]);N=int(sys.argv[3])
STREAMS=[('trace.jsonl.gz',9),('capper_physics_witnesses.jsonl.gz',9),('handling_physics_witnesses.jsonl.gz',9),
         ('q502_physics_witnesses.jsonl.gz',9),('outbound_physics_witnesses.jsonl.gz',1),('ros2_control_trace.jsonl.gz',1)]
def frame_of(d):
    for k in ('frame','tick'):
        if k in d:return d[k]
    return None
tot={'dumps':0.,'gz_as_run':0.,'gz1':0.,'bytes':0}
for name,level in STREAMS:
    p=os.path.join(root,name)
    if not os.path.exists(p):continue
    objs=[];first=None;last=None
    with gzip.open(p,'rt',encoding='utf-8') as f:
        import re
        rx=re.compile(r'"(frame|tick)": ?(\d+)')
        for line in f:
            m=rx.search(line,0,60)
            if m:
                q=int(m.group(2));q=q//5 if m.group(1)=='tick' else q
                if q<F0:continue
            d=json.loads(line);fr=frame_of(d)
            if fr is None:continue
            # trace.jsonl.gz keys by tick (600 Hz) in some drivers; normalise to frames when tick is used
            if 'frame' not in d and 'tick' in d:fr=fr//5
            if fr<F0:continue
            if fr>=F0+N:break
            objs.append(d);first=fr if first is None else first;last=fr
    if not objs:print(name,'no rows in window');continue
    nfr=(last-first+1)
    t=time.perf_counter();lines=[json.dumps(o,allow_nan=False)+'\n' for o in objs];td=time.perf_counter()-t
    size=sum(len(x) for x in lines)
    def gz(lv):
        buf=io.BytesIO();g=gzip.open(buf,'wt',encoding='utf-8',compresslevel=lv)
        t=time.perf_counter()
        for x in lines:g.write(x)
        g.close();return time.perf_counter()-t,len(buf.getvalue())
    ta,ca=gz(level);t1,c1=gz(1)
    print(f'{name:40s} rows/frame {len(objs)/nfr:5.2f} KB/frame {size/nfr/1024:7.1f} dumps {td/nfr*1e3:6.2f} ms/frame gzip(level {level}) {ta/nfr*1e3:6.2f} ms/frame '
          f'[{ca/nfr/1024:5.1f} KB] gzip(1) {t1/nfr*1e3:5.2f} ms/frame [{c1/nfr/1024:5.1f} KB]')
    tot['dumps']+=td/nfr;tot['gz_as_run']+=ta/nfr;tot['gz1']+=t1/nfr;tot['bytes']+=size/nfr
print({k:(round(v*1e3,2) if k!='bytes' else round(v/1024,1)) for k,v in tot.items()},'(ms/frame; bytes in KB/frame)')
