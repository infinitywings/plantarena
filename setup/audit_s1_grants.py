"""Independent diagnostic for a blocked S1 dose. Never overrides D3 or Gate C.

Pair dry request, wet PLC grant and metered outlet on their actual clocks. A
deferred request must have an observed cause in every blocked scan, open as
soon as eligible, and produce a measured physical response within 0.3 s.
"""
import argparse
import csv
import gzip
import json
import math
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sim.materialflow.dry_io import OUT


def require(ok,msg):
    if not ok:raise ValueError(msg)


def read(p):
    return json.loads(p.read_bytes())


def requests(path):
    # Commands for frame 12*j are held until wet tick jt+j.
    yield 0,[False,False]
    with gzip.open(path/'dry_plc_trace.jsonl.gz','rt') as stream:
        for line in stream:
            r=json.loads(line)
            if r['block']!='S':continue
            k=OUT['FCmd'][2]
            yield r['frame']//12,[bool(v & 16) for v in r['qw'][k:k+2]]


class Lane:
    def __init__(self,lane,i):
        self.lane=lane
        self.i=i
        self.prefix=f'line[{i}].'
        self.hose=self.prefix+'fill'+lane+'.'
        self.current=None
        self.completed=[]
        self.wait=[]
        self.pending=None
        self.opened=False
        self.last_flow=0.
        self.transitions=[]

    def scan(self,tick,request,words,r,next_r):
        i=self.i
        base=48+24*(i-1)
        phase,released,discharge=words[base],words[base+2],words[base+5]
        command=words[25 if i==1 else 42]
        state=words[66 if i==1 else 91]
        mass=float(r[self.prefix+'measuredReceiverMass'])
        flow=float(next_r[self.hose+'massFlow'])
        delta=float(next_r[self.hose+'transferredMass'])-float(r[self.hose+'transferredMass'])
        require(math.isfinite(flow) and math.isfinite(mass) and math.isfinite(delta),'Nonfinite sensor')
        require(command in (0,1000) and (command==1000)==(state==2),'Head output differs from granted state')
        granted=command==1000
        require(not granted or request,'Unrequested grant')
        if request and self.current is None:
            self.current={'request':tick,'grant':None,'causes':Counter(),'start_stock_kg':mass}
        if request and not granted:
            require(self.current['grant'] is None and state==3,'Unexpected request interruption')
            cause=[]
            if not released:cause.append('no_batch')
            if phase==8:cause.append('release')
            if discharge:cause.append('discharging')
            if mass<1.99775:cause.append('low_inventory')
            require(bool(cause),f'Unexplained waiting tick {tick}')
            require(abs(flow)<1e-6 and abs(delta)<1e-6,'Flow during deferred request')
            self.current['causes']['+'.join(cause)]+=1
        if granted and not self.opened:
            require(self.current['grant'] is None and released and phase!=8 and not discharge and mass>=1.99775,'Grant outside envelope')
            self.current['grant']=tick
            self.current['wait_s']=(tick-self.current['request'])/10
            self.current['batch']=released
            self.current['at_grant_kg']=mass
        if not request and self.current is not None:
            require(self.current['grant'] is not None,'Unresolved request dropped')
            self.current['closed']=tick
            self.completed.append(self.current)
            if self.current['wait_s']>0:self.wait.append(self.current)
            self.current=None
        if granted!=self.opened:
            require(self.pending is None,'Overlapping transitions')
            self.pending=(tick,granted,self.last_flow)
        if self.pending:
            t,on,prior=self.pending
            if (on and flow>1e-6 and delta>0) or (not on and flow<.99*prior):
                self.transitions.append((tick-t)/10)
                self.pending=None
            require(tick-t<=3 and not (self.pending and tick-t==3),'No measured response within 0.3 s')
        self.opened=granted
        self.last_flow=flow


def audit(folder):
    p=folder/'native_line'
    join=read(p/'join.json')['join_tick']
    last=read(p/'result.json')['last_tick']
    plan=read(folder/'manifest.json')['plan']
    require(plan['native_line']['lane_heads']=={'A':[1,'A'],'B':[2,'B']},'Not the S1 head map')
    source=requests(folder)
    lanes=[Lane('A',1),Lane('B',2)]
    with (p/'line_res.csv').open(newline='') as f,(p/'wet_plc_trace.jsonl').open() as w:
        raw=csv.DictReader(f)
        next(raw)
        current=next(raw)
        for step,line in enumerate(w,1):
            event=json.loads(line)
            require(step==event['tick'] and event['seq']==(step-1)%65535+1 and event['qw'][0]==event['seq'],'PLC clock')
            following=next(raw)
            require(abs(float(current['time'])-step/10)<1e-6 and abs(float(following['time'])-(step+1)/10)<1e-6,'Native clock')
            if step>=join:
                index,requested=next(source)
                require(step-join==index and requested==list(map(bool,event['req'])),'Dry station and wet requests differ')
            else:
                requested=[False,False]
                require(not any(event['req']),'Request before join')
            for i,lane in enumerate(lanes):
                lane.scan(step,requested[i],event['qw'],current,following)
            current=following
        require(step==last-1 and next(raw,None) is None,'Incomplete transaction or trailing samples')
    require(next(source)[0]==last-join and next(source,None) is None,'Wrong dry tail')
    report={}
    for lane in lanes:
        require(lane.pending is None and not lane.current,'Incomplete dose at cutoff')
        require(len(lane.transitions)==2*len(lane.completed),'Transition count')
        report[lane.lane]={'completed':len(lane.completed),'deferred':lane.wait,
            'response_s_max':max(lane.transitions),'responses':len(lane.transitions),
            'wait_samples':sum(sum(v['causes'].values()) for v in lane.wait)}
    return dict(passed=True,whole_testbed_qualified=False,diagnostic_only=True,lines=report,
                immediate_request_rule=all(not lane.wait for lane in lanes))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    try:data=audit(args.folder)
    except Exception as e:
        with args.output.open('x') as f:json.dump(dict(passed=False,diagnostic_only=True,error=repr(e)),f)
        raise
    with args.output.open('x') as f:json.dump(data,f,indent=2)
    print(json.dumps(data,indent=2))
