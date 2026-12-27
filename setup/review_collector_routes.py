"""Separate V2 collector and historical package readbacks, no synthetic splice."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.materialflow.collector_custody import ReceiptRouter, require
from sim.materialflow.quality_release import Segregation

QA=ROOT/'outputs/s1_release_20261221/trial01/short/run01/attempt_1'
POOL=ROOT/'outputs/plantarena_plc_20261221'
JOIN=29318
PINS={'liquid_transfer_events.json':'5f24ef06a8a68585cf355e7aa7604ffa6d29ba6d1a99e74a9d2b7f4b2763879d',
      'dry_plc_trace.jsonl.gz':'d0d55371e293669e1efa1d09992fcc8df89c2d749908a790b603780ff215bc18',
      'native_line/wet_plc_trace.jsonl':'3af046145967508566c66d8f2ea0a660b2804e4f0e9a89cca9ccb1f350391d43',
      'quality_events.jsonl':'4dca7a7605e1f03d0f102e4942ef9560d2b4ad530caea1d20dbd846df1da03d6'}
ARMS={'recovery':'3171ff6c039bb547027ed4722e7babd46b336aa3274d7283837d43b94a1a365b',
      'matched':'5b84c0873545800d342f64e9fbdd1039b68c7b01f9b95dc78995f040447bc8c5'}


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def series(p):
    with (gzip.open(p,'rb') if p.suffix=='.gz' else p.open('rb')) as f:
        for line in f:
            yield json.loads(line)


def intake():
    policy=ROOT/'configs/design/s1_quality_release_v1.json'
    require(sha(policy)=='220606d6836b7b68f4fc9e1d67d9fd8856ce8dfc3d536b4ad0d25d5e4ec82beb','Policy drift')
    events=[]
    return ReceiptRouter(JOIN),Segregation(json.loads(policy.read_bytes()),JOIN,events.append),events


def dry_request(s):
    if s is None:
        return {k:dict(item=None,feed=False) for k in 'AB'}
    response={}
    for i,lane in enumerate('AB'):
        code=s['qw'][171+i]
        require(not code or (i+1)*1000<code<(i+2)*1000,'Wrong dry code')
        item=lane+f'{code%1000-1:03d}' if code else None
        response[lane]=dict(item=item,feed=bool(s['qw'][173+i]&16))
    return response


def grant(scan,prime=False):
    q=scan['qw']
    return {k:dict(state=q[66+25*i],batch=q[50+24*i],prime=prime and k=='B') for i,k in enumerate('AB')}


def packages():
    require(all(sha(QA/k)==h for k,h in PINS.items()),'Archived sources')
    router,qa,events=intake()
    raw=json.loads((QA/'liquid_transfer_events.json').read_bytes())
    dry=(row for row in series(QA/'dry_plc_trace.jsonl.gz') if row['block']=='S')
    previous=None
    flow={}
    clock=0
    matched=0
    for row in series(QA/'native_line/wet_plc_trace.jsonl'):
        t=row['tick']
        if t<JOIN:
            continue
        require(t==clock+JOIN,'Wet alignment')
        s=next(dry)
        require(s['frame']==(clock+1)*12 and s['tick']==(clock+1)*60,'Dry alignment')
        st=dry_request(previous)
        pair=raw[2*clock:2*clock+2]
        require([e['packet_id'] for e in pair]==[str(s['tick'])+':'+k for k in 'AB'],'Packet identity')
        seen={k:e['actual_receiver'] for k,e in zip('AB',pair)}
        packets={k:e['outlet_packet'] for k,e in zip('AB',pair)}
        state=grant(row)
        routed=router.observe(t,s['tick']-60,state,st,seen,packets)
        qa.grant(s['tick'],routed['wet'],routed['feed'])
        for k,entry in zip('AB',pair):
            kg=entry['body_received'][0]
            if kg>0:
                owner=routed['receipts'][k]['owner']
                require(owner==seen[k] or kg<1e-9,'Wrong physical receipt')
                if owner is None:
                    continue
                matched+=1
                stats=flow.setdefault(owner,dict(kg=0.,after_close_kg=0.,after_idle_kg=0.))
                stats['kg']+=kg
                if not st[k]['feed']:
                    stats['after_close_kg']+=kg
                    if state[k]['state']==1:
                        stats['after_idle_kg']+=kg
        previous=s
        clock+=1
    require(next(dry,None) is None and len(raw)==2*clock==13584,'Horizon')
    truth=[r for r in series(QA/'quality_events.jsonl') if r['event']=='grant']
    require(events==truth and len(events)==len(flow)==14,'QA lots changed')
    return dict(scans=clock,packets=len(raw),positive_body_packets=matched,grants=events,
                units=flow,customer_release=False,first_units=sorted(r['item_id'] for r in events if r['first']))


def collector(arm):
    folder=POOL/('v2_'+arm+'01')
    report=POOL/'clock_reader'/('v2_'+arm+'01.json')
    require(sha(report)==ARMS[arm],'Wrong V2 report')
    proof=json.loads(report.read_bytes())
    for f in ('receipts.jsonl','frames.jsonl','native_line/wet_plc_trace.jsonl'):
        require(sha(folder/f)==proof['files'][f],'Mismatched source')
    scans=(r for r in series(folder/'native_line/wet_plc_trace.jsonl') if r['tick']>=JOIN)
    frames=(r for r in series(folder/'frames.jsonl') if r['frame'] and not r['frame']%12)
    router,qa,events=intake()
    count=0
    observed=0
    mass=0.
    for row,frame,wet in zip(series(folder/'receipts.jsonl'),frames,scans,strict=True):
        require(row['tick']==JOIN+count==wet['tick'] and frame['frame']==(count+1)*12,'Collector clock')
        received=frame['transfer']
        prime=row['command']['destination']==1
        # Physical support is measured independently of the actuator's destination.
        p,v=frame['p'],frame['v']
        supported=sum((a-b)**2 for a,b in zip(p,(3.15,-.75,.92)))<=.002**2 and sum(x*x for x in v)<=.005**2
        ready='CUP_B' if supported else None
        result=router.observe(wet['tick'],60*count,grant(wet,prime),dry_request(None),
                              dict(A=None,B=ready),dict(A=[0.,0.,0.],B=row['delta']))
        qa.grant(60*(count+1),result['wet'],result['feed'])
        if received:
            require(result['receipts']['B']['owner']=='CUP_B' and received['delta']==row['delta'],'Unexpected load')
            observed+=1
            mass+=row['delta'][0]
        count+=1
    require(count==420 and observed==150 and router.prime_seen and not events and not qa.lots,
            'Collector consumed a QA grant')
    return dict(scans=count,prime_intervals=observed,prime_kg=mass,qa_grants=len(events),
                next_batch_counter=qa.last_batch,customer_release=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    with args.output.open('x',encoding='utf8',newline='\n') as out:
        try:
            pkg=packages()
            results={k:collector(k) for k in ARMS}
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc)),out)
            raise
        report=dict(verified=True,reader=sha(Path(__file__)),module=sha(ROOT/'sim/materialflow/collector_custody.py'),
                    scope='Separate recorded arms. No combined schedule, customer authorization or new physical run.',
                    packages=pkg,collector=results,whole_testbed_qualified=False)
        json.dump(report,out,indent=2,allow_nan=False)
        out.write('\n')
    print(pkg['first_units'],pkg['units']['B000'],results)
