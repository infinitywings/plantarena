"""Read-only admission checks and independent joint dry/wet incident reader for S1."""
import argparse
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.materialflow import dry_io,planned_stop as ps
from short_check_verdict import verdict


def load(p):
    return json.loads(Path(p).read_bytes())


def require(ok,reason):
    if not ok:raise ValueError(reason)


def digest(p):
    with Path(p).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def preflight(root):
    from sim.materialflow.dry_plc_loop import DryPLCLoop
    m=load(root/'preflight/manifest.json')
    require(digest(root/'preflight/manifest.json')==load(root/'preflight/preflight_only.json')['manifest_sha256'],'Probe identity')
    for name,h in m['source_sha256'].items():
        require(digest(ROOT/name)==h and digest(root/'preflight/source'/name)==h,'Preflight source changed '+name)
    plan=m['plan']
    original=load(ROOT/'configs/design/robot_packaging_native_line_hfix_s1_v4.json')
    short=root.name=='short'
    require(short or root.name=='campaign','Unknown experiment')
    expected=original['planned_stop'].copy()
    if short:expected.update(stop_at_s=400.,hold_s=10.)
    require(plan['planned_stop']==expected and m['order_count']==(2 if short else 56),'Stop or orders changed')
    require(plan['maximum_simulation_s']==(900 if short else 10800) and
            plan['maximum_wall_s']==(14400 if short else 129600),'Campaign horizon changed')
    require(plan['scope']==m['scope'] and 'finite commissioning orders only' in m['scope'],'Runtime scope')
    source=load(root/'rehearsal.json') if short else original
    require(source['scope']==original['scope'],'Source plan scope')
    keys={'id','lineage','maximum_simulation_s','maximum_wall_s','planned_stop','scope'}
    for k in (set(plan)|set(original))-keys:
        require(plan.get(k)==original.get(k),'Changed S1 profile field '+k)
    require(plan['native_line']['lines']==[{'program':'R1,CIP,R2','start_s':2.},{'program':'R2,CIP,R1','start_s':60.}],'Recipes')
    gate=ROOT/'outputs/s1_f1rh_20261204/f1rh_gate_v2/gate.json'
    require(digest(gate)==m['native_line_readback_sha256'],'F1-RH changed')
    for name,h in load(gate)['input_sha256'].items():require(digest(ROOT/name)==h,'F1-RH evidence changed '+name)
    build=root/'build'
    c=load(build/'plant_gc/plan_constants.json')
    require(c['order_count']==m['order_count'] and c['plan_id']==plan['id'],'PLC plan identity')
    require(c['program_sha256']==digest(build/'plant_gc/PlantControl.st'),'PLC text')
    require(c['w3b_release_hold']['join_rule']=='first_batch' and all(c['w5_planned_stop'][k]==v for k,v in expected.items()),'Declared wet modes missing')
    dry=DryPLCLoop(build,root,m,plant=True,journal=True)
    require(dry.pstop_schedule is not None and dry.twin.pstop is not None,'No controller schedule')
    print(json.dumps(dict(preflight=True,orders=m['order_count'],stop=expected,source_count=len(m['source_sha256']),
                          plc_sha256=c['program_sha256'],whole_testbed_qualified=False)))


def authorize_campaign(root,readers):
    """A passing verdict must describe the very rehearsal for this campaign."""
    preflight(root)
    checkroot=root.parent/'short'
    require(readers.parent==checkroot,'Unexpected rehearsal folder')
    v=load(readers/'verdict.json')
    previous=Path(v['attempt']).resolve()
    require(previous.parent.parent==checkroot and Path(v['readers']).resolve()==readers,'Unrelated prior trial')
    require(v['passed'] and v['mixed_checked'] and all(line['passed'] for line in v['lines']),'No mixed check')
    require(verdict(previous,readers,True)['passed'] and load(readers/'stop.json')['passed'],'Failed readback')
    require(load(readers/'products.json')['mixed']['verified'],'No confirmation of the mixed routes')
    a,b=load(previous/'manifest.json'),load(root/'preflight/manifest.json')
    require(a['order_count']==2 and b['order_count']==56 and a['weak_body']==b['weak_body']=='A000','Wrong demand or challenge')
    require({k for k in a.keys()|b.keys() if a.get(k)!=b.get(k)}=={'source_sha256','plan','order_count'},'Unmatched run inputs')
    require({k for k in a['plan'].keys()|b['plan'].keys() if a['plan'].get(k)!=b['plan'].get(k)}
            <={'id','lineage','maximum_simulation_s','maximum_wall_s','planned_stop'},'Unmatched plan assumptions')
    differences={k for k in a['source_sha256'].keys()|b['source_sha256'].keys()
                 if a['source_sha256'].get(k)!=b['source_sha256'].get(k)}
    require(differences=={(checkroot/'rehearsal.json').relative_to(ROOT).as_posix(),
                          'configs/design/robot_packaging_native_line_hfix_s1_v4.json'},'Producer changed between trials')
    print(json.dumps(dict(matched_short=True,verdict=digest(readers/'verdict.json'),shared_hashes=len(a['source_sha256'])-1,
                          scope='development only',quality=v['quality'])))


