"""Plan, evaluate and verify local studies with an explicit handoff production calendar."""
from contextlib import contextmanager
from decimal import Decimal
from fractions import Fraction
import json
import os
from pathlib import Path
import tempfile

from . import bridge, calendar_brief, calendar_review
from . import schedule_metrics as schedule
from .pilot_profile import put, normalize
from .study_fairness import check, digest, identity, inventory, read


VERSION = 'plantarena.scheduled.v1'
BASE = bridge.base
HERE = BASE.HERE
LIMITS = dict(formal_rank=None, admitted=False)
CALENDAR = ('first_due_s', 'cadence_s', 'propagation_tolerance_s')
TICKS = ('first_due_tick', 'cadence_ticks', 'tolerance_ticks')
HZ = 60
POLICY = 'b7d0642dbcdcaa0c193d7a76502efa337cf0a4127c766bdad20aaeb090bfbb70'
SCOPE = ('Diagnostic schedule from simulation epoch zero. Primary scores use the original per-birth deadlines. '
         'A later delivery after the held job is an observed shift. It does not establish exclusive causation.')


def sources():
    additions = ['scheduled.py', 'calendar_brief.py', 'calendar_review.py', 'schedule_metrics.py']
    return {**bridge.sources(), **{'sim/profile_demo/'+k:digest(HERE/k) for k in additions}}


def profile_for(record):
    return record['executable']['handoff']['base']['profile']['objects']


def workload(approved):
    objects = profile_for(approved)
    parts = {c['id']: c['parameters'] for c in objects['testbed']['components']}
    n = parts['customer']['jobs']['value']
    generation = parts['stage']['delay_generation']['value']
    check(parts['customer']['service_budget'] == {'value':75, 'unit':'s'}, 'Unexpected primary SLA')
    return n, generation, objects['scenario']['end_tick']*HZ


def policy(resolved, experiment):
    n, _, end = workload(experiment)
    first, period, tol = (resolved[k] for k in TICKS)
    if not all(type(v) is int and 0 < v < end for v in (first,period,tol)) or first+(n-1)*period >= end:
        raise ValueError('Use positive times within the observed horizon. The last due must precede '
                         f'{end//HZ} seconds for this {n}-package workload.')
    return dict(ticks_per_second=HZ, epoch='simulation_start', first_due_tick=first, cadence_ticks=period,
                tolerance_ticks=tol, fixed_due_ticks=[first+i*period for i in range(n)],
                origin=resolved['origins'], default_reference_sha256=POLICY,
                default_basis='First due 75 s. Cadence from median of 15 adjacent reference spacings at seed 200. '
                              'Later delivery threshold one second. Defaults are development assumptions.',
                rule='strictly later than deadline', scope=SCOPE)


def normalized_options(raw):
    result={}
    for k,v in raw.items():
        if isinstance(v,Decimal):
            check(v.is_finite() and Decimal(str(float(v)))==v, 'Input requires more decimal places')
            v=float(v)
        result[k]=v
    return result


def check_spans(edit):
    """Require reversible source edits and independently check decimal seconds."""
    text=edit['original']
    end=len(text)
    for change in sorted(edit['rewrites']+edit['spacing'],key=lambda r:r['start'],reverse=True):
        start,stop=change['start'],change['end']
        check(0 <= start <= stop <= end and text[start:stop]==change['original'], 'Calendar span drift')
        if start==stop:
            check(change['replacement']==' ' and change['reason']=='separate_package_count',
                  'Unrecognized location edit')
        else:
            ticks=edit[TICKS[CALENDAR.index(change['field'])]]
            check(change['replacement']=='' and Fraction(change['seconds'])*HZ==ticks==change['ticks'],
                  'Calendar rate or unit mismatch')
        text=text[:start]+change['replacement']+text[stop:]
        end=start
    check(text==edit['normalized'],'Unrecorded edit to the handoff brief')


