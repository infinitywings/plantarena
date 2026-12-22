"""Recompute the two joined S1 commissioning segments, standard library only.

No simulator or controller is executed. This package covers the 42 s after
joining. The complete solver warm-up and host timing need the native archive.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit_collector_custody as custody
import audit_collector_motion as motion
import audit_collector_v2 as v2
from verify_prime_excerpt import geometry

v1=v2.v1
ROOT,wet,check,read,encode=custody.ROOT,custody.wet,custody.check,custody.read,custody.encode
PACKAGE=ROOT/'docs/evidence/plantarena-controller-20261221'
PIN='e56c15b87e5831979ef43373a3ed4cb227d74548604abaacf318f893a0c574e3'
INDEX=PACKAGE/'capture/index.json'
JOIN,COUNT=custody.JOIN,custody.COUNT


def unpack(name,index):
    file=INDEX.parent/name
    limits=index['files'][name]
    with gzip.open(file,'rb') as stream:
        data=stream.read(4_000_001)
    check(len(data)<=4_000_000 and len(data)==limits['bytes'] and
          hashlib.sha256(data).hexdigest()==limits['sha256'],'Corrupt member '+name)
    return data


def endpoints(index):
    rows=unpack('joined.csv.gz',index).splitlines()
    check(len(rows)==COUNT+2,'Wet horizon')
    header=rows[0].decode('ascii').split(',')
    cfg=read(wet.CFG)
    check(wet.sha(wet.CFG)==wet.CONFIG_DIGEST,'Limits changed')
    totals=wet.Balance(header,cfg['limits'])
    samples={}
    for i,line in enumerate(rows[1:]):
        values=[wet.parse_number(v) for v in line.decode('ascii').split(',')]
        check(len(values)==len(header),'Native columns')
        totals.observe(values,i)
        sample=samples[JOIN+i]=dict(zip(header,values))
        check(abs(sample['time']-(JOIN+i)*.1)<1e-6,'Wet clock')
        check(min(sample['water.pressure'],sample['stock.pressure'])>0 and
              sample['line[2].productDensity']>=990,'Pressure or density')
        for j,h in enumerate(motion.HEADS,25):
            check(sample[f'applied[{j}]']==sample[h.replace('.fill','.effectiveFill')],'Head response drift')
    return samples,totals.peaks


def control(arm,frames,plc,receipts,waste,rows):
    check(len(frames)==5041 and len(plc)==421 and len(receipts)==420 and len(waste)==190,'Horizon')
    origin=plc[0]
    v1.plc_status(origin,JOIN-1)
    check(not any(origin['qw'][k] for k in v1.META),'Premature start')
    hot,cold=origin['qw'][12:14]
    supervisor=v1.Collector(arm)
    instrument=v2.Meter()
    packets={}
    projection=[]
    for n,(tx,row) in enumerate(zip(plc[1:],receipts,strict=True)):
        tick=JOIN+n
        left,right=rows[tick],rows[tick+1]
        v1.plc_status(tx,tick)
        measurements=[left[name] for name in v1.wire.input_names()]
        fixed=[round(x*v1.SCALE) for x in measurements]
        hot=1000 if fixed[18]/v1.SCALE<347.15 else 0 if fixed[18]/v1.SCALE>349.15 else hot
        cold=1000 if fixed[19]/v1.SCALE>294.15 else 0 if fixed[19]/v1.SCALE<292.15 else cold
        signals,commands,state=supervisor.step(n,frames[12*n],fixed[15],motion.quiet(left))
        cup,draw=instrument.indications(n,frames[12*n],fixed[15],signals,commands)
        v2.verify_signals(signals,row['signals'],cup,draw)
        expected=v2.image(v1.submitted(tick,measurements,v1.signal_regs(signals,tick)),cup,draw)
        check(tx['written']==expected,'Changed sensor image')
        v1.validate_collector_image(tx['qw'],tx['ql'],origin,commands,state,supervisor.recorded_q,hot,cold)
        v1.applied(tx['qw'],[right[f'applied[{j}]'] for j in range(1,29)],tick)
        delta=[right[k]-left[k] for k in v1.TRANSFERS]
        stripped=dict(row,signals=signals)
        v1.confirm_scan(stripped,tick,signals,commands,state,delta)
        projection.append(stripped)
        if commands['destination']==1:
            check(signals['indexed'] and signals['up'] and not signals['high'],'Lost cup')
            packets[12*(n+1)]=(tick,delta)
        else:
            wet.near(delta,wet.EMPTY,wet.TINY,'Nozzle discharge outside cup')
        if n>=230:
            instrument.observe(n,waste[n-230],commands,frames[12*(n+1)])
    return supervisor.report(),instrument.summary(),packets,projection


def analyze(arm,index,rows,fixed):
    def raw(name):
        return unpack(arm+'/'+name+'.gz',index)
    def stream(name):
        return [wet.decode(s) for s in raw(name+'.jsonl').splitlines()]
    expected=PACKAGE/'clock_reader'/('v2_'+arm+'01.json')
    check(custody.digest(expected)==index['sources'][arm],'Changed host receipt')
    report=read(expected)
    check(report['verified'] and report['strict_timing_passed'] and report['arm']==arm,'Unverified source')
    for name in ['frames.jsonl','receipts.jsonl','waste.jsonl','waste_summary.json','clock.json']:
        check(index['files'][arm+'/'+name+'.gz']['sha256']==report['files'][name],'Member binding')
    frames,receipts,waste,plc=(stream(n) for n in ('frames','receipts','waste','controller'))
    controller,measured,packets,projected=control(arm,frames,plc,receipts,waste,rows)
    pose=motion.pose_audit(frames,wet.decode(raw('clock.json')),packets,fixed)
    inventory=motion.waste_check(frames,projected,waste,wet.decode(raw('waste_summary.json')),
                                 list(rows.values()),arm=='recovery')
    stock=custody.total_stock(rows,receipts,waste,arm)
    check(encode(stock)==encode(report['stock']),'Total balance differs')
    check(inventory['permit_scan']==controller['permit_scan']==report['measurements']['first_permit'],
          'Clearance differs')
    check(inventory['pumping_scans']==measured['strokes']==95 and len(packets)==150,'Interval coverage')
    return dict(permit_s=inventory['permit_scan']/10,margin_s=inventory['readiness_margin_s'],
                steps=pose['steps'],scans=len(receipts),deposit_intervals=len(packets),
                applied_values=len(receipts)*28,suction_intervals=measured['strokes'],
                withdrawn_kg=inventory['withdrawn'][0],delivered_kg=inventory['delivered_to_boundary'][0],
                residual_cup_kg=inventory['final_cup'][0],retained_line_kg=inventory['line_retained'][0],
                sealed_kg=inventory['previous_receiver_exported'][0],active_receiver_kg=inventory['receiver'][0],
                exchange_scans=[r['tick']-JOIN for r in inventory['exchange_events']],
                peak_custody_error=stock['max_custody_residuals_kg_marker_J'],
                observed_package_deliveries=None)


def audit():
    check(custody.digest(INDEX)==PIN,'Unexpected archive')
    index=read(INDEX)
    check(index['version']=='s1.collector.extract.v2' and index['from_tick']==JOIN
          and index['intervals']==COUNT and len(index['files'])==13,'Scope')
    rows,peaks=endpoints(index)
    fixed=geometry()
    scene=ROOT/'docs/evidence/plantarena-diagnostic-20261221/clocks01/fresh_PGS_position/scene.usda'
    check(custody.digest(scene)=='ed00ed9e1a48582e5bd67425d4686d12d9cc355c5df87dcb4bf1afb71637fa7e','Scene drift')
    motion.rigid.scene(scene.read_text(encoding='utf8'),fixed)
    arms={name:analyze(name,index,rows,fixed) for name in ('matched','recovery')}
    a,b=arms.values()
    check(a['permit_s']==32.5 and b['permit_s']==38.8 and a['delivered_kg']==b['delivered_kg'],
          'Comparison did not reproduce')
    return dict(verified=True,scope='42 seconds of matched and recovery simulation after join',
                arms=arms,shift_s=round(b['permit_s']-a['permit_s'],1),joined_balance_peaks=peaks,
                whole_testbed_qualified=False,formal_rank=None,customer_release=False)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output',type=Path)
    args=ap.parse_args()
    summary=audit()
    text=json.dumps(summary,allow_nan=False,indent=2)
    if args.output:
        with args.output.open('x',encoding='utf8',newline='\n') as output:
            output.write(text+'\n')
    print(text)
