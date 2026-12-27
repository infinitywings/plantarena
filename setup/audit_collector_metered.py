"""Independent S1 V2 meter, custody, owner and motion comparison.

Reconstruct both new meter channels independently from completed intervals.
Validate V2 source identity before loading raw run data. The V1 reader is
kept immutable and is used only for its physical owner and stock checks.
"""
import argparse
from decimal import Decimal, ROUND_HALF_EVEN
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit_collector_custody as c
import audit_collector_motion as motion

ROOT,BASE,read,check,digest,encode = c.ROOT,c.BASE,c.read,c.check,c.digest,c.encode
STUDY=ROOT/'configs/design/s1_collector_join_v2.json'
CONFIG='ba0c495fa1e0fceb8c569e325dd96d850d6a825c38fb8e8a8a043530cd4fe29e'
PROGRAM='cdf73eb6b78c48507280d749df93e8c65ffd8894fa2a99a08ae7c4cee19b9b8a'
OWNER='80be56191061fbac9a69ebd0793e1cb55903cacc92ee9d3c6136a428edfcdbc7'
CUSTODY='3319e2218d5b42234ad1ec2693ef8d6e914e1be8268724c0b77be31caa35e254'
MOTION='1258cc231b91dd878ebee2005202a9d60f1c04a108b2388d65908f1f2296dd00'
PREVIOUS={'recovery':('live01','ca7e2ebfcf2a54aeb1aaf8cd62a27172adc49d2ba108d49fc8d11bb12805cecd'),
          'matched':('live02','ff824a21d86384db6f4ac068e4c307bdb8aa3bf222f7f0085eefb6ac2a71c384')}
COMMON=('clock.json','native_line/line_res.csv','native_line/join.json','frames.jsonl','scene.usda',
        'waste.jsonl','waste_summary.json')


def instruments(frames,decisions,waste,prior):
    check(len(frames)==5041 and len(decisions)==len(prior)==420 and len(waste)==190,'Horizon')
    total_ug=0
    permitted=[]
    worst=[0.,0.]
    for n,(row,base) in enumerate(zip(decisions,prior,strict=True)):
        frame=frames[n*12]
        check(frame['frame']==12*n and row['tick']==c.JOIN+n,'Reading offset')
        gram=max(0,round((frame['mass_kg']-.12)*1000))
        flow=int((Decimal(total_ug)/1000000).to_integral_value(rounding=ROUND_HALF_EVEN))
        expected=dict(base,signals=dict(base['signals'],cup_g=gram,draw_g=flow))
        check(encode(row)==encode(expected),'Gram signal, command or transfer drift at '+str(n))
        worst[0]=max(worst[0],abs(gram-frame['contents'][0]*1000))
        worst[1]=max(worst[1],abs(flow-total_ug/1e6))
        if row['command']['permit']:
            check(gram==20 and flow==236 and not row['command']['drain'],'Unsupported clearance')
            permitted.append(n)
        if n>=230:
            stroke=waste[n-230]
            count=Decimal(str(stroke['flow_kg_s']))*100000000
            observed=Decimal(str(stroke['delta'][0]))*1000000000
            check(abs(count-observed)<Decimal('0.0001') and stroke['tick']==c.JOIN+n,'Meter timestamp or mass')
            total_ug+=int(count.to_integral_value(rounding=ROUND_HALF_EVEN))
    check(permitted and max(worst)<=.51,'Meter errors or no clearance')
    return dict(indicated_pairs=420,first_permit=permitted[0],permitted_scans=len(permitted),
                maximum_indication_errors_g=worst,extracted_micrograms=total_ug)


