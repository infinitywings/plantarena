"""Generate, run and verify water or robot service diagnostics with one JSON participant."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'setup'),str(ROOT)]
from sim.profile_demo import guided_handoff as robot, family_portable
from sim.profile_demo.study_fairness import read, digest, identity, check
from sim.profile_demo.guided_handoff import put, same

VERSION='plantarena.guided.v1.1'
WATER='new_epanet_diagnostic'
LIMITS=dict(admitted=False,formal_rank=None)
FILES=('setup/plantarena.py','setup/guided_water.py','sim/profile_demo/guided_handoff.py',
       'sim/profile_demo/guided_review.py','sim/profile_demo/family_portable.py',
       'sim/profile_demo/family_contrasts.py','sim/profile_demo/guided_report.py')


def water_origins(mapping,entries):
    """The inner plan describes the translated text. Preserve provenance of the user's actual words."""
    edits={e['field'] for e in mapping['edits']}
    options=mapping['original']
    labels=[]
    for entry in entries:
        row=dict(entry)
        key=entry['field']
        if key=='filters' and key in edits:
            given=key in options
            row.update(origin='explicit count option' if given else 'assumed count for unspecified parallel filters',
                       uncertain=not given)
        if key=='reserve_join' and key in edits:
            row.update(origin='unknown in original brief, comparing both joins',uncertain=True)
        elif len(row['values'])>1 and key in ('filters','outlets','reserve_join'):
            row.update(origin='comparing alternatives',uncertain=True)
        labels.append(row)
    return labels


def report_bytes(plan,study,pin):
    summary=read(study/'summary.json')
    if plan['domain']=='water':
        from sim.profile_demo import family_report
        details=plan['assumptions']
        same(details['values'],water_origins(details['translated'],plan['plan']['panels'][0]['assumptions']),
             'Original assumption labels')
        same(details['translated']['original'],plan['request'],'Original user brief')
        same(details['translated']['translated'],plan['plan']['panels'][0]['request'],'Translated input')
        check(details['original']==plan['request']['brief'],'User description changed')
        summary.update(brief=details['original'],assumptions=details['values'],plan_sha256=pin)
        return family_report.render(summary).encode()
    from sim.profile_demo import guided_report
    return guided_report.render(plan,summary).encode()


def source_map():
    from sim.profile_demo.family_study import source_pins
    return {**source_pins(),**{n:hashlib.sha256((ROOT/n).read_bytes().replace(b'\r\n',b'\n')).hexdigest()
                              for n in FILES}}


def prepare(request,candidate=None,source=None,record_sha256=None):
    import guided_water
    from sim.profile_demo import study
    original=request['brief']
    check(type(original) is str and 0<len(original.strip())<=4096,'Supply one short service brief')
    text=original.casefold()
    handoff=bool(study.ROBOT.search(text))
    check(not (handoff and study.WATER.search(text)),'Describe one service per brief')
    if handoff:
        check(set(request)<={'brief','jobs','hold_s','delay_generation','seed'},'Water options on robot study')
        check(source in (robot.LIVE,robot.REPLAY),'Choose --record-sha256 for replay or --live-robot for a new capture')
        detail=robot.freeze(request,candidate,source,record_sha256)
        if source==robot.LIVE:
            detail['native_pins']=robot.live_sources()
            detail['launcher_pins']={k:digest(ROOT/k) for k in
                                     ('setup/launch_guided_handoff.ps1','setup/runtime_lock.ps1')}
        cell=detail['design']['intake']['plan']['candidates'][0]
        backend='Recorded Isaac Sim UR10 and ROS2' if source==robot.REPLAY else 'Fresh Isaac Sim UR10 and ROS2'
        assumptions=dict(values=dict(cell['assumptions'],backend=backend),origins=cell['origins'],evidence=source,
                         interpretation='Ordinary startup. Confirm recorded settings before replay.')
        domain='robot'
    else:
        check(source in (None,WATER) and record_sha256 is None,'Select a robot handoff for native recording options')
        source=WATER
        check(set(request)<=guided_water.s.fp.FIELDS,'Robot options on water study')
        translated,panel=guided_water.interpret(request)
        check(panel['status']=='ready',panel.get('question','Clarify the service outcome'))
        detail=guided_water.s.envelope([panel],candidate)
        assumptions=dict(original=original,translated=translated,values=water_origins(translated,panel['assumptions']),
                         settings=[c['spec'] for c in panel['cells']])
        domain='water'
    return dict(version=VERSION,domain=domain,source=source,request=request,assumptions=assumptions,
                detector_ids={k:identity(v) for k,v in detail['rules'].items()},plan=detail,
                sources=source_map(),**LIMITS)


