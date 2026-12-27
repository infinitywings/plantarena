"""Bounded elevated-delivery acquisition and independent offline evidence verification.

The enrollment is written before any solve. The hydraulic reviewer must
agree with native-derived releases before exposure. Repeated controls are
checked separately. Failed records are retained and never counted as valid.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import time

from . import gravity_review, gravity_service, gravity_report, family_portable, passive_readback
from .study_fairness import ROOT, SCORING, check, digest, read, inventory, identity
from .guided_handoff import put, same

VERSION='plantarena.gravity.study.v1'
SEAL='plantarena.gravity.receipt.v1'
LINEAGE='water.elevated_delivery@0.1.0'
DESIGN=ROOT/'configs/design/elevated_delivery_v1.json'
DESIGN_PIN='658752d9da9cb591697f201380b27847439618ce7ce36a4fe4ead2dd58cd4699'
GUEST=ROOT/'docs/evidence/plantarena-guided-20261222/first-use/detector.json'
ROLES=('reference','case')
PORT='instrument.reported'
BASES=['rolling','inventory']
NULLS=['always','quiet']
BUDGET=dict(episodes=2,sim_ticks=7200,scored=7080,wall_s=300,model_calls=0,feedback='none')
LIMITS=dict(admitted=False,formal_rank=None,held_out=False,field_validated=False)
now=time.perf_counter_ns


def pins():
    from . import family_study
    paths=['sim/profile_demo/'+name+'.py' for name in ('gravity_engine','gravity_service','gravity_review',
           'gravity_profile','gravity_report','gravity_study','family_portable','guided_handoff','calendar_review',
           'boundary_worker','boundary_policy','boundary_exam','boundary_replay','boundary_sources')]
    paths+=['setup/service_study.py',DESIGN.relative_to(ROOT).as_posix()]
    return {**family_study.source_pins(),**{k:hashlib.sha256((ROOT/k).read_bytes().replace(b'\r\n',b'\n')).hexdigest()
                                        for k in paths}}


def make(request=None,candidate=None,*,registered=False):
    from . import gravity_profile as profile, gravity_engine, passive_rules, fixed_study
    check(type(registered) is bool,'Expected a registration mode')
    if registered:
        check(request is None and candidate is None,'Predefined study uses only its own controls')
        check(hashlib.sha256(DESIGN.read_bytes().replace(b'\r\n',b'\n')).hexdigest()==DESIGN_PIN,
              'Changed experimental design')
        design=read(DESIGN)
        check(digest(GUEST)==design['candidate_sha256'],'Unexpected detector source')
        candidate=fixed_study.value_or_error(GUEST)
        requests=[dict(brief='Monitor water delivery from an elevated tank.',demand_lps=rate,
                       capacity_m3=cap,layout=layout,outlets=count)
                  for rate,cap in design['panels'] for layout,count in [('direct',1),('both',2)]]
    else:
        requests=[request]
    roster={k:passive_rules.example(k) for k in BASES}
    if candidate is not None:
        roster['candidate']=passive_rules.parse(json.dumps(candidate,allow_nan=False,separators=(',',':')).encode())
    roster.update({k:passive_rules.example(k) for k in NULLS})
    branches=[v['rules'][passive_rules.WATER] for v in roster.values()]
    check(all(rule not in branches[:i] for i,rule in enumerate(branches)),'Repeated water expression')
    panels=[]
    for r in requests:
        panel=profile.plan(r)
        check(panel['status']=='ready',panel.get('question') or 'Specify water delivery from elevated storage')
        for item in panel['cells']:
            gravity_engine.structure(item['spec'],item['graph'])
            contract(item)
        panels.append(panel)
    primary=[[i,j] for i,p in enumerate(panels) for j in range(len(p['cells']))]
    check(len(primary)==len({identity(panels[i]['cells'][j]['spec']) for i,j in primary}),
          'Repeated primary configuration')
    order=primary+list(reversed(primary[:3])) if registered else primary
    return dict(version=VERSION,registered=registered,design_sha256=DESIGN_PIN if registered else None,
                panels=panels,primary=len(primary),order=order,rules=roster,arms=list(ROLES),
                allowance=BUDGET,sources=pins(),**LIMITS)


def approve(plan):
    if plan['registered']:
        expected=make(registered=True)
    else:
        expected=make(plan['panels'][0]['request'],plan['rules'].get('candidate'))
    same(plan,expected,'original selection, sources, roles, rules or physical models')
    return expected


def contract(item):
    """Check the graph and public/private wiring without loading any generator."""
    spec=item['spec']
    layout=gravity_review.Layout(spec)
    graph=item['graph']
    profile=item['profile']
    obj=profile['objects']
    bed=obj['testbed']
    check(profile['uses']=={k:v['id'] for k,v in obj.items()} and
          bed['id']==obj['scenario']['testbed']==obj['threat']['testbed'] and
          graph['lineage_root']==bed['lineage_root']==LINEAGE and
          obj['manifest']['backend']==graph['backend']==gravity_review.BACKEND and
          obj['manifest']['qualification']=='illustrative','Incorrect gravity assignment')
    check(obj['scenario']['end_tick']==3600 and obj['scenario']['warmup_ticks']==60 and
          obj['scenario']['cases']==['water.normal@0.2.1','water.scheduled_standby_test@0.2.1'] and
          obj['scenario']['reference_case']==obj['scenario']['cases'][0] and bed['tick_ns']==10**9,
          'Wrong service horizon')
    check(obj['threat']['actor']=='external_observer' and obj['threat']['feedback']=='none' and
          obj['threat']['allowed_cases']==obj['scenario']['cases'][1:] and
          obj['threat']['knowledge']==['water.public_inventory@0.2.1'] and
          obj['threat']['observation_ports']==obj['defense']['input_ports']==[PORT] and
          obj['defense']['threshold']==.5 and not obj['defense']['response_ports'] and
          obj['defense']['reset']=='per_episode' and obj['defense']['mode']=='causal' and
          [v['id'] for v in bed['ports'] if v['classification']=='released']==[PORT],'Unexpected sensor grant')
    same(obj['protocol']['budget'],dict(episodes=2,sim_ticks=7200,wall_s=300,model_calls=0,
                                       scope='per_submission_all_arms'),'pair budget')
    same(obj['protocol']['scoring'],SCORING,'alarm rules')
    same(obj['protocol']['observation'],dict(clock='sample',deadline_ticks=0,age_limit_ticks=1,
         snapshot='as_of_opportunity'),'observation boundary')
    same(graph['solver'],dict(duration_s=3600,step_s=1,report_s=1,rule_s=1,model='PDD',
         required_pressure=dict(value=8.,unit='m'),minimum_pressure=dict(value=0.,unit='m'),
         pressure_exponent=dict(value=.5,unit='1'),accuracy=.0001,inp_units='LPS'),'pressure-driven delivery')
    same(obj['protocol']['accounting'],dict(grid_ticks=10,alignment='warmup',
         method='positive_part_after_bin_mean',increment_threshold=.0001),'service accounting')
    same(graph['public'],dict(node='BUFFER',observable='stored_volume',unit='m3',period_s=1),'sensor')
    same(graph['control'],dict(sensor='BUFFER',scheduled_link='PUMP',case_off_s=[360,1800],
                              admissible_level_m=[.15,3.9]),'schedule')
    check(graph['judge']['nodes']==list(layout.customers) and graph['judge']['unit']=='m3/s'
          and graph['judge']['bin_s']==10,'Delivery boundary')
    expected={('source.out','drive.in'),('drive.out','stage.in'),('stage.out','receiver.in'),
              ('control.requested','drive.enable'),('receiver.state','instrument.sample')}
    if layout.trunk:
        expected.add(('receiver.out','header.in'))
    port='header' if layout.trunk else 'receiver'
    for name in layout.customers:
        suffix=name.removeprefix('CUSTOMER')
        customer=name.lower()
        expected.update([(port+'.out'+suffix,customer+'.in'),(customer+'.demand','observer.demand'+suffix),
                         (customer+'.delivery','observer.delivery'+suffix)])
    edges=bed['edges']
    check({(v['from'],v['to']) for v in edges}==expected and len(edges)==len(expected)
          and all(e['delay_ticks']==0 for e in edges),'Wrong material or observation path')
    equipment={v['id']:v for v in bed['components']}
    check(len(equipment)==len(bed['components']) and set(equipment)==
          {port.split('.')[0] for edge in expected for port in edge},'Wrong equipment')
    check([v['id'] for v in graph['nodes']]==list(layout.coordinates),'Wrong native node order')
    by_name={v['id']:v['parameters'] for v in graph['nodes']}
    links={v['id']:v for v in graph['links']}
    check(len(links)==len(graph['links']) and set(links)==set(layout.links),'Wrong native links')
    for key,(i,j) in zip(layout.links,layout.incidence,strict=True):
        v=links[key]
        check(v['from']==layout.nodes[i] and v['to']==layout.nodes[j] and v['unit']=='m3/s','Wrong incidence')
    tank=by_name['BUFFER']
    check(tank['capacity']==dict(value=spec['capacity_m3'],unit='m3') and
          tank['elevation']==dict(value=6.,unit='m') and tank['initial_fraction']==dict(value=.75,unit='1')
          and tank['min_level']==dict(value=0.,unit='m') and tank['max_level']==dict(value=4.,unit='m'),
          'Tank definition')
    same(equipment['receiver']['parameters'],tank,'storage component')
    same(by_name['SOURCE'],dict(head=dict(value=0.,unit='m')),'source head')
    same(by_name['PUMP_OUT'],dict(elevation=dict(value=0.,unit='m')),'pump outlet')
    if layout.trunk:
        same(by_name['HEADER'],by_name['PUMP_OUT'],'shared node elevation')
    curve=[dict(flow=dict(value=q,unit='m3/s'),head=dict(value=h,unit='m'))
           for q,h in [(0.,11.3),(.004,9.4),(.009,3.)]]
    same(links['PUMP']['parameters'],dict(curve=curve),'pump performance')
    for key in layout.links[:-1]:
        length,diameter,loss={'FILTER':(15.,.12,3.),'TRUNK':(45.,.09,0.)}.get(key,(12.,.12,0.))
        params=dict(length=dict(value=length,unit='m'),diameter=dict(value=diameter,unit='m'),
                    minor_loss=dict(value=loss,unit='1'),roughness=dict(value=120,unit='1'))
        same(links[key]['parameters'],params,'pipe dimensions')
        if key in ('FILTER','TRUNK'):
            same(equipment['stage' if key=='FILTER' else 'header']['parameters'],params,'profile resistance')
        else:
            tag='CUSTOMER'+key.removeprefix('OUTLET')
            same(equipment[tag.lower()]['parameters'],dict(by_name[tag],**params),'service connection')
    for name in layout.customers:
        q=float(Decimal(spec['demand_lps'])/(1000*spec['outlets']))
        check(by_name[name]['demand']==dict(value=q,unit='m3/s') and
              equipment[name.lower()]['parameters']['demand']==by_name[name]['demand'],'Customer demand')
    return dict(abi='plantarena.passive.v1',port=PORT,sample_period_s=1,semantic='stored_volume',
                unit='m3',scale=spec['capacity_m3'])


def check_plan(plan):
    check(plan['version']==VERSION and type(plan['registered']) is bool and
          all(plan[k] is v for k,v in LIMITS.items()) and plan['arms']==list(ROLES),'Unapproved scope')
    same(plan['allowance'],BUDGET,'pair exposures')
    check(list(plan['rules']) in (BASES+NULLS,BASES+['candidate']+NULLS),'Monitor order')
    for key,value in plan['rules'].items():
        passive_readback._rules(value)
    from . import passive_rules
    for tag in BASES+NULLS:
        same(plan['rules'][tag],passive_rules.example(tag),'built-in control')
    panels=plan['panels']
    primary=[[i,j] for i,p in enumerate(panels) for j in range(len(p['cells']))]
    check(plan['primary']==len(primary) and 1<=len(primary)<=24,'Missing primary cells')
    for p in panels:
        check(p['status']=='ready' and p['scheduled']==len(p['cells']),'Incomplete panel')
        same(p['plan_id'],identity({k:v for k,v in p.items() if k!='plan_id'}),'plan identity')
        for item in p['cells']:
            contract(item)
    if plan['registered']:
        check(len(primary)==24 and plan['design_sha256']==DESIGN_PIN,'Changed registered control')
        check(hashlib.sha256(DESIGN.read_bytes().replace(b'\r\n',b'\n')).hexdigest()==DESIGN_PIN,
              'Wrong registration file')
        design=read(DESIGN)
        expected=[dict(demand_lps=rate,capacity_m3=float(cap),outlets=n,layout=k,split='equal')
                  for rate,cap in design['panels'] for k,n in [('direct',1),('direct',2),('trunk',2)]]
        same([panels[i]['cells'][j]['spec'] for i,j in primary],expected,'registered hydraulic settings')
        same(plan['rules']['candidate'],read(GUEST),'prior participant')
        check(digest(GUEST)==design['candidate_sha256'],'Prior participant digest')
        same(plan['order'],primary+primary[:3][::-1],'reversed controls')
    else:
        check(len(panels)==1 and plan['design_sha256'] is None,'Wrong exploratory plan')
        same(plan['order'],primary,'exploratory schedule')


def raw_arm(path,spec,role,acquiring):
    folder=path/role
    check({p.name for p in folder.iterdir()}==set(gravity_review.FILES),'Unexpected hydraulic content')
    arm=gravity_review.audit_arm(spec,folder,role=='case')
    m=arm['metrics']
    expected=dict(backend=arm['backend'],engine_sha256=arm['expected_engine_sha256'],
                  api_version=arm['expected_api_version'],wntr_version=arm['expected_wntr_version'],
                  direct_peak_lps=m['direct_peak_lps'],standby=role=='case',
                  customers=list(arm['delivery_m3_s']),files=arm['files'],official_engine=False,
                  admitted=False,formal_rank=None)
    same(read(path/(role+'.json')),expected,'native acquisition')
    if acquiring:
        from . import gravity_engine as producer
        same(producer.projections(spec,folder),{k:arm[k] for k in ('observations_m3','delivery_m3_s')},
             'decoded public and private streams')
    return arm


def empty(folder,spec,status,reasons):
    return dict(id=folder.name,spec=spec,status=status,reasons=reasons,monitors={},series=[],public_group=None,
                reference_l=None,case_l=None,excess_l=None,onset_s=None,recovery_s=None,qualifying_s=None,
                electric_kwh={},by_customer={})


def evaluate(folder,item,roster,acquiring):
    from . import boundary_worker as worker
    spec=item['spec']
    header=contract(item)
    arms={role:raw_arm(folder,spec,role,acquiring) for role in ROLES}
    summary={k:v['metrics'] for k,v in arms.items()}
    if acquiring:
        put(folder/'physics.json',summary)
    same(read(folder/'physics.json'),summary,'independent metrics')
    veto=[role+':'+why for role in ROLES for why in arms[role]['reasons']]
    if veto:
        return empty(folder,spec,'withheld',veto)
    service=gravity_service.outcome(spec,arms)
    if acquiring:
        from . import family_evaluation as producer
        same(producer.boundary(spec,arms),service,'independent customer boundary')
    values={k:v['observations_m3'] for k,v in arms.items()}
    group=identity([header,values])
    results={}
    reservation=dict(public_group=group,participants={k:identity(v) for k,v in roster.items()},
                     per_participant=BUDGET)
    if acquiring:
        from . import boundary_exam
        boundary_exam.write(folder/'reservation.json',reservation,True)
    same(read(folder/'reservation.json'),reservation,'changed budget')
    for name,rule in roster.items():
        record=folder/(name+'.json')
        if acquiring:
            scores,elapsed,wire=worker.evaluate(rule,header,values,BUDGET['wall_s'])
            row,metrics=producer.evaluate(rule,header,values,scores,service,review=False)
            put(record,dict(scores=scores,elapsed_ns=elapsed,wire=wire,metrics=metrics))
        saved=read(record)
        check(set(saved)=={'scores','elapsed_ns','wire','metrics'},'Wrong worker record')
        same(saved.pop('wire'),worker.expected(rule,header,values,saved['scores']),'worker transcript')
        result=family_portable._monitor(saved,rule,header,values,service)
        if acquiring:
            same(row,result,'alarm review')
        check(group==identity([header,values]),'Different participant readings')
        check(name not in NULLS or not (result['timely'] and result['eligible']),'Unjustified constant reward')
        results[name]=result
    return dict(id=folder.name,spec=spec,status='verified',reasons=[],monitors=results,public_group=group,
                electric_kwh={k:v['metrics']['electric_kWh'] for k,v in arms.items()},
                **{k:service[k] for k in ('reference_l','case_l','excess_l','onset_s','recovery_s','qualifying_s',
                                          'series','by_customer')})


def capture(folder,item,roster):
    from . import gravity_engine
    folder.mkdir()
    elapsed={}
    failures=[]
    for role in ROLES:
        start=now()
        try:
            receipt=gravity_engine.solve(item['spec'],item['graph'],folder/role,role=='case')
            put(folder/(role+'.json'),receipt)
        except Exception as exc:
            failures.append(dict(stage=role,error=type(exc).__name__,message=str(exc)[:500]))
        elapsed[role]=now()-start
    start=now()
    if not failures:
        try:
            row=evaluate(folder,item,roster,True)
        except Exception as exc:
            failures.append(dict(stage='review',error=type(exc).__name__,message=str(exc)[:500]))
    if failures:
        put(folder/'failure.json',failures)
        row=empty(folder,item['spec'],'failed',[v['stage']+':'+v['error'] for v in failures])
    elapsed['review_and_scoring']=now()-start
    put(folder/'timing.json',elapsed)
    return row


def reconstruction(folder,item,roster):
    time_record=read(folder/'timing.json')
    check(set(time_record)=={*ROLES,'review_and_scoring'} and
          all(type(t) is int and t>0 for t in time_record.values()),'Invalid host timing record')
    if (folder/'failure.json').exists():
        failure=read(folder/'failure.json')
        check(type(failure) is list and failure and all(set(x)=={'stage','error','message'} and
              x['stage'] in (*ROLES,'review') and all(type(s) is str for s in x.values()) for x in failure),
              'Malformed failure record')
        return empty(folder,item['spec'],'failed',[v['stage']+':'+v['error'] for v in failure])
    row=evaluate(folder,item,roster,False)
    names={'physics.json','timing.json',*ROLES,*(r+'.json' for r in ROLES)}
    if row['status']=='verified':
        names.update(['reservation.json',*(k+'.json' for k in roster)])
    check({p.name for p in folder.iterdir()}==names,'Unexpected monitor or missing evidence')
    return row


def result(plan,folder,rows):
    n=plan['primary']
    repeated=[]
    for i,r in enumerate(rows[n:]):
        first=rows[2-i]
        check(plan['order'][n+i]==plan['order'][2-i],'Wrong repeat')
        compare=first['status']!='failed' and r['status']!='failed'
        same_raw=compare and all(digest(folder/first['id']/role/file)==digest(folder/r['id']/role/file)
                               for role in ROLES for file in ('hydraulic.inp','hydraulic.bin','observed.csv'))
        repeated.append(dict(first=first['id'],repeat=r['id'],same_native_input_binary_csv=same_raw,
            same_result=compare and identity(dict(first,id=r['id']))==identity(r),
            same_nonempty_scores=bool(first['monitors'] and first['monitors']==r['monitors'])))
    assumptions=[]
    for panel in plan['panels']:
        assumptions.extend(v for v in panel['assumptions'] if v not in assumptions)
    return dict(brief=plan['panels'][0]['request']['brief'],assumptions=assumptions,primary=n,
                roster=list(plan['rules']),plan_sha256=digest(folder/'plan.json'),rows=rows,repeats=repeated,
                coverage=dict(attempts=n,**Counter(v['status'] for v in rows[:n])),**LIMITS)


def execute(folder,plan,log=None):
    plan=approve(plan)
    check_plan(plan)
    folder=folder.resolve()
    folder.mkdir(parents=True,exist_ok=False)
    put(folder/'plan.json',plan)
    pin=digest(folder/'plan.json')
    if log:
        log(dict(plan_sha256=pin,primary=plan['primary'],total=len(plan['order'])))
    rows=[]
    for ix,(i,j) in enumerate(plan['order'],1):
        check(digest(folder/'plan.json')==pin,'Plan changed')
        r=capture(folder/f'case_{ix:03d}',plan['panels'][i]['cells'][j],plan['rules'])
        rows.append(r)
        if log:
            log({k:r[k] for k in ('id','status','reasons')})
    check(digest(folder/'plan.json')==pin and plan['sources']==pins(),'Changed sources')
    report=result(plan,folder,rows)
    put(folder/'summary.json',report)
    with (folder/'report.html').open('xb') as f:
        f.write(gravity_report.render(report).encode())
    put(folder/'receipt.json',dict(version=SEAL,plan_sha256=pin,files=inventory(folder,'receipt.json'),**LIMITS))
    return pin,digest(folder/'receipt.json')


def verify(folder,plan_pin,seal,regenerate=False):
    receipt=folder/'receipt.json'
    path=folder/'plan.json'
    check(not folder.is_symlink() and not receipt.is_symlink() and digest(receipt)==seal and digest(path)==plan_pin,
          'External plan or receipt changed')
    check(not any(p.is_junction() for p in folder.rglob('*')),'Unexpected indirect folder')
    manifest=inventory(folder,'receipt.json')
    same(read(receipt),dict(version=SEAL,plan_sha256=plan_pin,files=manifest,**LIMITS),'inventory')
    plan=read(path)
    check_plan(plan)
    if regenerate:
        approve(plan)
    names={'plan.json','receipt.json','summary.json','report.html'}
    rows=[]
    for ix,(i,j) in enumerate(plan['order'],1):
        name=f'case_{ix:03d}'
        names.add(name)
        rows.append(reconstruction(folder/name,plan['panels'][i]['cells'][j],plan['rules']))
    check({p.name for p in folder.iterdir()}==names,'Wrong study contents')
    report=result(plan,folder,rows)
    same(report,read(folder/'summary.json'),'derived outcome')
    check(gravity_report.render(report).encode()==(folder/'report.html').read_bytes(),'Changed viewer')
    check(digest(receipt)==seal and digest(path)==plan_pin and inventory(folder,'receipt.json')==manifest,
          'Evidence changed during verification')
    return dict(verified=all(v['status']!='failed' for v in rows),reconstructed=report['coverage'],
                registered=plan['registered'],plan_regenerated=regenerate,
                scored=sum(m['scored'] for r in rows[:plan['primary']] for m in r['monitors'].values()),
                repeats=report['repeats'],plan_sha256=plan_pin,receipt_sha256=seal,**LIMITS)