def audit(folder):
    folder=folder.resolve()
    check(folder.parent==BASE and digest(STUDY)==CONFIG and digest(Path(c.__file__))==CUSTODY
          and digest(Path(motion.__file__))==MOTION and digest(Path(c.old.__file__))==c.MONITOR
          and digest(Path(c.wet.__file__))==c.ASSAY,'Unexpected dependency')
    proto=read(folder/'protocol.json')
    arm=proto['arm']
    check(arm in PREVIOUS and proto['api']=='s1.collector.v2' and encode(proto['settings'])==encode(read(STUDY))
          and proto['whole_testbed_qualified'] is False and proto['clock']['monotonic'] is True and
          0<proto['clock']['resolution']<=1e-6,'Protocol')
    check(proto['sources']['setup/run_collector_join_v2.py']==PROGRAM and
          proto['sources']['sim/materialflow/collector_worker_v2.py']==OWNER,'Changed driver')
    for name,h in proto['sources'].items():
        p=(ROOT/name).resolve()
        check(p.is_relative_to(ROOT) and digest(p)==h,'Changed input '+name)
    prior_name,pin=PREVIOUS[arm]
    prior=BASE/prior_name
    check(digest(prior/'result.json')==pin,'Unrecognized V1 arm')
    old=read(prior/'result.json')
    result=read(folder/'result.json')
    check(result['status']=='complete' and result['arm']==arm and result['live_wet'] is True
          and result['closed_loop'] is True and result['frames']==5041 and result['package_grants']==0
          and result['assay'] is result['customer_release'] is result['whole_testbed_qualified'] is False
          and not any('failure' in k for k in result),'Incomplete trial')
    check(set(result['files'])==c.FILES and all(digest(folder/n)==h for n,h in result['files'].items()),
          'Changed evidence')
    for field in ('permit_at','solver_attribute','frames','contents','maximum','return_start_frame',
                  'physics_engine','frames_sha256','scene_sha256'):
        check(encode(result[field])==encode(old[field]),'Physical summary drift '+field)
    identical={k:result['files'][k]==old['files'][k]==digest(prior/k) for k in COMMON}
    check(all(identical.values()),'Physical change from original arm')
    raw=folder.with_suffix('.log').read_bytes()
    log=raw.decode('utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
    check('Simulation App Shutting Down' in log and 'Wet join 2931.8' in log and
          [json.loads(x) for x in log.splitlines() if x.startswith('{"status":')]==[result],'Runtime result mismatch')
    cfg=read(c.wet.CFG)
    check(digest(c.wet.CFG)==c.wet.CONFIG_DIGEST,'Grading drift')
    cfg['stop_tick']=c.STOP
    native=read(folder/'native_line/result.json')
    join=read(folder/'native_line/join.json')
    check(native['join_tick']==join['join_tick']==c.JOIN and native['last_tick']==c.STOP and
          native['native_process_exit_code']==0 and native['wet_plc']['transactions']==c.STOP-1 and
          native['release_hold']['python_grant'] is False and 'restored_from' not in native,'Wrong native owner')
    rows,edges,balances=c.wet.read_native(folder,cfg,native,join)
    decisions=c.pair_calls(folder,rows)
    waste=list(c.lines(folder/'waste.jsonl'))
    stock=c.total_stock(rows,decisions,waste,arm)
    check(old['files']['receipts.jsonl']==digest(prior/'receipts.jsonl'),'Historical receipt changed')
    base=list(c.lines(prior/'receipts.jsonl'))
    frames=list(c.lines(folder/'frames.jsonl'))
    measures=instruments(frames,decisions,waste,base)
    check(measures['first_permit']==result['permit_at']==c.EXPECTED[arm],'Changed clearance')
    # Replay only the physical inequalities after separately validating the two
    # new gram readings. V1 and V2 must give identical exposure and outflow.
    packets,meter,wet_review=motion.deposits(folder/'native_line/line_res.csv',decisions)
    fixed=motion.rigid.station(read(ROOT/motion.rigid.CONFIG))
    pose=motion.pose_audit(frames,read(folder/'clock.json'),packets,fixed)
    duty=motion.waste_check(frames,base,waste,read(folder/'waste_summary.json'),meter,arm=='recovery')
    check(duty['permit_scan']==measures['first_permit'],'Mechanical readiness')
    solver=c.wet.owner_readback(folder,native)
    history=c.owner_history(folder,read(c.wet.PLANT)['native_line'],native,edges)
    check(solver['native_returns']==history['returns'] and history['windows']['total_span_s']<=result['wall_s'] and
          history['windows']['initialization_s']<=result['join_wall_s'],'Host RPC duration or solver count')
    check(all(digest(folder/n)==h for n,h in result['files'].items()),'Source changed during audit')
    return dict(verified=True,authority='Local simulation only. V2 collector pressure and package delivery unassessed.',
                arm=arm,reader_sha256=digest(Path(__file__)),files=result['files'],
                identical_physical_files=identical,prior_result_sha256=pin,
                measurements=measures,wet=wet_review,pose=pose,waste=duty,owner=history,
                strict_timing_passed=history['windows']['strict_pass'],solver=solver,stock=stock,balances=balances,
                first_permit_s=measures['first_permit']/10,wall_s=result['wall_s'],
                whole_testbed_qualified=False,customer_release=False,observed_delivery=None,formal_rank=None)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('--output',required=True,type=Path)
    args=ap.parse_args()
    check(args.output.resolve().parent==BASE/'clock_reader','Review directory only')
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        try:
            report=audit(args.folder)
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc)),f)
            raise
        json.dump(report,f,indent=2,allow_nan=False)
        f.write('\n')
    print(report['strict_timing_passed'],report['first_permit_s'],report['measurements'])
    raise SystemExit(0 if report['strict_timing_passed'] else 1)
