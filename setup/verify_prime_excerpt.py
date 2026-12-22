"""Recompute the joined 24-second S1 component trace using the Python standard library.

Run from a checkout with Python 3.12 and no environment dependencies:
    python -I -S -B setup/verify_prime_excerpt.py
This is a recorded-evidence reader. It does not contact either simulator.
"""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit_live_prime_hr as high

v = high.v
rigid = v.travel.baseline
check, read, digest, encode = v.check,v.read,v.digest,v.encode
EVIDENCE = v.ROOT/'docs/evidence/plantarena-diagnostic-20261221'
REPORT = '4206f1e1dcee29eb17cd1f575f77bc5f4b4e40243313ba177204102bbb18e29a'
JOINED = '74d070937194bc9e9c8570cadc7a21208ec2c3be2512407b9de3342ea8704b3d'
INTERVALS = '35bea3780560581308baef21c0beafaae0061362c76cbd65054f3c0b5117fbf2'


def data(folder, name, pin):
    with gzip.open(folder/(name+'.gz'),'rb') as stream:
        content=stream.read(2_500_001)
    check(len(content)<=2_500_000 and hashlib.sha256(content).hexdigest()==pin,'Changed excerpt '+name)
    return content.splitlines()


def geometry():
    fixed={k:x for k,x in rigid.MOUNT.items() if k!='Plate_local'}
    for name,dy in [('JawMinus_B',-.115),('JawPlus_B',.115),('Nozzle_B',0)]:
        fixed[name]=[[3.15,-.75+dy,.83 if dy else .98],[.08,.02,.02] if dy else [.008,.008,.04]]
    return fixed


def liquid(records,frames,receipts,cfg):
    header=records[0].decode('ascii').split(',')
    balance=v.wet.Balance(header,cfg['limits'])
    rows={}
    check(len(records)==242 and len(receipts)==240 and len(frames)==2881,'Incomplete excerpt')
    for i,raw in enumerate(records[1:]):
        values=[v.wet.parse_number(field) for field in raw.decode('ascii').split(',')]
        check(len(header)==len(values),'Truncated native sample')
        balance.observe(values,i)
        r=rows[i+v.JOIN]=dict(zip(header,values))
        check(abs(10*r['time']-v.JOIN-i)<1e-6,'Off the 100 ms grid')
    mass=v.HEAD+'.transferredMass'
    anchor=rows[v.JOIN][mass]
    cutoff=next(i for i in range(241) if round(1000*(rows[i+v.JOIN][mass]-anchor))>=250)
    check(cutoff==140,'Invalid cutoff')
    transfers={}
    unassigned=[]
    phases=Counter()
    for j,msg in enumerate(receipts):
        t=v.JOIN+j
        before,after=rows[t],rows[t+1]
        public=v.signal(frames[12*j],j,before[mass]-anchor,cutoff)
        phases[public['phase']]+=1
        v.wet.validate_commands(before,[0,public['request']],after)
        for head in v.wet.HEADS+v.wet.INACTIVE:
            command=public['request'] if head==v.HEAD else 0
            key=head.replace('.fill','_fill_').replace('[','').replace(']','').lower()
            check(after[v.wet.SPEC['receipt'][key]]==command==after[head.replace('.fill','.effectiveFill')],
                  'Unapproved discharge')
            change=[after[head+'.'+k]-before[head+'.'+k] for k in v.wet.TOTAL]
            if head==v.HEAD:
                v.receipt(msg,public,change)
            if head==v.HEAD and public['phase'] in ('prime','settle'):
                check(all(x>=-tol for x,tol in zip(change,v.wet.TINY)),'Backflow')
                transfers[(j+1)*12]=(t,change)
            else:
                v.wet.near(change,v.wet.EMPTY,v.wet.TINY,'Flow outside cup')
                unassigned.append(list(map(abs,change)))
    check(phases==v.PHASES,'Incomplete control history')
    v.wet.near(v.wet.accumulate(unassigned),v.wet.EMPTY,v.wet.STOCK_TOL,'Accumulating losses')
    collected=v.wet.accumulate([x[1] for x in transfers.values()])
    v.wet.bound_cup(collected[0],cfg)
    metered=v.wet.assess_transfer(rows,2,v.HEAD,v.JOIN+50,v.JOIN+200,v.JOIN+cutoff,collected)
    return transfers,metered,balance.peaks