def authenticate(path,pin):
    check(path.is_file() and not path.is_symlink() and digest(path)==pin,'Reviewed plan SHA-256 mismatch')
    data=read(path)
    body=data['plan']
    rebuilt=prepare(data['request'],body['rules'].get('candidate'),data['source'],body.get('record_sha256'))
    same(data,rebuilt,'Plan, interface, assumptions or source changed')
    check(digest(path)==pin,'Plan changed during validation')
    return rebuilt


def portable(folder,receipt_pin,plan_pin):
    """No simulator, planner, WNTR, JSON Schema, participant or Node is required."""
    seal=folder/'receipt.json'
    check(folder.is_dir() and not folder.is_symlink() and not seal.is_symlink()
          and digest(seal)==receipt_pin,'Outer receipt SHA-256 mismatch')
    r=read(seal)
    plan=read(folder/'plan.json')
    current=plan['version']==VERSION
    names={'plan.json','study','receipt.json'}|({'report.html'} if current else set())
    check({p.name for p in folder.iterdir()}==names and all(not p.is_symlink() and not p.is_junction()
          for p in folder.iterdir()),'Unexpected run contents')
    check((current or plan['version']=='plantarena.guided.v1') and r['version']==plan['version']
          and plan_pin==r['plan_sha256']==digest(folder/'plan.json')
          and r['domain']==plan['domain'] and r['source']==plan['source'] and
          all(r[k] is v and plan[k] is v for k,v in LIMITS.items()),'Changed study identity')
    body=plan['plan']
    same(plan['detector_ids'],{k:identity(v) for k,v in body['rules'].items()},'Rule identity')
    study=folder/'study'
    same(read(study/'plan.json'),body,'Execution did not use the reviewed plan')
    pin=r['study_sha256']
    check(type(r['elapsed_ns']) is int and r['elapsed_ns']>0,'Missing wall cost')
    if plan['domain']=='water':
        check(plan['source']==WATER and not body['registered'] and len(body['panels'])==1,'Water provenance')
        raw=family_portable.verify(study,pin)
        result=dict(verified=raw['verified'],**raw['primary'])
    else:
        check(plan['domain']=='robot' and plan['source']==body['source'],'Robot provenance')
        check(current==('prehold_clock' in body),'Unbound robot comparison clock')
        raw=robot.verify(study,pin,body)
        result=dict(verified=True,scheduled=1,verified_pairs=1,withheld_pairs=0,failed_pairs=0,
                    scored_decisions=sum(v['decisions'] for v in raw['monitors'].values()),
                    primary=raw['primary'],fixed_calendar_new_misses=raw['calendar']['new_misses'],
                    prehold_identical=raw['prehold_identical'],causal_effect_established=False)
    if current:
        check(digest(folder/'report.html')==r['report_sha256'] and
              (folder/'report.html').read_bytes()==report_bytes(plan,study,plan_pin),'Presentation drift')
    check(digest(seal)==receipt_pin and digest(folder/'plan.json')==plan_pin,'Run changed during review')
    return dict(**result,domain=plan['domain'],source=plan['source'],plan_sha256=plan_pin,
                receipt_sha256=receipt_pin,study_sha256=pin,detector_ids=plan['detector_ids'],
                scope='Recorded service and decisions only. No hardware qualification, host attestation or ranking.',
                **LIMITS)


def execute(folder,plan,record=None):
    from sim.profile_demo import family_study
    source=plan['source']
    check((record is not None)==(source==robot.REPLAY),'Supply a native recording only for replay')
    parent=folder.resolve()
    if record is not None:
        record=record.resolve(strict=True)
        check(not parent.is_relative_to(record),'Keep results outside source evidence')
    if source==robot.LIVE:
        check(os.environ.get('PLANTARENA_GUIDED_LOCK')=='held','Use the full-checkout PowerShell launcher')
    parent.mkdir(exist_ok=False,parents=True)
    put(parent/'plan.json',plan)
    pin=digest(parent/'plan.json')
    start=time.perf_counter_ns()
    try:
        approved=authenticate(parent/'plan.json',pin)
        detail=approved['plan']
        target=parent/'study'
        if source==WATER:
            # Solver restores its working directory to a known writable place.
            os.chdir(parent)
            subpin=family_study.execute(target,detail,lambda m:show(dict(study=m)))
        else:
            subpin=robot.execute(target,detail,record)
        check(source_map()==approved['sources'] and digest(parent/'plan.json')==pin,'Sources changed during study')
        with (parent/'report.html').open('xb') as f:
            f.write(report_bytes(approved,target,pin))
        put(parent/'receipt.json',dict(version=VERSION,domain=plan['domain'],source=source,
                                       report_sha256=digest(parent/'report.html'),
                                       plan_sha256=pin,study_sha256=subpin,
                                       elapsed_ns=time.perf_counter_ns()-start,**LIMITS))
        seal=digest(parent/'receipt.json')
        show(dict(plan_sha256=pin,receipt_sha256=seal,report='report.html'))
        return portable(parent,seal,pin)
    except Exception as error:
        put(parent/'failure.json',dict(stage='acquisition_or_review',reason=str(error)[:1000],
                                      kind=type(error).__name__,plan_sha256=pin,verified=False,**LIMITS))
        raise


