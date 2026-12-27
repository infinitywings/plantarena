"""Run and independently review recovery in elevated supply or robot handoff.

Use plan, run or verify. The robot service requires a sealed recording or
--live-robot in a configured full checkout. All detector inputs are passive.
"""
import argparse
import json
from pathlib import Path
import re
import os
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE),str(ROOT)]
import plantarena as guided
import evaluate_service as water
from sim.profile_demo import (calendar_brief, guided_handoff as gh, handoff_recovery as native,
                              handoff_recovery_report as viewer, recovery_alarms as alarms, passive_rules)
from sim.profile_demo.gravity_duration import source, inventory
from sim.profile_demo.study_fairness import check, digest, identity, read

VERSION = 'plantarena.robot.service_recovery.v1'
SCOPE = dict(admitted=False,formal_rank=None,causal_effect_established=False,interactive=False)
FIELDS = ('jobs','delay_generation','seed','hold_s')


def pins():
    files = [Path(__file__)] + [ROOT/'sim/profile_demo'/(k+'.py') for k in (
        'handoff_recovery','handoff_recovery_witness','handoff_alarm_witness','handoff_recovery_report',
        'recovery_alarms','boundary_worker','passive_readback','passive_rules','calendar_brief',
        'calendar_review','guided_handoff','guided_review','gravity_duration','study_fairness')]
    return {f.relative_to(ROOT).as_posix():source(f) for f in files}


def binding(brief):
    result = calendar_brief.resolve(brief)
    check(result['status']=='ready', result.get('question','Name a handoff service'))
    check(result['first_due_tick']==4500 and result['cadence_ticks'] in native.PERIODS and
          result['tolerance_ticks']==60, 'Reviewed schedules use 75 s first delivery, 72.45 or 75 s cadence and 1 s tolerance')
    # Requesting machine tending explicitly in the recovery workflow selects
    # delivery timing. Preserve both the wording and this service assumption.
    text = result['normalized']
    if not re.search(r'handoff|deliver|交付|交接',text,re.I):
        result['service_assumption'] = 'Handoff delivery at the inspection station'
        text += ' 交接' if re.search(r'机械臂|上下料|机器人',text) else ' handoff'
    result['service_text'] = text
    return result


def replay_inputs(record, seal):
    check(record is not None and seal, 'Supply both --record and its external --record-sha256')
    gh.check_record(record,seal)
    case = read(record/'case/campaign.json')
    config = case['handoff_study']
    return dict(jobs=case['jobs'],delay_generation=config['delay_generation'],
                seed=case['plant_seed'],hold_s=float(config['hold_s']))


def prepare(brief, options, candidate, record=None, seal=None):
    check(set(options)<=set(FIELDS), 'Unsupported robot options')
    mapping = binding(brief)
    supplied = dict(brief=mapping['service_text'],**options)
    source_type = gh.LIVE if record is None else gh.REPLAY
    if source_type==gh.LIVE:
        check(seal is None,'Cannot mix native and replay settings')
    else:
        observed = replay_inputs(record,seal)
        check(all(observed[k]==v for k,v in options.items()), 'Workload differs from recording')
        supplied.update(observed)
    base = guided.prepare(supplied,candidate,source_type,seal)
    schedule = base['assumptions']
    provenance = {k:('recording' if source_type==gh.REPLAY and v!='brief' and k not in options else v)
                  for k,v in schedule['origins'].items()}
    check(schedule['values']['hold_s']>0,'Use a positive hold to study recovery')
    check(base['domain']=='robot' and schedule['values']['jobs_per_arm']>=1,'Missing robot jobs')
    if candidate is not None:
        check(candidate['rules'][passive_rules.ROBOT]['op']!='constant',
              'Choose a distinct robot rule. Both constant controls are already included.')
    return dict(version=VERSION, brief=brief, mapping=mapping, options=options, origins=provenance,
                source=source_type, selected_cadence_ticks=mapping['cadence_ticks'], base=base,
                sources=pins(), controls=['always','quiet'],**SCOPE)


def check_plan(plan, record=None, rebuild=False):
    check(plan['version']==VERSION and plan['sources']==pins() and plan['controls']==['always','quiet']
          and all(plan[k] is v for k,v in SCOPE.items()),'Changed study scope, settings or source')
    mapping = binding(plan['brief'])
    base = plan['base']
    check(set(plan['options'])<=set(FIELDS) and plan['source'] in (gh.LIVE,gh.REPLAY),
          'Unexpected settings or source')
    req = base['request']
    check(all(req.get(k)==v for k,v in plan['options'].items()), 'Workload option mismatch')
    origins = {k:('recording' if plan['source']==gh.REPLAY and v!='brief' and k not in plan['options'] else v)
               for k,v in base['assumptions']['origins'].items()}
    check(identity(origins)==identity(plan['origins']), 'Changed provenance')
    check(identity(plan['mapping'])==identity(mapping) and base['request']['brief']==mapping['service_text']
          and plan['selected_cadence_ticks']==mapping['cadence_ticks'] and base['source']==plan['source']
          and base['domain']=='robot','Mismatched calendar, wording or physical source')
    if rebuild:
        check((record is None)==(plan['source']==gh.LIVE),'Recording required for replay only')
        rebuilt = prepare(plan['brief'],plan['options'],base['plan']['rules'].get('candidate'),record,
                          base['plan'].get('record_sha256'))
        check(identity(plan)==identity(rebuilt),'Changed profile, calendar, detector or recording')
    return plan