def run_readers(attempt,trace,dst,pixi):
    calls=[
        ('cycle_audit','run_frozen_audit.py',['setup.audit_robot_cycle'],[],False),
        ('recording_audit','run_frozen_audit.py',['setup.audit_native_recording'],[],False),
        ('ros2_readback','audit_ros2_robot_trace.py',[],['--client-trace',trace],False),
        ('dry_plc_readback','audit_dry_plc_trace.py',[],[],False),
        ('job_readback','audit_robot_job_trace.py',[],['--client-trace',trace],True),
        ('wet_readback','audit_plant_wet_trace.py',[],[],False),
        ('dose_readback','audit_dose_coupling.py',[],[],False),
        ('evidence','gate_c_evidence.py',[],['--client-trace',trace],False),
        ('gate_c_readback','audit_gate_c.py',[],['--client-trace',trace,'--evidence',dst/'evidence'],False),
        ('boundary_readback','audit_boundary_sink.py',[],['--scope','s02n'],True),
        ('filler_head','diag_filler_head.py',[],[],False),
        ('filled_grip_readback','audit_filled_grip.py',[],[],True),
        ('diag_d3_feedforward','diag_d3_feedforward.py',[],['--readback',dst/'filled_grip_readback.json'],True)]
    results={}
    for label,script,prefix,extra,use_pixi in calls:
        target=dst/(label if prefix or label=='evidence' else label+'.json')
        cmd=[pixi if use_pixi else sys.executable,'-B',ROOT/'setup'/script,*prefix,attempt,*extra,'--output',target]
        with (dst/(label+'.log')).open('xb') as log:
            results[label]=subprocess.run(list(map(str,cmd)),stdout=log,stderr=subprocess.STDOUT,cwd=ROOT).returncode
        print(label,results[label],flush=True)
    return results


def audit(series,dst,pixi):
    ix=load(series/'series.json')['final_attempt']
    require(ix is not None,'No final attempt')
    attempt=series/f'attempt_{ix}'
    trace=series/f'attempt_{ix}_motion_client_trace.jsonl'
    runs=run_readers(attempt,trace,dst,pixi)
    summary=verdict(attempt,dst,True)
    summary['reader_exit_codes']=runs
    try:
        from s1_stop_readback import inspect
        joint=inspect(attempt)
    except Exception as exc:
        joint={'passed':False,'error':repr(exc)}
    (dst/'stop.json').write_text(json.dumps(joint,indent=2))
    summary['lines'].append({'name':'joint_stop','passed':joint['passed'],'detail':joint.get('error','see stop.json')})
    summary['passed']=summary['passed'] and joint['passed']
    try:
        from s1_product_readback import audit as product_audit
        products=product_audit(attempt)
        (dst/'products.json').write_text(json.dumps(products,indent=2,allow_nan=False))
        summary['mixed_checked']=bool(products['mixed'] and products['mixed']['verified'])
        summary['quality']={k:products[k] for k in ['all_good_route_within_spec','conforming_good','off_spec_good','off_spec_good_kg']}
        summary['lines'].append({'name':'product_evidence','passed':True,'detail':'Reconstructed grade is reported separately from mechanical custody'})
    except Exception as exc:
        summary['lines'].append({'name':'product_evidence','passed':False,'detail':repr(exc)})
        summary['passed']=False
    summary['development_readback_only']=True
    summary['passed']=bool(summary['passed'] and all(v==0 or (k=='cycle_audit' and v==1) for k,v in runs.items()))
    (dst/'verdict.json').write_text(json.dumps(summary,indent=2))
    if not summary['passed']:raise SystemExit(1)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['preflight','audit','authorize'])
    parser.add_argument('path',type=Path)
    parser.add_argument('--readers',type=Path)
    parser.add_argument('--pixi')
    args=parser.parse_args()
    if args.action=='preflight':preflight(args.path.resolve())
    elif args.action=='authorize':authorize_campaign(args.path.resolve(),args.readers.resolve())
    else:audit(args.path.resolve(),args.readers.resolve(),args.pixi)