def show(value):
    print(json.dumps(value,ensure_ascii=True,allow_nan=False),flush=True)


def parser():
    root=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    commands=root.add_subparsers(dest='command',required=True)
    commands.add_parser('example').add_argument('--output',type=Path,required=True)
    review=commands.add_parser('verify')
    review.add_argument('--folder',required=True,type=Path)
    review.add_argument('--receipt-sha256',required=True)
    review.add_argument('--plan-sha256',required=True)
    review.add_argument('--rebuild-plan',action='store_true')
    for mode in ('plan','run'):
        cmd=commands.add_parser(mode,allow_abbrev=False)
        inp=cmd.add_mutually_exclusive_group(required=True)
        inp.add_argument('--brief')
        if mode=='run':
            inp.add_argument('--plan',type=Path)
            cmd.add_argument('--plan-sha256')
            cmd.add_argument('--record',type=Path)
        choice=cmd.add_mutually_exclusive_group()
        choice.add_argument('--live-robot',action='store_true')
        choice.add_argument('--record-sha256')
        cmd.add_argument('--candidate',type=Path)
        for k in ('filters','outlets'):
            cmd.add_argument('--'+k,choices=('1','2','both'))
        cmd.add_argument('--reserve-join',choices=('upstream','downstream','both'))
        cmd.add_argument('--capacity-m3')
        cmd.add_argument('--demand-lps')
        cmd.add_argument('--alternatives',action='store_true')
        for k in ('jobs','delay-generation','seed'):
            cmd.add_argument('--'+k,type=int)
        cmd.add_argument('--hold-s',type=float)
        cmd.add_argument('--output',type=Path,required=True)
    return root


def main():
    args=parser().parse_args()
    if args.command=='verify':
        if args.rebuild_plan:
            authenticate(args.folder/'plan.json',args.plan_sha256)
        result=portable(args.folder,args.receipt_sha256,args.plan_sha256)
        show(dict(result,plan_regenerated=args.rebuild_plan))
        return 0 if result['verified'] else 3
    from sim.profile_demo import passive_rules, fixed_study
    if args.command=='example':
        put(args.output,passive_rules.example('quiet'))
        show(dict(example=str(args.output),note='Edit one expression for each instrument before use.'))
        return 0
    options={k:v for k,v in vars(args).items() if k not in
             ('command','plan_sha256','plan','candidate','output','record','record_sha256','live_robot')
             and v is not None and v is not False}
    for k in ('filters','outlets'):
        if options.get(k) in ('1','2'):
            options[k]=int(options[k])
    if getattr(args,'plan',None):
        check(not options and not args.candidate and not args.live_robot and not args.record_sha256,
              'A reviewed plan binds all parameters, participants and evidence origin')
        plan=authenticate(args.plan,args.plan_sha256)
    else:
        check(not getattr(args,'plan_sha256',None),'Use --plan-sha256 with --plan')
        candidate=fixed_study.value_or_error(args.candidate) if args.candidate else None
        source=robot.LIVE if args.live_robot else robot.REPLAY if args.record_sha256 else None
        plan=prepare(options,candidate,source,args.record_sha256)
    show(dict(domain=plan['domain'],source=plan['source'],assumptions=plan['assumptions'],
              detector_ids=plan['detector_ids']))
    if args.command=='plan':
        put(args.output,plan)
        show(dict(plan_sha256=digest(args.output)))
        return 0
    result=execute(args.output,plan,args.record)
    show(result)
    return 0 if result['verified'] else 3


if __name__=='__main__':
    try:
        sys.exit(main())
    except (ValueError,ArithmeticError,OSError,KeyError,TypeError,IndexError,RuntimeError,ImportError) as exc:
        show(dict(error=str(exc),verified=False,**LIMITS))
        sys.exit(2)