def plan(request):
    check(type(request) is dict and isinstance(request.get('brief'),str), 'A short text request is required')
    check(not any(v is None for v in request.values()), 'Omit unspecified options')
    original=request['brief']
    opts={k:v for k,v in request.items() if k in CALENDAR}
    rest={k:v for k,v in request.items() if k not in CALENDAR}
    robot=bool(BASE.study.ROBOT.search(normalize(original)) or request.get('service')=='handoff')
    if opts and not robot:
        return dict(status='unsupported', original=original, question='Fixed package deadlines require a robot handoff.',
                    **LIMITS)
    edit=None
    if robot:
        edit=calendar_brief.resolve(original, **opts)
        if edit['status']!='ready':
            return dict(edit,**LIMITS)
        check_spans(edit)
        rest['brief']=edit['normalized']
    parent=bridge.plan(rest)
    if parent['status']!='ready':
        return dict(parent, original=original)
    if parent['domain']=='robot':
        check(edit is not None,'Unresolved robot schedule')
        try:
            clock=policy(edit,parent)
        except ValueError as exc:
            return dict(status='needs_input', original=original, question=str(exc), **LIMITS)
    else:
        check(edit is None,'Calendar requires a handoff service')
        clock=None
    canonical=dict(parent['request'],brief=original,**normalized_options(opts))
    output=dict(version=VERSION,status='ready',request=canonical,domain=parent['domain'],study=parent,
                calendar=clock,calendar_text=edit,scheduled=parent['scheduled'],**LIMITS)
    return dict(output,plan_id=identity(output))


def approve(record):
    check(record.get('version')==VERSION and record.get('status')=='ready', 'Expected a reviewed schedule plan')
    rebuilt=plan(record['request'])
    BASE.same(rebuilt,record,'Scheduled study or assumption provenance')
    return rebuilt


def read_plan(path,pin):
    check(digest(path)==BASE.pin(pin),'Wrong reviewed plan hash')
    approved=approve(read(path))
    check(BASE.exact.json_numbers(path)==json.loads(json.dumps(approved), parse_float=Decimal, parse_int=Decimal)
          and digest(path)==BASE.pin(pin), 'Plan quantity or bytes changed')
    return approved