def present(plan):
    base = plan['base']
    req = base['assumptions']['values']
    if plan['source']==gh.REPLAY:
        basis = 'The paired recording supplies omitted workload settings.'
    else:
        basis = 'The profile supplies explicit settings and reviewed defaults for a new acquisition.'
    return (f"{basis} {req['jobs_per_arm']} packages per arm, seed {req['plant_seed']}, "
            f"{req['hold_s']:g} s pickup hold on package {req['delayed_generation']}. "
            f"The service clock starts at actor birth. First fixed delivery at 75 s. "
            f"Selected cadence {plan['selected_cadence_ticks']/60:g} s "
            f"({plan['mapping']['origins']['cadence_s']}). Both calendars are reported.")


def examine(folder, plan, run):
    experiment = folder/'experiment'
    submitted = plan['base']
    check(identity(read(experiment/'plan.json'))==identity(submitted), 'Wrong physical profile')
    inner = digest(experiment/'receipt.json')
    check(guided.portable(experiment,inner,digest(experiment/'plan.json'))['verified'], 'Failed physical study')
    pairs = experiment/'study'
    settings = submitted['plan']
    profile = settings['design']['profiles']['base']
    physical, values = native.pair(pairs/'pair',profile,cohort='guided')
    original = read(pairs/'summary.json')
    check(physical['public_group']==original['public_group']
          and physical['relative_first_s']==original['primary']['first_incremental']
          and physical['calendar']['4500']['new_misses']==original['calendar']['new_misses']
          and physical['matched_payload_cohort'], 'Mismatch in native evidence')
    roster = dict(settings['rules'])
    for k in plan['controls']:
        roster[k] = passive_rules.example(k)
    check(len({identity(r['rules'][passive_rules.ROBOT]) for r in roster.values()})==len(roster),
          'Duplicate robot expression in comparison')
    record = dict(physical=dict(physical,key='handoff',status='verified'),values=values)
    results = alarms.assess(folder/'review',record,roster,run)
    for k, entry in original['monitors'].items():
        check(entry['score_sha256']==results[k]['scores_sha256'] and
              entry['eligible']==results[k]['eligible'] and entry['decisions']==results[k]['scored'],
              'Participant decisions changed at the process boundary')
    rows = [dict(**record['physical'],monitors=results)]
    report = dict(version=VERSION, rows=rows, overview=alarms.summarize(rows,roster),
                  brief=plan['brief'], assumptions=present(plan),source_receipt=inner,source=plan['source'],
                  selected_cadence_ticks=plan['selected_cadence_ticks'], **SCOPE)
    html = viewer.render(report).encode('utf8')
    if run:
        gh.put(folder/'summary.json',report)
        with (folder/'report.html').open('xb') as f:
            f.write(html)
    check(identity(report)==identity(read(folder/'summary.json')) and html==(folder/'report.html').read_bytes(),
          'Recovery report differs')
    return report


