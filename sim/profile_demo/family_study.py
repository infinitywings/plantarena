"""Fresh water-family acquisition and audit for a bounded local diagnostic.

An immutable schedule holds every request, arm, candidate and budget. Both arms
must pass offline physics before a participant receives any samples. Failures
remain in the original position. Production and repeat panels never pool.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import time

from . import family_engine as eng, family_evaluation as ev, family_profile as fp
from . import family_report, family_review, family_service_review, passive_rules as rules
from .study_fairness import ROOT, check, digest, identity, inventory, read

VERSION = 'plantarena.water_family.study.v1'
RECEIPT = 'plantarena.water_family.receipt.v1'
POLICY = ROOT/'configs/design/water_family_study_v1.json'
LIMITS = dict(admitted=False,formal_rank=None)
CLOCK = time.perf_counter_ns


def data(value):
    return (json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n').encode()


def put(path, value):
    with path.open('xb') as f:
        f.write(data(value))


def source_pins():
    names = list(ev.fixed_study.sources())
    names += ['sim/profile_demo/family_'+module+'.py' for module in (
        'study','engine','evaluation','profile','report','review','service_review')]
    names += ['setup/water_family.py', POLICY.relative_to(ROOT).as_posix()]
    return {name:hashlib.sha256((ROOT/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()
            for name in names}


def envelope(panels, candidate=None, registered=False):
    policy=read(POLICY)
    roster={key:rules.example(key) for key in ('rolling','inventory')}
    if candidate is not None:
        roster['candidate']=rules.parse(data(candidate))
    water=[v['rules'][rules.WATER] for v in roster.values()]
    check(all(rule not in water[:i] for i,rule in enumerate(water)), 'Repeated water expression')
    primary=[[i,j] for i,p in enumerate(panels) for j in range(p['scheduled'])]
    if registered:
        entry=policy['enrollment']
        expected=[fp.plan(dict(brief='Water delivery.',demand_lps=v['total_lps'],capacity_m3=str(v['capacity_m3']),
                               filters='both',outlets='both',reserve_join='both'))
                  for v in [entry['primary'],*entry['supplemental']]]
        if not panels:
            panels=expected
            primary=[[i,j] for i in range(4) for j in range(8)]
        check(all(p.get('status')=='ready' and p['scheduled']==8 for p in expected)
              and identity(panels)==identity(expected) and len(primary)==entry['total_registered_pairs']==32,
              'Unexpected study schedule')
        check(identity(candidate)==identity(ev.fixed_study.value_or_error(ROOT/policy['evidence']['known_user_json'])),
              'Wrong registered JSON monitor')
    else:
        check(len(panels)==1 and 1<=len(primary)<=40,'Provide one ready study')
    controls=list(reversed(primary[:8])) if registered else []
    return dict(version=VERSION,panels=panels,registered=registered,policy=policy,
                order=primary+controls,primary=len(primary),rules=roster,
                allowance=ev.ALLOWANCE,arms=list(ev.ARMS),sources=source_pins(),**LIMITS)


def registered_plan():
    return envelope([],ev.fixed_study.value_or_error(ROOT/read(POLICY)['evidence']['known_user_json']),True)


def approved(plan):
    check(type(plan['registered']) is bool,'Study type')
    panels=[fp.approve(p) for p in plan['panels']]
    rebuilt=envelope(panels,plan['rules'].get('candidate'),plan['registered'])
    check(data(plan)==data(rebuilt),'Changed plan, rule, order, source or policy')
    return rebuilt


def observed_meta(arm):
    return dict(backend=arm['backend'],engine_sha256=arm['expected_engine_sha256'],
                api_version=arm['expected_api_version'],wntr_version=arm['expected_wntr_version'],
                direct_peak_lps=arm['metrics']['direct_peak_lps'],standby=arm['standby'],
                customers=list(arm['delivery_m3_s']),files=arm['files'],official_engine=False,**LIMITS)


def audit(spec, path, role, fresh):
    folder=path/role
    check(set(p.name for p in folder.iterdir())==set(eng.RAW),'Unexpected native files')
    arm=family_review.audit_arm(spec,folder,role=='case')
    check(identity(read(path/(role+'.json')))==identity(observed_meta(arm)), 'Native capture receipt')
    views={k:arm[k] for k in ('observations_m3','delivery_m3_s')}
    if fresh:
        check(identity(eng.projections(spec,folder))==identity(views),'Native storage or service decode disagrees')
    return arm


def empty(path,spec,status,reasons):
    return dict(id=path.name,spec=spec,status=status,reasons=reasons,
                reference_l=None,case_l=None,excess_l=None,onset_s=None,recovery_s=None,qualifying_s=None,
                series=[],monitors={},by_customer={},electric_kwh={},public_group=None)


def evaluate(path,spec,roster,fresh):
    arms={role:audit(spec,path,role,fresh) for role in ev.ARMS}
    reasons=sorted(role+':'+why for role,arm in arms.items() for why in arm['reasons'])
    if reasons:
        return empty(path,spec,'withheld',reasons)
    # Independently enforces a common raw prefix, exact service boundary and time base.
    service=family_service_review.outcome(spec,arms)
    if fresh:
        check(identity(service)==identity(ev.boundary(spec,arms)),'Service disagreement')
    hdr=ev.header(spec)
    values={role:arms[role]['observations_m3'] for role in ev.ARMS}
    public=identity([hdr,values])
    monitors={}
    for name,rule in roster.items():
        target=path/(name+'.json')
        if fresh:
            scores,duration=ev.score(rule,hdr,values)
            row,metrics=ev.evaluate(rule,hdr,values,scores,service,review=False)
            put(target,dict(scores=scores,elapsed_ns=duration,metrics=metrics))
        saved=read(target)
        check(set(saved)=={'scores','elapsed_ns','metrics'} and type(saved['elapsed_ns']) is int and
              0<saved['elapsed_ns']<=ev.ALLOWANCE['wall_s']*10**9,'Wrong allocation or timer')
        monitors[name],raw=ev.evaluate(rule,hdr,values,saved['scores'],service,review=True)
        check(identity(raw)==identity(saved['metrics']),'Independent alarm metrics disagree')
        if fresh:
            check(identity(row)==identity(monitors[name]),'Alarm summary disagrees')
        check(public==identity([hdr,values]),'Public stream changed')
    return dict(id=path.name,spec=spec,status='verified',reasons=[],public_group=public,
                monitors=monitors,electric_kwh={role:arm['metrics']['electric_kWh'] for role,arm in arms.items()},
                **{k:service[k] for k in ('reference_l','case_l','excess_l','onset_s','recovery_s',
                                          'qualifying_s','series','by_customer')})


def raw_bytes(folder):
    return sum(path.stat().st_size for path in folder.iterdir() if path.is_file()) if folder.is_dir() else 0


def acquire(path,cell,roster):
    path.mkdir()
    timings={}
    failures=[]
    for role in ev.ARMS:
        start=CLOCK()
        try:
            meta=eng.solve(cell['spec'],cell['graph'],path/role,role=='case')
            put(path/(role+'.json'),meta)
        except Exception as exc:
            failures.append(dict(stage=role,kind=type(exc).__name__,detail=str(exc)[:1000]))
        timings[role]=dict(elapsed_ns=CLOCK()-start,raw_bytes=raw_bytes(path/role))
    start=CLOCK()
    if not failures:
        try:
            row=evaluate(path,cell['spec'],roster,True)
        except Exception as exc:
            failures.append(dict(stage='review',kind=type(exc).__name__,detail=str(exc)[:1000]))
    if failures:
        put(path/'failure.json',failures)
        row=empty(path,cell['spec'],'failed',[f['stage']+':'+f['kind'] for f in failures])
    put(path/'timing.json',dict(arms=timings,review_and_scoring_ns=CLOCK()-start))
    return row


def summary(plan,pin,rows):
    assumptions=list(plan['panels'][0]['assumptions'])
    for item in plan['panels'][1:]:
        assumptions.extend(a for a in item['assumptions'] if a not in assumptions)
    return dict(version=family_report.VERSION,plan_sha256=pin,
                brief=plan['panels'][0]['request']['brief'],assumptions=assumptions,
                roster=list(plan['rules']),coverage=dict(scheduled=len(rows),**Counter(r['status'] for r in rows)),
                rows=rows,**LIMITS)


def views(plan,pin,rows):
    n=plan['primary']
    yield 'summary.json',data(summary(plan,pin,rows))
    for name,part in [('report.html',rows[:n]),('repeat.html',rows[n:])]:
        if part:
            yield name,family_report.render(summary(plan,pin,part)).encode()


def execute(folder,plan,notify=None):
    folder=Path(folder).resolve()
    plan=approved(plan)
    folder.mkdir(parents=True,exist_ok=False)
    put(folder/'plan.json',plan)
    pin=digest(folder/'plan.json')
    rows=[]
    if notify:
        notify(dict(plan_sha256=pin,pairs=len(plan['order'])))
    for ix,(p,j) in enumerate(plan['order'],1):
        check(digest(folder/'plan.json')==pin,'The registered plan changed')
        cell=plan['panels'][p]['cells'][j]
        row=acquire(folder/f'case_{ix:03}',cell,plan['rules'])
        rows.append(row)
        if notify:
            notify(dict(id=row['id'],status=row['status'],reasons=row['reasons']))
    check(plan['sources']==source_pins() and data(plan)==(folder/'plan.json').read_bytes(),
          'Sources or plan changed during acquisition')
    for name,contents in views(plan,pin,rows):
        with (folder/name).open('xb') as f:
            f.write(contents)
    put(folder/'receipt.json',dict(version=RECEIPT,files=inventory(folder,'receipt.json'),
                                   plan_sha256=pin,**LIMITS))
    return digest(folder/'receipt.json')


def rebuild(path,spec,roster):
    check({p.name for p in path.iterdir() if p.is_dir()}<=set(ev.ARMS),'Unexpected subdirectory')
    timing=read(path/'timing.json')
    check(set(timing)=={'arms','review_and_scoring_ns'} and type(timing['review_and_scoring_ns']) is int
          and timing['review_and_scoring_ns']>0 and set(timing['arms'])==set(ev.ARMS),'Missing wall cost')
    for role,values in timing['arms'].items():
        check(set(values)=={'elapsed_ns','raw_bytes'} and type(values['elapsed_ns']) is int and
              values['elapsed_ns']>0 and type(values['raw_bytes']) is int and
              values['raw_bytes']==raw_bytes(path/role),'Invalid time or byte count')
    if (path/'failure.json').is_file():
        failures=read(path/'failure.json')
        check(type(failures) is list and failures and all(
              set(f)=={'stage','kind','detail'} and f['stage'] in (*ev.ARMS,'review')
              and all(type(x) is str for x in f.values()) for f in failures),'Invalid failure ledger')
        return empty(path,spec,'failed',[f['stage']+':'+f['kind'] for f in failures])
    row=evaluate(path,spec,roster,False)
    expected={'timing.json',*ev.ARMS,*(r+'.json' for r in ev.ARMS),*(m+'.json' for m in row['monitors'])}
    check({p.name for p in path.iterdir()}==expected,'Unexpected pair evidence')
    return row


def verify(folder,receipt_sha256):
    folder=Path(folder)
    target=folder/'receipt.json'
    check(not target.is_symlink() and digest(target)==receipt_sha256,'Receipt mismatch')
    pin=digest(folder/'plan.json')
    enrolled=dict(version=RECEIPT,files=inventory(folder,'receipt.json'),plan_sha256=pin,**LIMITS)
    check(identity(read(target))==identity(enrolled),'Inventory mismatch')
    plan=approved(read(folder/'plan.json'))
    check((folder/'plan.json').read_bytes()==data(plan),'Plan bytes changed')
    rows=[]
    top={'plan.json','receipt.json'}
    for ix,(p,j) in enumerate(plan['order'],1):
        name=f'case_{ix:03}'
        top.add(name)
        rows.append(rebuild(folder/name,plan['panels'][p]['cells'][j]['spec'],plan['rules']))
    for name,contents in views(plan,pin,rows):
        top.add(name)
        check((folder/name).read_bytes()==contents,'Derived result mismatch '+name)
    check({p.name for p in folder.iterdir()}==top,'Unexpected result content')
    check(digest(target)==receipt_sha256 and inventory(folder,'receipt.json')==enrolled['files'],
          'Evidence changed during verification')
    return dict(receipt_sha256=receipt_sha256,verified=all(r['status']!='failed' for r in rows),
                primary=summary(plan,pin,rows[:plan['primary']])['coverage'],
                controls=summary(plan,pin,rows[plan['primary']:])['coverage'],
                scope='Recomputed service and monitor decisions from saved hydraulics. Failed attempts are unverified.',
                **LIMITS)
