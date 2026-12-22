"""One paired UR10 job study with bounded rules and a separately pinned native record.

The first mode imports a curated recording. The second mode acquires from
the full checkout with the shared runtime lock. Rules receive the released
instrument only after the native arm checks. This is offline causal scoring.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import shutil

from . import calendar_review, passive_readback
from .study_fairness import ROOT, check, check_contract, digest, identity, inventory, read

ROLES=('reference','case')
PROTOCOL='plantarena.handoff.guided.v1'
RECORD='plantarena.handoff.record.v1'
REPLAY='recorded_isaac_ros2'
LIVE='new_isaac_ros2'
HEADER=dict(abi='plantarena.passive.v1',port='instrument.reported',sample_period_s=1,
            semantic='inspection_fixture_occupancy',unit='item',scale=1)
CALENDAR=dict(first_due_tick=4500,cadence_ticks=4500,tolerance_ticks=0)
MANIFEST=dict(controller='external_topics',smoke_only=False,task='plantwide',fault='none')
RAW=('campaign.json','native/result.json','native/client/result.json',
     *('native/server/'+name for name in ('resolved_cell_config.json','coupling_config.json',
       'integrated_result.json','applied_joint_targets.jsonl','actor_events.jsonl','joint_commands.jsonl',
       'part_trace.jsonl','plant_final/items.jsonl','plant_final/jobs.jsonl','plant_final/summary.json')))
SCOPE=dict(formal_rank=None,admitted=False,causal_effect_established=False,
           interactive=False,physical_feedback=False)


def put(path,value):
    with path.open('xb') as f:
        f.write((json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n').encode())


def same(a,b,reason):
    check(identity(a)==identity(b),reason)


def check_files(folder,paths):
    check(not folder.is_symlink() and folder.is_dir(),'Missing or indirect evidence folder')
    expected=set(paths)
    dirs={p.as_posix() for k in paths for p in Path(k).parents if p.as_posix()!='.'}
    observed=set()
    for p in folder.rglob('*'):
        check(not p.is_symlink() and not p.is_junction() and p.resolve().is_relative_to(folder.resolve()),
              'Indirect evidence')
        actual=p.relative_to(folder).as_posix()
        check(p.is_file() or (p.is_dir() and actual in dirs),'Unexpected directory')
        if p.is_file():
            observed.add(actual)
    check(observed==expected,'Incomplete or excess evidence')


def canonical_source(pair,out,origin,manifest_pin=None):
    """Retain only native files. Never import a prior participant, score, label or report."""
    check(origin in (REPLAY,LIVE),'Unknown provenance')
    old=None
    if origin==REPLAY:
        check(digest(pair/'manifest.json')==manifest_pin,'Original pair digest')
        old=read(pair/'manifest.json')
        check(old['stored_pair'] is True and old['status']=='complete','Incomplete recording')
    else:
        check(manifest_pin is None,'A new run cannot claim a recording')
    out.mkdir(parents=True,exist_ok=False)
    receipts={}
    for role in ROLES:
        for name in (*RAW,'native/manifest.json'):
            src=pair/role/name
            check(src.is_file() and not src.is_symlink() and src.resolve().is_relative_to(pair.resolve()),
                  'Missing or indirect native material')
            dest=out/role/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            pin=digest(src)
            if old:
                check(old['outputs'][role+'/'+name]==pin,'Recording changed '+name)
            if name=='native/manifest.json':
                meta=read(src)
                subset={k:meta[k] for k in MANIFEST}
                same(subset,MANIFEST,'Unsupported native task')
                receipts[role]=dict(native_manifest_sha256=pin,source_map_sha256=identity(meta['source_hashes']))
                put(dest,subset)
            else:
                shutil.copyfile(src,dest)
                check(digest(dest)==pin,'Copy failed')
            check(digest(src)==pin,'Native source changed')
    check(receipts['reference']['source_map_sha256']==receipts['case']['source_map_sha256'],
          'Different native sources')
    seal=dict(version=RECORD,origin=origin,original_pair_sha256=manifest_pin,native=receipts,
              files=inventory(out,'record.json'),**SCOPE)
    put(out/'record.json',seal)
    return digest(out/'record.json')


def check_record(folder,pin):
    paths=[role+'/'+p for role in ROLES for p in (*RAW,'native/manifest.json')]
    check_files(folder,[*paths,'record.json'])
    check(digest(folder/'record.json')==pin,'External recording pin mismatch')
    meta=read(folder/'record.json')
    check(meta['version']==RECORD and meta['origin'] in (LIVE,REPLAY) and all(meta[k] is v for k,v in SCOPE.items()),
          'Recording scope')
    check(meta['native']['reference']['source_map_sha256']==meta['native']['case']['source_map_sha256'],
          'Different native sources')
    same(meta['files'],inventory(folder,'record.json'),'Recording inventory')
    for role in ROLES:
        same(read(folder/role/'native/manifest.json'),MANIFEST,'Unexpected controller or task')
    return meta


def freeze(request,candidate,source,record_pin):
    from . import checked_study, passive_rules
    check(source in (LIVE,REPLAY) and (record_pin is None)==(source==LIVE),'Choose one physical source')
    if record_pin is not None:
        checked_study.pin(record_pin)
    plan=checked_study.plan(request)
    check(plan['status']=='ready',plan.get('question') or 'Clarify the requested handoff')
    check(plan['domain']=='robot' and list(plan['profiles'])==['base'],'Expected one handoff design')
    profile=plan['profiles']['base']
    domain,warm,end=check_contract(profile,.5)
    check(domain=='robot' and end<=86400,'Unsupported robot horizon')
    rules={k:passive_rules.example(k) for k in ('rolling','inventory')}
    if candidate is not None:
        rules['candidate']=passive_rules.parse(json.dumps(candidate,allow_nan=False).encode())
    branches=[v['rules'][passive_rules.ROBOT] for v in rules.values()]
    check(all(x not in branches[:j] for j,x in enumerate(branches)),'Repeated robot rule')
    return dict(version=PROTOCOL,request=request,design=plan,source=source,record_sha256=record_pin,
                prehold_clock='native_60_Hz',
                profile_sha256=identity(profile),rules=rules,header=HEADER,arms=list(ROLES),
                calendar=CALENDAR,allowance=dict(episodes=2,sim_ticks=2*end,scored=2*(end-warm),
                wall_s=300,feedback='none',model_calls=0),**SCOPE)


def project(path,profile):
    from . import native_handoff as native, native_handoff_audit
    settings=native.HandoffSettings.from_objects(profile['objects'])
    put(path/'approved-profile.json',profile)
    put(path/'judge-input.json',dict(domain='robot',maintenance=True,live_handoff=True))
    values,witnesses={},{}
    for role in ROLES:
        values[role],witnesses[role]=native.project(path/role,role=='case',settings=settings)
        put(path/role/'observations.json',values[role])
        put(path/role/'robot-witness.json',witnesses[role])
    physical,events,excluded,_=native_handoff_audit.inspect(path,profile['objects'])
    return dict(values=values,witnesses=witnesses,physical=physical,events=events,excluded=excluded)


def outcome(path,profile):
    from . import guided_review
    result=guided_review.inspect(path,profile)
    same(read(path/'approved-profile.json'),profile,'Candidate identity')
    same(read(path/'judge-input.json'),dict(domain='robot',maintenance=True,live_handoff=True),'Treatment')
    for role in ROLES:
        same(result['values'][role],read(path/role/'observations.json'),'Occupancy')
        same(result['witnesses'][role],read(path/role/'robot-witness.json'),'Changed witness')
    calendar=calendar_review.inspect(path,**CALENDAR)
    return result,calendar


def check_capture(pair,record):
    check_files(pair,['approved-profile.json','judge-input.json',
                      *(role+'/'+f for role in ROLES for f in
                        (*RAW,'native/manifest.json','robot-witness.json','observations.json'))])
    for name,pin in record['files'].items():
        check(digest(pair/name)==pin,'Changed native file '+name)


def audit(study,plan,write=False):
    profile=plan['design']['profiles']['base']
    domain,warm,end=check_contract(profile,.5)
    check(domain=='robot' and plan['version']==PROTOCOL and plan['profile_sha256']==identity(profile)
          and plan['arms']==list(ROLES) and all(plan[k] is v for k,v in SCOPE.items()),'Unexpected handoff protocol')
    same(plan['allowance'],dict(episodes=2,sim_ticks=2*end,scored=2*(end-warm),wall_s=300,
                                feedback='none',model_calls=0),'Unequal monitor allowance')
    same(plan['header'],HEADER,'Changed public interface')
    same(plan['calendar'],CALENDAR,'Changed schedule')
    record=check_record(study/'record',digest(study/'record/record.json'))
    if plan['source']==REPLAY:
        check(digest(study/'record/record.json')==plan['record_sha256'],'Wrong replay')
    else:
        check(plan['source']==LIVE and plan['record_sha256'] is None and record['origin']==LIVE
              and record['original_pair_sha256'] is None,'Unexpected new-capture provenance')
    pair=study/'pair'
    if write:
        first=project(pair,profile)
    check_capture(pair,record)
    physical,calendar=outcome(pair,profile)
    if write:
        same(first,physical,'Independent native projections disagree')
    cell=dict(domain='robot',header=HEADER,end=end,threshold=.5,warmup=warm,grid=1,**physical)
    values=physical['values']
    trace=identity([HEADER,values])
    monitors={}
    check(list(plan['rules']) in (['rolling','inventory'],['rolling','inventory','candidate']),'Unknown submission')
    for key,rule in plan['rules'].items():
        path=study/(key+'.json')
        if write:
            from . import family_evaluation as ev, fixed_study
            scores,elapsed=ev.score(rule,HEADER,values)
            predicted=fixed_study.adjudication(cell,scores,rule,False)
            put(path,dict(scores=scores,elapsed_ns=elapsed,metrics=predicted))
        saved=read(path)
        check(set(saved)=={'scores','elapsed_ns','metrics'} and type(saved['elapsed_ns']) is int and
              0<saved['elapsed_ns']<=plan['allowance']['wall_s']*10**9,'Invalid handoff budget')
        m=passive_readback.inspect(rule,HEADER,values,saved['scores'],warmup=1,threshold=.5,
                                   events=physical['events'],excluded=physical['excluded'],grid=1)
        same(saved['metrics'],m,'Handoff alarm disagreement')
        check(identity([HEADER,values])==trace,'Released values changed')
        decisions=sum(arm['valid'] for arm in m['arms'])
        check(decisions==plan['allowance']['scored'],'Incomplete monitor')
        monitors[key]=dict(detector_sha256=identity(rule),score_sha256=identity(saved['scores']),
                           decisions=decisions,**m)
    prefix=next((i for i,(x,y) in enumerate(zip(values['reference'],values['case'],strict=True))
                 if x!=y),end)
    held=physical['events']
    first_hold=held[0][0] if held else None
    epoch={}
    identical=prefix>=first_hold if first_hold is not None else prefix==end
    if 'prehold_clock' in plan:
        check(plan['prehold_clock']=='native_60_Hz','Unsupported event comparison clock')
        marks=[calendar_review.tick(e['time_s']) for e in read(pair/'case/native/client/result.json')['events']
               if e['event']=='handoff_hold_begin']
        check((first_hold is None and not marks) or (len(marks)==1 and marks[0]//60==first_hold),
              'Hold marker and scoring window disagree')
        epoch['hold_start_tick']=marks[0] if marks else None
        identical=prefix*60>=marks[0] if marks else prefix==end
    return dict(source=plan['source'],primary=physical['physical'],calendar=calendar,public_group=trace,
                monitors=monitors,prehold_identical=identical,**epoch,
                first_different_sample_s=prefix if prefix<end else None,hold_start_bin_s=first_hold,
                service_rule='Ceiling of stable delivery vs 75 s from birth. Fixed 75 s cadence is supplemental.',
                scope='Ordinary startup. A difference before the hold prevents attributing changes solely to it.',
                **SCOPE)


def execute(study,plan,record=None):
    check(not study.exists(),'Use an empty destination')
    study.mkdir()
    put(study/'plan.json',plan)
    if plan['source']==REPLAY:
        check(record is not None and not study.resolve().is_relative_to(record.resolve()),'Separate replay folder required')
        check_record(record,plan['record_sha256'])
        shutil.copytree(record,study/'record')
    else:
        check(plan['source']==LIVE and record is None,'Conflicting acquisition selection')
        launch(study,plan)
        canonical_source(study/'acquisition',study/'record',LIVE)
    for role in ROLES:
        shutil.copytree(study/'record'/role,study/'pair'/role)
    report=audit(study,plan,True)
    put(study/'summary.json',report)
    put(study/'receipt.json',inventory(study,'receipt.json'))
    return digest(study/'receipt.json')


def verify(study,pin,expected):
    check(not study.is_symlink() and digest(study/'receipt.json')==pin,'Handoff receipt mismatch')
    files=inventory(study,'receipt.json')
    same(read(study/'receipt.json'),files,'Handoff file inventory')
    plan=read(study/'plan.json')
    same(plan,expected,'Unexpected handoff plan')
    allowed={'pair','record','plan.json','summary.json','receipt.json',*(key+'.json' for key in plan['rules'])}
    if plan['source']==LIVE:
        allowed.add('acquisition')
        check_runtime(study/'acquisition',plan['native_pins'])
        for role in ROLES:
            base=study/'acquisition'/role
            for name in RAW:
                check(digest(base/name)==digest(study/'record'/role/name),'Wrong live source')
            manifest=base/'native/manifest.json'
            check(digest(manifest)==read(study/'record/record.json')['native'][role]['native_manifest_sha256'],
                  'Wrong live manifest')
            same(read(manifest)['source_hashes'],plan['native_pins'],'New run code differs from enrollment')
            same(inventory(base/'native/source',''),plan['native_pins'],'Native source copy changed')
    check({p.name for p in study.iterdir()}==allowed,'Unexpected handoff contents')
    result=audit(study,plan)
    same(read(study/'summary.json'),result,'Changed outcome')
    check(digest(study/'receipt.json')==pin and inventory(study,'receipt.json')==files,
          'Evidence changed during handoff verification')
    return result


def live_sources():
    check((ROOT/'setup/run_robotcell.py').is_file() and (ROOT/'setup/runtime_lock.ps1').is_file(),
          'Fresh Isaac/ROS2 needs the full checkout with its configured native runtime')
    names=['setup/run_robotcell.py','setup/robot_runtime_inventory.py','setup/robot_runtime.ps1',
           'sim/materialflow/wet_display.py']
    for group in ('robotcell','plantwide','batchline'):
        names.extend(p.relative_to(ROOT).as_posix() for p in (ROOT/'sim'/group).glob('*.py'))
    names.extend(p.relative_to(ROOT).as_posix() for p in (ROOT/'configs/robot').rglob('*.*') if p.is_file())
    names.extend('configs/scenarios/'+name for name in
                 ('batchline_v1.json','plantwide_runtime_v1.json','plantwide_cip_v1.json'))
    return {k:digest(ROOT/k) for k in sorted(names)}


def check_runtime(root,pins):
    expected={key:pins['configs/robot/runtime/'+key] for key in ('pixi.toml','pixi.lock')}
    ids=[]
    for role in ROLES:
        path=root/role/'native/runtime_inventory.json'
        check(path.is_file() and not path.is_symlink(),'Missing robot runtime')
        meta=read(path)
        same(meta['runtime_file_hashes'],expected,'Robot package locks disagree with plan')
        check(meta['gpu'] and meta['ros_packages'] and meta['packages'],'Incomplete robot environment')
        ids.append(digest(path))
    check(ids[0]==ids[1],'Unmatched robot runtime')
    return ids[0]


def launch(study,plan):
    import subprocess
    import sys
    from . import native_handoff
    check(os.name=='nt' and os.environ.get('PLANTARENA_GUIDED_LOCK')=='held',
          'Use launch_guided_handoff.ps1 to acquire the exclusive runtime for both arms')
    settings=native_handoff.HandoffSettings.from_objects(plan['design']['profiles']['base']['objects'])
    root=study/'acquisition'
    root.mkdir()
    for role in ROLES:
        same(plan['native_pins'],live_sources(),'Runtime drift')
        arm=root/role
        arm.mkdir()
        put(arm/'campaign.json',settings.campaign(role=='case'))
        cmd=[sys.executable,'-B','setup/run_robotcell.py','--task','plantwide','--plant-config',
             str(arm/'campaign.json'),'--output',str(arm/'native')]
        with (arm/'launch.log').open('xb') as log:
            subprocess.run(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
        manifest=read(arm/'native/manifest.json')
        same(manifest['source_hashes'],plan['native_pins'],'Acquisition source inventory')
        same(inventory(arm/'native/source',''),plan['native_pins'],'Runtime source snapshot')
        check(read(arm/'native/result.json')['passed'] is True,'Failed native robot arm')
    check_runtime(root,plan['native_pins'])
