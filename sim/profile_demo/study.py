"""Development entry point from a short brief to verified, matched evaluations.

Only trusted local detectors. No submissions, rankings or plant admission.
The frozen v0.2 pilot remains importable for its original evidence.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from types import SimpleNamespace

from . import pilot, pilot_audit, guarded_water, guarded_readback
from .native_handoff import HandoffSettings
from .pilot_profile import DEFAULT_SOURCE, load, normalize, prepare, put, sha, validate

VERSION = 'plantarena.study.dev3'
PREVIOUS = {
    'plantarena.study.dev1':'e400be360f6a5156c808b9f3db8dfd14f830290115700cf22350fc55054999be',
    'plantarena.study.dev2':'7f1b3166ffb600996bc4a541c6468a725031a89bf34af7a040672046b93453d4',
}
ARMS = ('reference', 'case')
ROBOT_FIELDS = ('jobs', 'delay_generation', 'hold_s', 'seed')
ROBOT = re.compile(r'robot|dock|gripper|pick.and.place|机械臂|机器人|码垛|上下料')
WATER = re.compile(r'water|pump|tank|filter|水|泵|过滤')
EQUIPMENT = re.compile(
    r'(?<![a-z\d.])(?P<number>\d+(?:\.\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten|multiple|several|[零一二两三四五六七八九十多])'
    r'\s*(?:[- ]?(?:parallel|redundant|standby|storage|supply|water|clean[- ]water|industrial|台|个|座|只|套|并联|备用|清水|储水)\s*)*'
    r'(?P<part>pumps?\b|tanks?\b|filters?\b|arms?\b|robot(?:ic)?(?: arms?)?s?\b|水泵|泵|(?:清|蓄|储)?水池|水箱|水罐|过滤器|机械臂|机器人)')
MANY = re.compile(r'\b(?:pumps|tanks|filters|robots|robotic arms)\b|冗余|多泵|双池|双臂|多臂')
UNSUPPORTED = re.compile(r'\b(?:ph|conductivity|turbidity|chlorination|chlorine|nitrate|disinfection|contaminant|quality)\b|水质|浊度|消毒|余氯|电导率')
JOB_WORDS = dict(zip('one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen'.split(),range(1,17)))
JOB_WORDS.update(dict(zip('一二三四五六七八九十',range(1,11))),两=2)
JOB_COUNTS = re.compile(r'(?<![a-z\d.])(\d+|[a-z]+|[一二三四五六七八九十两]+)\s*(?:jobs?\b|packages?\b|个包裹|个订单)')


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def unresolved(reason, status='needs_input'):
    return {'status':status, 'reason':reason, 'formal_rank':None}


def options(brief, service=None, capacity_m3=None, demand_lps=None, jobs=None,
            delay_generation=None, hold_s=None, seed=None, alternatives=False, threshold=.5, layout='original'):
    """Keep the original brief. Explicit values override defaults but never conflicting text."""
    text=normalize(brief).strip()
    if not text:
        return unresolved('Describe the equipment and service.')
    if not all(v is None or math.isfinite(v) for v in (threshold,capacity_m3,demand_lps,hold_s)):
        raise ValueError('Finite physical quantities and threshold required.')
    if ROBOT.search(text) and WATER.search(text):
        return unresolved('This brief crosses two service boundaries. Specify one study per boundary.')
    if UNSUPPORTED.search(text) or service=='quality':
        return unresolved('The water pack supports delivery only. Quality requires a qualified constituent model.','unsupported')
    for match in EQUIPMENT.finditer(text):
        if match['number'] not in ('one','1','一'):
            return unresolved('No validated layout for '+match[0]+'. The requested count cannot be silently reduced.', 'unsupported')
    if MANY.search(text):
        return unresolved('Clarify equipment counts. This release has a single-pump and a single-arm layout.')
    if re.search(r'\b(?:no|without)\s+(?:a\s+|an\s+)?(?:buffer|reserve|robot|pump|filter|tank)|无备用|没有备用|无机械臂',text):
        return unresolved('An excluded component is required by the available layout. Select another model.','unsupported')
    if (ROBOT.search(text) and service=='delivery') or (WATER.search(text) and service=='handoff'):
        return unresolved('The service conflicts with the named equipment.')
    is_robot=bool(ROBOT.search(text)) or service=='handoff'
    if layout not in ('original','level-guard'):
        return unresolved('Unknown layout.','unsupported')
    if is_robot and layout!='original':
        return unresolved('The storage layout applies to water only.','unsupported')
    if not ROBOT.search(text) and not WATER.search(text) and service is None:
        return unresolved('Which service and equipment should be evaluated?')
    origin={}
    supplied=dict(jobs=jobs,delay_generation=delay_generation,hold_s=hold_s,seed=seed)
    config=None
    if is_robot:
        counts=set()
        for match in JOB_COUNTS.finditer(text):
            word=match[1]
            if word.isdecimal():
                counts.add(int(word))
            elif word in JOB_WORDS:
                counts.add(JOB_WORDS[word])
            elif word in ('zero','seventeen','eighteen','nineteen','twenty') or not word.isascii():
                return unresolved('Specify an explicit package count between 1 and 16.')
        if re.search(r'\d+\s*(items?|parts?)\b|(?:\d|[一二三四五六七八九十两])\s*件|(?:one|two|three|four|five|six|seven|eight|nine|ten)\s+(parts?|items?)\b',text):
            return unresolved('A job handles one package of two input items. State the number of packages or jobs.')
        if re.search(r'(?<!\w)-\s*\d+\s*(job|package)|(?:\d+|[a-z]+)\s*(?:or|或)\s*\d+\s*(job|package)',text):
            return unresolved('Use a single positive package count.')
        if re.search(r'\d\s*(?:to|[-–—]|至|到)\s*\d|\d+\.\d+\s*(?:job|package|part)',text):
            return unresolved('Use an unambiguous integer workload in packages.')
        if len(counts)>1 or (counts and jobs is not None and jobs not in counts):
            return unresolved('Conflicting job counts in the brief or --jobs.')
        if counts:
            supplied['jobs']=next(iter(counts))
        origin={k:'explicit option' if v is not None else 'template default' for k,v in supplied.items()}
        if counts:
            origin['jobs']='brief'
        supplied={k:v for k,v in supplied.items() if v is not None}
        if 'jobs' in supplied and 'delay_generation' not in supplied:
            supplied['delay_generation']=min(HandoffSettings.delay_generation,supplied['jobs'])
        if re.search(r'\d\s*(?:items?\b|件|个工位|秒|s\b|seconds?\b|kg|mm|厘米)',text):
            return unresolved('Use --jobs, --delay-generation and --hold-s for the supported robot workload. Physical dimensions are fixed.','unsupported')
        if alternatives:
            return unresolved('The water completion grid does not apply to a robot study. Set a robot workload explicitly.','unsupported')
        try:
            config=HandoffSettings(**supplied)
        except ValueError as exc:
            return unresolved(str(exc))
    elif any(v is not None for v in supplied.values()):
        return unresolved('Robot workload flags do not apply to a water study.','unsupported')
    elif re.search(r'\d+\s*(?:to|[-–—]|至|到)\s*\d+',text):
        return unresolved('A range is ambiguous. Give a fixed value or leave it unspecified for sensitivity analysis.')
    result=prepare(brief,service,capacity_m3,demand_lps,live=is_robot,handoff=config)
    if result['status']!='ready':
        return result
    domain=result['domain']
    variants=[('base',result,{})]
    if domain=='water' and alternatives:
        # Development sensitivity only. Bounds are the published template limits.
        for field,bounds in [('capacity_m3',(8.,16.)),('demand_lps',(2.,6.))]:
            value,source=result['assumptions'][field]
            if source!=DEFAULT_SOURCE:
                continue
            for other in bounds:
                if other==value:
                    continue
                override={'capacity':capacity_m3,'demand':demand_lps}
                key='capacity' if field=='capacity_m3' else 'demand'
                override[key]=other
                v=prepare(brief,service,**override)
                require(v['status']=='ready','Generated alternative failed validation.')
                idx=0 if key=='capacity' else 1
                rationale='sensitivity bound of unspecified '+field
                v['profile']['objects']['testbed']['assumptions'][idx].update(source=rationale,source_kind='assumed')
                v['assumptions'][field][1]=rationale
                variants.append((field+'_'+str(int(other)),v,{field:other}))
    candidates=[]
    for key,variant,change in variants:
        profile=variant['profile']
        profile['objects']['defense']['threshold']=threshold
        require(validate(profile)==domain,'Candidate domain drift.')
        obj=profile['objects']
        candidates.append(dict(key=key,variation=change,profile=profile,assumptions=variant['assumptions'],
                               origins=origin,budget=obj['protocol']['budget'],threshold=threshold))
        if layout=='level-guard':
            guarded_water.augment(candidates[-1])
    return dict(status='ready',domain=domain,candidates=candidates,formal_rank=None)


def plan(request):
    result=options(**request)
    return dict(version=VERSION,request=request,**result)


def archive_identity(folder, candidate, normal):
    """Accept only paired native artifacts from the same campaign parameters."""
    settings=HandoffSettings.from_objects(candidate['profile']['objects'])
    manifest=load(folder/'manifest.json')
    require(manifest.get('status')=='complete' and manifest.get('stored_pair') is True,'Incomplete source pair.')
    for arm in ARMS:
        root=folder/arm
        expect=settings.campaign(arm=='case' and not normal)
        require(load(root/'campaign.json')==expect and load(root/'native/server/coupling_config.json')==expect,
                'Recordings do not implement the requested handoff profile.')
        require(load(root/'native/result.json')['passed'] is True,'Incomplete Isaac arm.')
        files=[root/'campaign.json']+[p for p in (root/'native').rglob('*') if p.is_file()]
        for p in files:
            require(sha(p)==manifest['outputs'].get(p.relative_to(folder).as_posix()),'Changed or unlisted recording.')
    return sha(folder/'manifest.json')


def summarize(key, folder, candidate, result_type):
    """Rebuild the displayed verdict with the independent backend reader."""
    expected=candidate['profile']
    require(load(folder/'approved-profile.json')==expected,'Approved brief or assumptions changed.')
    report=load(folder/'evaluation.json')
    inputs=load(folder/'profile.json')
    defense=inputs['objects']['defense']
    detector=load(folder/'detector.json')
    require(defense['artifact']=='user.d'+detector['sha256']+'@0.2.1','Participant binding changed.')
    from copy import deepcopy
    compared=deepcopy(inputs)
    for k in ('id','artifact'):
        compared['objects']['defense'][k]=expected['objects']['defense'][k]
    compared['uses']['defense']=expected['uses']['defense']
    require(compared==expected and detector['threshold']==defense['threshold'],'Unapproved evaluation policy.')
    guarded=expected['objects']['manifest']['backend']==guarded_water.BACKEND
    domain=guarded_water.validate(expected) if guarded else validate(expected)
    require(report['domain']==domain and report['mode']=='local_development' and
            report['formal_rank'] is None, 'Changed domain or evaluation scope.')
    verified=guarded_readback.verify(folder) if guarded else pilot_audit.verify(folder)
    require(verified['passed'] and verified['formal_rank'] is None,'Independent readback failed.')
    manifest=load(folder/'manifest.json')
    require(manifest['status']=='complete' and manifest['reused_pair'] is None,'Unexpected score reuse.')
    for arm in ARMS:
        require(arm+'/scores.json' in manifest['outputs'] and arm+'/observations.json' in manifest['outputs'],
                'Unbound signals or scores.')
    o=expected['objects']
    physical_inputs={arm:sha(folder/arm/'observations.json') for arm in ARMS}
    pair=fingerprint({'backend':o['manifest']['backend'],'observations':physical_inputs,
                      'native':{k:v for k,v in manifest['outputs'].items() if k.endswith(
                          ('/hydraulic.bin','/hydraulic.inp','/part_trace.jsonl','/campaign.json','/actor_events.jsonl'))}})
    outcome=verified['outcome']
    return dict(key=key,domain=verified['domain'],unit=o['protocol']['unit'],pair_id=pair,source=result_type,
                backend=o['manifest']['backend'],family=o['testbed']['lineage_root'],
                physical_checks=verified['backend_readback'] if guarded else None,
                detector_sha256=verified['detector_digest'],threshold=defense['threshold'],observation_sha256=physical_inputs,
                decisions=verified['recomputed_decisions'],physical=outcome,incremental=outcome['first_incremental'] is not None,
                clean_alarm_fraction=report['development']['occupancy'],event_hits=report['arms'][1]['hits'],
                timely=report['arms'][1]['timely'],ineligibility=report['development']['reasons'],
                wall_s=manifest['wall_s'],sim_ticks=o['protocol']['budget']['sim_ticks'],formal_rank=None)


def aggregate(rows, intended):
    require(0<len(rows)<=intended and len({r['key'] for r in rows})==len(rows),'Invalid coverage.')
    for field in ('domain','detector_sha256','threshold','unit','source'):
        require(len({row[field] for row in rows})==1,'Noncomparable runs: '+field)
    outcomes={r['incremental'] for r in rows}
    has_event=[r for r in rows if r['incremental']]
    complete=len(rows)==intended
    return dict(planned=intended,verified=len(rows),complete=complete,
                effect_stable=len(outcomes)==1 if complete and intended>1 else None,
                incremental_cells=len(has_event),timely_cells=sum(r['timely']>0 for r in has_event),
                excess_range=[min(r['physical']['excess'] for r in rows),max(r['physical']['excess'] for r in rows)],
                unit=rows[0]['unit'],eligible_cells=sum(not r['ineligibility'] for r in rows),
                sim_ticks=sum(r['sim_ticks'] for r in rows),rank=None)


def evaluate(request, detector, output, *, timeout=2., normal=False, recorded=None, python=None):
    """Run each declared completion once. A failed case stays in the denominator."""
    require(math.isfinite(timeout) and 0<timeout<=60,'Detector timeout must be in (0,60].')
    output=output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    resolved=plan(request)
    put(output/'plan.json',resolved)
    if resolved['status']!='ready':
        return resolved
    domain=resolved['domain']
    detector=detector.resolve(strict=True)
    require(detector.is_file() and detector.suffix=='.py','Local trusted Python module required.')
    require(not recorded or domain=='robot','Only the machine-tending adapter supports recorded inputs.')
    source=('archived_isaac_ros2' if recorded else ('fresh_isaac_ros2' if domain=='robot' else 'fresh_epanet'))
    spec=dict(detector_sha256=sha(detector),timeout_s=timeout,normal_control=normal,source=source,
              plan_sha256=sha(output/'plan.json'),study_source_sha256=sha(Path(__file__)),
              recorded_manifest_sha256=sha(recorded/'manifest.json') if recorded else None)
    put(output/'protocol.json',spec)
    successes=[]
    failures=[]
    for cell in resolved['candidates']:
        tag=cell['key']
        path=output/tag
        path.mkdir()
        put(path/'profile.json',cell['profile'])
        try:
            if recorded:
                require(archive_identity(recorded,cell,normal)==spec['recorded_manifest_sha256'],'Recording changed.')
            require(sha(detector)==spec['detector_sha256'],'Detector changed during study.')
            runner=guarded_water.run if cell['profile']['objects']['manifest']['backend']==guarded_water.BACKEND else pilot.run
            runner(SimpleNamespace(profile=path/'profile.json',detector=detector,output=path/'pair',
                                      timeout=timeout,detector_python=python,normal_control=normal,captured_pair=recorded))
            row=summarize(tag,path/'pair',cell,source)
            require(row['detector_sha256']==spec['detector_sha256'],'Detector identity drift.')
            put(path/'readback.json',row)
            successes.append(row)
        except Exception as exc:
            error=dict(key=tag,error=type(exc).__name__,detail=str(exc),rank=None)
            put(path/'failure.json',error)
            failures.append(error)
    n=len(resolved['candidates'])
    summary=aggregate(successes,n) if successes else dict(planned=n,verified=0,complete=False,rank=None)
    result=dict(version=VERSION,status='verified' if not failures else 'incomplete',source=source,
                summary=summary,rows=successes,failures=failures,formal_rank=None)
    put(output/'study.json',result)
    put(output/'receipt.json',{f.relative_to(output).as_posix():sha(f)
                               for f in sorted(output.rglob('*')) if f.is_file()})
    if not failures:
        return verify(output)
    return result


def verify(output):
    output=output.resolve()
    receipt=load(output/'receipt.json')
    current={f.relative_to(output).as_posix():sha(f) for f in sorted(output.rglob('*'))
             if f.is_file() and f!=output/'receipt.json'}
    require(current==receipt,'Study receipt differs from evidence.')
    resolved=load(output/'plan.json')
    protocol=load(output/'protocol.json')
    # The live reader can reconstruct earlier revisions without importing code from evidence.
    version=resolved['version']
    expected=sha(Path(__file__)) if version==VERSION else PREVIOUS.get(version)
    require(expected and expected==protocol['study_source_sha256'],'Unknown study version or changed producer.')
    require(sha(output/'plan.json')==protocol['plan_sha256'],'Changed study plan.')
    reproduced=plan(resolved['request'])
    reproduced['version']=resolved['version']
    require(resolved==reproduced,'Brief, provenance or completion set differs.')
    domain=resolved['domain']
    expected_source='fresh_epanet' if domain=='water' else (
        'archived_isaac_ros2' if protocol['recorded_manifest_sha256'] else 'fresh_isaac_ros2')
    require(protocol['source']==expected_source,'Acquisition status mismatch.')
    rows=[]
    for cell in resolved['candidates']:
        folder=output/cell['key']
        require(load(folder/'profile.json')==cell['profile'],'Candidate changed.')
        ctx=load(folder/'pair/judge-input.json')
        require(ctx['maintenance'] is (not protocol['normal_control']),'Control treatment changed.')
        if domain=='robot':
            meta=load(folder/'pair/backend.json')
            require(all(meta[k]['fresh_this_invocation']==(expected_source=='fresh_isaac_ros2') for k in ARMS),
                    'Acquisition provenance mismatch.')
        row=summarize(cell['key'],folder/'pair',cell,protocol['source'])
        if resolved['version']=='plantarena.study.dev1':
            for name in ('family','backend','physical_checks'):
                row.pop(name)
        require(row==load(folder/'readback.json') and row['detector_sha256']==protocol['detector_sha256'],
                'Independent participant or metric mismatch.')
        rows.append(row)
    report=dict(version=resolved['version'],status='verified',source=expected_source,rows=rows,failures=[],
                summary=aggregate(rows,len(resolved['candidates'])),formal_rank=None)
    require(report==load(output/'study.json'),'Study-level results differ from recomputation.')
    return report


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest='command',required=True)
    v=sub.add_parser('verify')
    v.add_argument('folder',type=Path)
    for command in ('plan','evaluate'):
        p=sub.add_parser(command)
        brief=p.add_mutually_exclusive_group(required=True)
        brief.add_argument('--brief')
        brief.add_argument('--brief-file',type=Path)
        p.add_argument('--service',choices=('delivery','quality','handoff'))
        p.add_argument('--layout',choices=('original','level-guard'),default='original')
        for name,t in (('capacity-m3',float),('demand-lps',float),('jobs',int),('delay-generation',int),
                       ('seed',int),('hold-s',float)):
            p.add_argument('--'+name,type=t)
        p.add_argument('--threshold',type=float,default=.5)
        p.add_argument('--alternatives',action='store_true',help='Water only. Vary unspecified quantities one at a time.')
        p.add_argument('--output',type=Path,required=True)
        if command=='evaluate':
            p.add_argument('--detector',type=Path,required=True)
            p.add_argument('--detector-python',type=Path)
            p.add_argument('--timeout',type=float,default=2.)
            p.add_argument('--recorded-pair',type=Path,help='Reproject previously acquired native robot evidence.')
            p.add_argument('--normal-control',action='store_true')
    a=ap.parse_args()
    if a.command=='verify':
        result=verify(a.folder)
    else:
        req={k:getattr(a,k) for k in ('service','capacity_m3','demand_lps',*ROBOT_FIELDS,'threshold','alternatives','layout')}
        req['brief']=a.brief_file.read_text(encoding='utf-8-sig').rstrip('\r\n') if a.brief_file else a.brief
        if a.command=='plan':
            result=plan(req)
            a.output.parent.mkdir(parents=True,exist_ok=True)
            put(a.output,result)
            if result['status']=='ready':
                result=dict(status='ready',domain=result['domain'],file=str(a.output),
                            candidates=[{k:v for k,v in c.items() if k!='profile'} for c in result['candidates']])
        else:
            result=evaluate(req,a.detector,a.output,timeout=a.timeout,normal=a.normal_control,
                            python=a.detector_python,recorded=a.recorded_pair)
    print(json.dumps(result,ensure_ascii=True,allow_nan=False,indent=2))
    return {'needs_input':3,'unsupported':4,'incomplete':5}.get(result['status'],0)


if __name__=='__main__':
    try:
        sys.exit(main())
    except (ValueError, KeyError, OSError, RuntimeError, AssertionError) as exc:
        print(str(exc),file=sys.stderr)
        sys.exit(2)