def arm_witness(folder, due, end):
    """Project verified participant-independent witnesses into native integer ticks."""
    evidence=read(folder/'robot-witness.json')
    offset=schedule.tick(evidence['clock_offset'])
    events=schedule.read_rows(folder/'native/server/actor_events.jsonl')
    born=[row for row in events if row['event']=='actor_spawn']
    check(len(born)==len(evidence['receipts'])==len(due),'Unpaired job count')
    jobs=[]
    for i,(birth,hit,deadline) in enumerate(zip(born,evidence['receipts'],due,strict=True),1):
        check(birth['generation']==hit['generation']==i and birth['job_id']==hit['body']
              and birth['items']==hit['items'],'Changed delivery identity')
        start=schedule.tick(birth['global_time_s'])-offset
        export=schedule.tick(hit['physical_time_s'])
        check(0 <= start <= export < end and hit['observed_export']==(export+HZ-1)//HZ and
              hit['due']==(start+HZ-1)//HZ+75, 'Witness time disagrees with the 60 Hz clock')
        jobs.append(dict(generation=i, body=hit['body'], items=hit['items'], birth_tick=start,
                         export_tick=export, observed_due_s=hit['due'], observed_export_s=hit['observed_export'],
                         fixed_due_tick=deadline, lateness_ticks=export-deadline))
    return jobs


def from_witness(pair, experiment, clock):
    n, generation, end=workload(experiment)
    due=clock['fixed_due_ticks']
    check(len(due)==n and due[-1]<end,'Calendar coverage')
    left,right=[arm_witness(pair/arm,due,end) for arm in BASE.study.ARMS]
    check(all((a['body'],a['items'])==(b['body'],b['items']) for a,b in zip(left,right,strict=True)),
          'Different jobs in paired arms')
    ref,case=([j['export_tick'] for j in jobs] for jobs in (left,right))
    result=schedule.compare(due,ref,case,end)
    held=read(pair/'case/robot-witness.json')['event_window'] is not None
    return dict(end_tick=end,delay_generation=generation,
                reference=dict(jobs=left,deficit=result['ref_backlog']),
                case=dict(jobs=right,deficit=result['case_backlog']),
                new_misses=result['new_misses'],
                cleared_misses=[i for i,(a,b,t) in enumerate(zip(ref,case,due,strict=True),1) if b<=t<a],
                propagated_generations=[i for i,(a,b) in enumerate(zip(ref,case,strict=True),1)
                                        if held and i>generation and b-a>clock['tolerance_ticks']],
                output_deficit=schedule.backlog(ref,case,end),missing_at_last_due_delta=result['missing_at_plan_end'])


def seconds(row):
    last=row['last_clear_tick']
    return dict(area_package_seconds=row['area_package_ticks']/HZ,peak_packages=row['peak_packages'],
                end_packages=row['end_packages'],last_clear_s=None if last is None else last/HZ)


def explain(ledger, primary):
    ref,case=(ledger[k] for k in BASE.study.ARMS)
    jobs=[]
    for a,b in zip(ref['jobs'],case['jobs'],strict=True):
        move=b['export_tick']-a['export_tick']
        born=b['birth_tick']-a['birth_tick']
        jobs.append(dict(generation=b['generation'],body=b['body'],items=b['items'],
                         reference_export_s=a['export_tick']/HZ,case_export_s=b['export_tick']/HZ,
                         fixed_due_s=b['fixed_due_tick']/HZ,reference_lateness_s=a['lateness_ticks']/HZ,
                         case_lateness_s=b['lateness_ticks']/HZ,export_shift_s=move/HZ,birth_shift_s=born/HZ,
                         elapsed_service_shift_s=(move-born)/HZ,observed_case_due_s=b['observed_due_s'],
                         observed_case_export_s=b['observed_export_s']))
    late=lambda arm:[r['generation'] for r in arm['jobs'] if r['observed_export_s']>r['observed_due_s']]
    before,after=late(ref),late(case)
    check((len(before),len(after),len(after)-len(before))==
          (primary['reference'],primary['candidate'],primary['excess']), 'Birth-relative service mismatch')
    gained=[k for k in after if k not in before]
    return dict(status='verified',jobs=jobs,primary_new_misses=gained,fixed_new_misses=ledger['new_misses'],
                missed_only_under_fixed=[i for i in ledger['new_misses'] if i not in gained],
                cleared_misses=ledger['cleared_misses'],propagated_generations=ledger['propagated_generations'],
                calendar_reference=seconds(ref['deficit']),calendar_case=seconds(case['deficit']),
                output_gap_against_reference=seconds(ledger['output_deficit']),
                missing_at_last_due_delta=ledger['missing_at_last_due_delta'],
                extra_package_seconds=(case['deficit']['area_package_ticks']-ref['deficit']['area_package_ticks'])/HZ,
                native_ledger_sha256=identity(ledger),scope=SCOPE,**LIMITS)


def adjudicate(root, experiment, result, clock):
    if experiment['domain']=='water':
        check(clock is None, 'Water coverage has no package calendar')
        return None,None
    if result['status']!='verified':
        return dict(status='unavailable',reason='Incomplete or withheld native handoff',**LIMITS),None
    row,=result['cells']
    pair=root/'handoff/robot/study/base/pair'
    witness=from_witness(pair,experiment,clock)
    raw=calendar_review.inspect(pair,**{k:clock[k] for k in TICKS})
    BASE.same(witness,raw,'Independent calendar readback')
    return explain(raw,row['physical']),raw


def summarize(root, record, bridge_result, saved):
    protocol=read(root/'execution.json')
    check(protocol['version']==VERSION and protocol['sources']==sources() and
          bridge_result['plan_id']==record['study']['plan_id'] and
          bridge_result['scheduled']==record['scheduled'] and
          protocol['plan_sha256']==digest(root/'plan.json') and
          protocol['detector_sha256']==bridge_result['detector_sha256'] and
          protocol['normal_control'] is bridge_result['normal_control'] and
          protocol['source']==bridge_result['source'] and
          read(root/'study/execution.json')['recorded_manifest_sha256']==protocol['recorded_manifest_sha256'],
          'Study source, detector, acquisition or calendar changed')
    BASE.same(read(root/'study/plan.json'),record['study'],'Executed parent plan')
    analysis,ledger=adjudicate(root/'study',record['study'],bridge_result,record['calendar'])
    if ledger is not None:
        if saved:
            BASE.same(ledger,read(root/'calendar-ledger.json'),'Saved delivery ledger')
        else:
            put(root/'calendar-ledger.json',ledger)
    else:
        check(not (root/'calendar-ledger.json').exists(),'Unexpected calendar ledger')
    facts={k:bridge_result[k] for k in ('status','verified','domain','scheduled','completed','normal_control',
           'source','detector_sha256','cells','comparison_available','all_eligible','joins','sensitivity',
           'sensitivity_scope','parameter_contrasts','structural_contrasts')}
    return dict(facts,version=VERSION,plan_id=record['plan_id'],study_receipt_sha256=bridge_result['receipt_sha256'],
                calendar=analysis,calendar_policy=record['calendar'],**LIMITS)


def verify(output,receipt_sha256):
    root=Path(output).resolve(strict=True)
    seal=root/'receipt.json'
    pin=BASE.pin(receipt_sha256)
    check(digest(seal)==pin,'Scheduled receipt differs from the external pin')
    files=read(seal)
    BASE.same(files,inventory(root,'receipt.json'),'Schedule inventory')
    record=read_plan(root/'plan.json',files['plan.json'])
    result=bridge.verify(root/'study',files['study/receipt.json'])
    report=summarize(root,record,result,True)
    BASE.same(report,read(root/'results.json'),'Schedule report')
    check(digest(seal)==pin,'Changed receipt during review')
    return dict(report,receipt_sha256=pin)


@contextmanager
def scratch(root):
    """Keep the participant's ordinary temporary workspace writable and outside recorded evidence."""
    with tempfile.TemporaryDirectory(dir=root.parent,prefix='.study-scratch-') as tmp:
        previous=tempfile.tempdir
        prior={k:os.environ.get(k) for k in ('TEMP','TMP','TMPDIR')}
        try:
            tempfile.tempdir=tmp
            os.environ.update({k:tmp for k in prior})
            with tempfile.TemporaryDirectory(prefix='check-') as probe:
                with (Path(probe)/'test').open('xb') as f:
                    f.write(b'probe')
            yield
        finally:
            tempfile.tempdir=previous
            for k, v in prior.items():
                if v is None:
                    os.environ.pop(k,None)
                else:
                    os.environ[k]=v


def evaluate(record, detector, output, *, normal=False, recorded=None, recorded_sha256=None,
             live_robot=False, portable=False):
    rec=approve(record)
    root=Path(output).resolve()
    detector=Path(detector).resolve(strict=True)
    check(detector.suffix=='.py' and detector.is_file(),'Only a trusted local Python detector is supported')
    robot=rec['domain']=='robot'
    check(type(normal) is type(live_robot) is bool,'Expected Boolean run flags')
    check((recorded is None)==(recorded_sha256 is None),'Provide both the recording and its external pin')
    check(robot==bool(recorded is not None or live_robot) and not (recorded and live_robot),
          'Choose one robot acquisition mode for a handoff only')
    check(not (portable and live_robot),'Live robot acquisition requires the full checkout')
    if recorded is not None:
        recorded=Path(recorded).resolve(strict=True)
        recorded_sha256=BASE.pin(recorded_sha256)
        check(not root.is_relative_to(recorded) and digest(recorded/'manifest.json')==recorded_sha256,
              'Original recording pin or destination invalid')
        for candidate in rec['study']['parent']['intake']['plan']['candidates']:
            check(BASE.study.archive_identity(recorded,candidate,normal)==recorded_sha256,'Wrong recording')
    root.mkdir(parents=True,exist_ok=False)
    put(root/'plan.json',rec)
    try:
        protocol=dict(version=VERSION,source=(BASE.REPLAY if recorded else BASE.LIVE) if robot else BASE.WATER,
                      recorded_manifest_sha256=recorded_sha256,normal_control=normal,detector_sha256=digest(detector),
                      sources=sources(),plan_sha256=digest(root/'plan.json'))
        put(root/'execution.json',protocol)
        with scratch(root):
            result=bridge.evaluate(rec['study'],detector,root/'study',normal=normal,recorded=recorded,
                                   recorded_sha256=recorded_sha256,live_robot=live_robot,portable=portable)
        if 'receipt_sha256' not in result:
            raise ValueError('Incomplete study. Inspect the retained study/failure.json.')
        check(digest(detector)==protocol['detector_sha256'],'Changed detector')
        report=summarize(root,rec,result,False)
        put(root/'results.json',report)
        put(root/'receipt.json',inventory(root,'receipt.json'))
        return dict(report,receipt_sha256=digest(root/'receipt.json'))
    except Exception as exc:
        error=dict(BASE.failure(exc),scheduled=rec['scheduled'],verified=False,admitted=False)
        put(root/'failure.json',error)
        return error


def diagnose(root, receipt_sha256, **options):
    """Apply an explicitly retrospective calendar to existing verified bridge artifacts."""
    result=bridge.verify(root,receipt_sha256)
    check(result['domain']=='robot','Retrospective calendar requires a robot handoff')
    experiment=read(root/'plan.json')
    # The previous executable profile is immutable. No new resolution of its author text.
    resolved=calendar_brief.resolve('Robot handoff.', **options)
    if resolved['status']!='ready':
        return dict(resolved,**LIMITS)
    clock=policy(resolved,experiment)
    diagnostics,ledger=adjudicate(root,experiment,result,clock)
    return dict(version=VERSION,status=result['status'],source=result['source'],analysis='retrospective',
                native_acquisitions=0,detector_executions=0,study_receipt_sha256=result['receipt_sha256'],
                calendar=diagnostics,calendar_policy=clock,ledger=ledger,**LIMITS)


def parser(portable):
    cli=BASE.parser(portable)
    cli.description=__doc__
    commands=cli._subparsers._group_actions[0]
    history=commands.add_parser('diagnose',allow_abbrev=False,
                                help='Review a previous bridge v1.1 robot receipt without rerunning it')
    history.add_argument('study',type=Path)
    history.add_argument('--receipt-sha256',required=True)
    for cmd in ('plan','evaluate','diagnose'):
        sub=commands.choices[cmd]
        if cmd!='diagnose':
            sub.add_argument('--reserve-join', choices=[*bridge.JOINS,'both'])
        for name in CALENDAR:
            sub.add_argument('--'+name.replace('_','-'),type=BASE.decimal_option,
                             help='Robot diagnostic calendar, exact seconds at 60 Hz')
    return cli


def command(argv,portable):
    args=parser(portable).parse_args(argv)
    if args.cmd in ('example','doctor'):
        result=BASE.command(args,portable)
        if args.cmd=='doctor':
            result.update(version=VERSION,source_files=len(sources()),reserve_choices=list(bridge.JOINS),
                          calendar_hz=HZ,calendar_modes=['predeclared','retrospective'])
        return result
    if args.cmd=='verify':
        return verify(args.study,args.receipt_sha256)
    keys=(*BASE.intake.FIELDS,'reserve_join',*CALENDAR)
    options={k:v for k,v in vars(args).items() if k in keys and v is not None}
    if args.cmd=='diagnose':
        return diagnose(args.study,args.receipt_sha256,**options)
    if getattr(args,'plan',None) is not None:
        check(not options and args.plan_sha256,'Pass the reviewed plan hash and no overrides')
        record=read_plan(args.plan,args.plan_sha256)
    else:
        check(getattr(args,'plan_sha256',None) is None,'Expected --plan')
        if args.brief_file is not None:
            options['brief']=args.brief_file.read_text(encoding='utf-8-sig')
        record=plan(options)
    if args.cmd=='plan':
        put(args.output,record)
        if record['status']=='ready':
            return dict(domain=record['domain'],version=VERSION,status='ready',scheduled=record['scheduled'],
                        plan_sha256=digest(args.output),plan_id=record['plan_id'],calendar=record['calendar'],
                        joins=record['study']['joins'],**LIMITS)
    if record['status']!='ready':
        return record
    return evaluate(record,args.detector,args.output,recorded=args.recorded_pair,
                    recorded_sha256=args.recorded_sha256,live_robot=getattr(args,'live_robot',False),
                    portable=portable,normal=args.normal_control)


def main(argv=None,*,portable=False):
    try:
        result=command(argv,portable)
        code={'needs_input':3,'unsupported':4,'incomplete':5,'withheld':5}.get(result.get('status'),0)
    except Exception as exc:
        result=dict(status='invalid',error=type(exc).__name__,detail=str(exc),**LIMITS)
        code=2
    print(json.dumps(result,allow_nan=False))
    return code


if __name__=='__main__':
    raise SystemExit(main())