def execute(folder, plan, record=None):
    check(not folder.exists() and (record is None or not folder.is_relative_to(record.resolve())),
          'Use an unused output directory outside the recording')
    check_plan(plan, record, True)
    folder.mkdir(parents=True)
    gh.put(folder/'plan.json',plan)
    gh.put(folder/'native-plan.json',plan['base'])
    try:
        if plan['source']==gh.LIVE:
            check(os.name=='nt','Native acquisition requires the configured Windows checkout')
            launch = HERE/'launch_guided_handoff.ps1'
            check(digest(launch)==plan['base']['plan']['launcher_pins']['setup/launch_guided_handoff.ps1'],
                  'Unexpected launcher')
            command = ['powershell.exe','-NoProfile','-File',str(launch),
                       '-Plan',str(folder/'native-plan.json'),'-PlanSha256',digest(folder/'native-plan.json'),
                       '-Output',str(folder/'experiment'),'-PythonExe',sys.executable]
            subprocess.run(command,cwd=ROOT,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            guided.execute(folder/'experiment',plan['base'],record)
        report = examine(folder,plan,True)
        check(identity(plan)==identity(read(folder/'plan.json')) and plan['sources']==pins(),'Changed enrollment')
        gh.put(folder/'receipt.json',dict(files=inventory(folder),version=VERSION,**SCOPE))
        return dict(source=report['source'], receipt_sha256=digest(folder/'receipt.json'),report='report.html',
                    plan_sha256=digest(folder/'plan.json'),attempts=1,verified_pairs=1,**SCOPE)
    except Exception as exc:
        gh.put(folder/'failure.json',dict(stage='simulation or readback',error=type(exc).__name__,
                                         reason=str(exc)[:200],**SCOPE))
        raise


def verify(folder, pin, regenerate=False):
    check(digest(folder/'receipt.json')==pin,'Untrusted recovery receipt')
    check(identity(read(folder/'receipt.json'))==identity(dict(files=inventory(folder),version=VERSION,**SCOPE)),
          'Different physical or scored evidence')
    data = read(folder/'plan.json')
    record = folder/'experiment/study/record' if data['source']==gh.REPLAY else None
    check_plan(data,record,regenerate)
    check(identity(read(folder/'native-plan.json'))==identity(data['base']), 'Different inner assignment')
    report = examine(folder,data,False)
    check(digest(folder/'receipt.json')==pin and read(folder/'receipt.json')['files']==inventory(folder),
          'Evidence changed during reconstruction')
    return dict(reconstructed=True, verified_pairs=1, source=report['source'], plan_regenerated=regenerate,
                receipt_sha256=pin, **SCOPE)


def main():
    probe = argparse.ArgumentParser(add_help=False,allow_abbrev=False)
    for key in ('brief','plan','verify','folder'):
        probe.add_argument('--'+key)
    a,_ = probe.parse_known_args()
    arg = sys.argv[1] if len(sys.argv)>1 else ''
    if a.verify or a.folder or a.plan:
        folder = Path(a.verify or a.folder) if a.verify or a.folder else None
        path = (folder/('extension.json' if (folder/'extension.json').exists() else 'plan.json')
                if folder is not None else Path(a.plan))
        version = read(path).get('version')
        robot = version==VERSION
    else:
        robot = bool(a.brief and calendar_brief.ROBOT.search(a.brief.casefold()))
    if arg not in ('-h','--help','') and not robot:
        if arg=='verify' and (a.folder or a.verify) and version==water.VERSION:
            sys.argv = [sys.argv[0],'recovery',
                        *[re.sub(r'^--folder(?==|$)','--verify',v) for v in sys.argv[2:]]]
        return water.main()
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('command',choices=('plan','run','recovery','verify'))
    parser.add_argument('--brief')
    parser.add_argument('--plan',type=Path)
    parser.add_argument('--plan-sha256')
    parser.add_argument('--verify','--folder',dest='verify',type=Path)
    parser.add_argument('--receipt-sha256')
    parser.add_argument('--rebuild-plan',action='store_true')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--candidate',type=Path)
    source_select = parser.add_mutually_exclusive_group()
    source_select.add_argument('--record',type=Path)
    source_select.add_argument('--live-robot', action='store_true')
    parser.add_argument('--record-sha256')
    for k in ('jobs','delay-generation','seed'):
        parser.add_argument('--'+k,type=int)
    parser.add_argument('--hold-s',type=float)
    args = parser.parse_args()
    opts = {k:getattr(args,k) for k in FIELDS if getattr(args,k) is not None}
    if args.verify:
        check(args.command in ('verify','recovery') and args.receipt_sha256 and not any(
            [args.candidate,opts,args.plan,args.plan_sha256,args.brief,args.output,args.record,args.record_sha256,args.live_robot]),
            'Choose the saved result and its independent receipt only')
        result = verify(args.verify.resolve(),args.receipt_sha256,args.rebuild_plan)
    else:
        check(args.output and not args.output.exists() and not any([args.receipt_sha256,args.rebuild_plan])
              and args.command!='verify', 'Use a fresh output path')
        if args.plan:
            check(args.command in ('run','recovery') and digest(args.plan)==args.plan_sha256 and not any(
                [args.brief,opts,args.candidate,args.live_robot,args.record_sha256]), 'Use the exact reviewed plan')
            plan = check_plan(read(args.plan),args.record,True)
            check(digest(args.plan)==args.plan_sha256, 'Plan changed')
        else:
            check(args.brief and (args.record or args.live_robot) and not args.plan_sha256,
                  'Choose --live-robot or supply --record and --record-sha256')
            rule = passive_rules.parse(args.candidate.read_bytes()) if args.candidate else None
            plan = prepare(args.brief,opts,rule,args.record,args.record_sha256)
        print(json.dumps(dict(source=plan['source'], choices=present(plan),origins=plan['origins'])),flush=True)
        if args.command=='plan':
            gh.put(args.output,plan)
            result = dict(plan_sha256=digest(args.output),source=plan['source'],**SCOPE)
        else:
            result = execute(args.output.resolve(),plan,args.record)
    print(json.dumps(result))
    return 0


if __name__=='__main__':
    try:
        sys.exit(main())
    except (ValueError,OSError,IndexError,KeyError,ArithmeticError,TypeError,ImportError,
            RuntimeError,subprocess.CalledProcessError) as exc:
        print(json.dumps(dict(error=str(exc),**SCOPE)))
        sys.exit(2)