def review(root=EVIDENCE):
    file=root/'live_review/hr01.json'
    check(digest(file)==REPORT,'Untrusted full-host result')
    expected=read(file)
    check(expected['passed'] and expected['physical_repeat'] and not expected['whole_testbed_qualified'],
          'Wrong scope')
    folder=root/'live02'
    files=expected['files']
    for name in ['rpc_timing.jsonl','clock.json','protocol.json','result.json','instrument.json','timing.jsonl']:
        check(digest(folder/name)==files[name],'Changed recorded evidence '+name)
    check(digest(folder/'owner_intervals.json')==INTERVALS,'Changed owner interval')
    spans=read(folder/'owner_intervals.json')
    check([p[0] for p in spans]==list(range(v.JOIN,v.STOP)),'Timing range')
    timing=high.timing(list(v.lines(folder/'rpc_timing.jsonl')),read(folder/'result.json')['wall_s'],
                       [(a,b) for _,a,b in spans])
    check(encode(timing)==encode(expected['high_resolution']) and timing['strict_wall_passed'],'Clock drift')
    wet=data(folder,'joined.csv',JOINED)
    frames=[rigid.decode(r.decode('utf8')) for r in data(folder,'frames.jsonl',files['frames.jsonl'])]
    receipts=[rigid.decode(r.decode('utf8')) for r in data(folder,'receipts.jsonl',files['receipts.jsonl'])]
    cfg=read(v.wet.CFG)
    transfers,measured,peaks=liquid(wet,frames,receipts,cfg)
    scene=root/'clocks01/fresh_PGS_position/scene.usda'
    check(digest(scene)==files['scene.usda'],'Different carriage')
    fixed=geometry()
    rigid.scene(scene.read_text(encoding='utf8'),fixed)
    projected,clock=v.clock.clocks(frames,read(folder/'clock.json'))
    check(clock['clock_consistent'],'Physical callbacks')
    for row in projected:
        check(row.pop('rate_target_m_s')==0 and row.pop('drive_readback')==[v.travel.f32(row['target_m']),0.],
              'Motion command mismatch')
    motion=rigid.trajectory(projected,transfers,fixed)
    speed=v.travel.consistency(projected)
    check(speed['velocity_passed'] and motion['velocity_consistent'],'Unreconciled speed')
    v.wet.near(motion['contents'],measured['delivered_kg_tracer_J'],v.wet.METER_TOL,'Wet to rigid custody')
    check(list(measured['delivered_kg_tracer_J'])==expected['coupling']['metered']['delivered_kg_tracer_J']
          and motion['contents']==expected['motion']['physical']['contents'],'Host disagreement')
    return dict(verified=True,scope='Archived 24 s coupling only',frames=len(frames),wet_endpoints=len(wet)-1,
                scans=len(receipts),transfers=len(transfers),contents_kg_marker_kg_enthalpy_J=motion['contents'],
                tail_kg=measured['post_close_kg_tracer_J'][0],peak_balance_errors=peaks,
                final_rigid_kg=motion['final_measured_mass_kg'],velocity_errors=speed['observed'],
                registered_hz=clock['manager_hz'],strict_timing=timing['strict_wall_passed'],
                whole_testbed_qualified=False,customer_release=False,formal_rank=None)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output',type=Path)
    args=ap.parse_args()
    summary=review()
    text=json.dumps(summary,allow_nan=False,indent=2)
    if args.output:
        with args.output.open('x',encoding='utf8',newline='\n') as out:
            out.write(text+'\n')
    print(text)
