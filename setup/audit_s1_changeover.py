"""Reconcile W3b surrogate demand receipts with the native dual-line totalizers."""
import argparse
import csv
import json
from pathlib import Path
from s1_stop_readback import read,check,digest,wet_balances


def audit(root):
    summary=read(root/'summary.json')
    native=root/'native_line'
    result=read(native/'result.json')
    check(result['native_process_exit_code']==0 and summary['stop']=='packages','Incomplete wet experiment')
    check(summary['python_grant'] and not summary['whole_testbed_qualified'],'Wrong scope')
    frames={round(p[k]*10) for p in summary['packages'] for k in ('request_s','done_s')}
    by_tick={}
    intervals={}
    report={}
    for line in [1,2]:
        events=[e for e in result['controller_log'] if e['line']==line]
        charges=[e for e in events if e.get('event')=='charge_plan']
        stops=[e for e in events if e.get('event')=='release_held']
        releases=[e for e in events if e.get('event')=='release_hold_released']
        rinses=[e for e in events if e.get('to')=='cip_fill']
        clean=[e for e in events if e.get('to')=='wait' and 'CIP complete' in e.get('why','')]
        check(len(charges)==2 and len(clean)==1 and len(rinses)==3 and len(stops)==len(releases)==1,'Batch pattern')
        check(charges[0]['time_s']<rinses[0]['time_s']<clean[0]['time_s']<charges[1]['time_s'],'Incorrect changeover order')
        check(charges[1]['downstream_heel_kg']==1.75 and charges[1]['heel_basis']=='planning','Unpinned blend plan')
        a,b=[round(e['time_s']*10) for e in [stops[0],releases[0]]]
        check(b>a,'Unobserved downstream wait')
        intervals[line]=(a,b)
        frames.update([a,b])
        report[line]=dict(cip_start_s=rinses[0]['time_s'],cip_end_s=clean[0]['time_s'],rinses=len(rinses),
            next_charge_s=charges[1]['time_s'],held_s=(b-a)/10,release_s=b/10)
    with (native/'line_res.csv').open(newline='') as stream:
        rows=csv.reader(stream)
        h=next(rows)
        index={v:i for i,v in enumerate(h)}
        for ix,row in enumerate(rows):
            if ix in frames:by_tick[ix]=row
            for n,(a,b) in intervals.items():
                if a<ix<=b:
                    check(abs(float(row[index[f'line[{n}].toBuffer.massFlow']]))<1e-7,'Product discharge during held phase')
    check(frames==set(by_tick),'Missing sample')
    at=lambda t,k:float(by_tick[t][index[k]])
    for i,head in [(1,'A'),(2,'B')]:
        start,release=intervals[i]
        pfx=f'line[{i}].'
        m=at(release,pfx+'measuredReceiverMass')
        check(m<1.99775,'Release before drain')
        pkgs=[v for v in summary['packages'] if v['line']==i]
        check(pkgs[0]['kind']=='purge' and all(v['kind']=='package' for v in pkgs[1:]),'Startup purge')
        errors=[[],[]]
        liquid=[]
        for k,p in enumerate(pkgs):
            t,u=round(p['request_s']*10),round(p['done_s']*10)
            diff=lambda field:at(u,pfx+'fill'+head+'.'+field)-at(t,pfx+'fill'+head+'.'+field)
            dm=diff('transferredMass')
            share=diff('transferredTracer')/(dm*2e-6)
            check(dm>0 and abs(dm-p['true_kg'])<1e-9 and abs(share-p['stock_share'])<1e-8,'Packet mismatch')
            if not k:continue
            generation=1 if u<=release else 2
            check(generation==p['released_at_grant'],'Crossed batch boundary')
            target=(.3,.6)[(i+generation)%2]
            errors[generation-1].append(abs(share-target))
            liquid.append(dm)
        check(len(errors[1])>=3 and errors[0] and max(errors[0]+errors[1])<=.03,'Wrong batch share or coverage')
        report[i].update(receiver_kg_at_release=m,counts=list(map(len,errors)),maximum_share_error=list(map(max,errors)),
                         dose_range_kg=[min(liquid),max(liquid)],metered_product_kg=sum(liquid))
    closure=wet_balances(native,[1e-6,1e-11,2,1e-5])
    return dict(passed=bool(summary['passed'] and closure['passed']),scope='Native wet process with virtual demand and Python grants',
                whole_testbed_qualified=False,lines=report,closure=closure,inputs={str(f.relative_to(root)):digest(f) for f in
                (native/'line_res.csv',native/'result.json',root/'summary.json',native/'join.json')})

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    a=parser.parse_args()
    try:r=audit(a.folder)
    except Exception as exc:
        with a.output.open('x') as f:json.dump({'passed':False,'error':repr(exc)},f,indent=2)
        raise
    with a.output.open('x') as f:json.dump(r,f,indent=2)
    print(json.dumps(r,indent=2))
    raise SystemExit(0 if r['passed'] else 1)
