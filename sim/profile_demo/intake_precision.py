"""Reviewed water demand with decimal input and exact native readback.

  python -m sim.profile_demo.intake_precision plan --brief "Water delivery at 3.97 L/s" --layout level-guard --output plan.json
  python -m sim.profile_demo.intake_precision evaluate --plan plan.json --detector my_detector.py --output evidence
  python -m sim.profile_demo.intake_precision verify evidence

Trusted local detectors only. For the robot pack use sim.profile_demo.intake.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from . import (detector_gateway, guarded_readback, guarded_water, intake, pilot_audit,
               pilot_backends, pilot_profile as pilot, study, study_fairness as audit)
from . import intake_precision_review as exact
from .intake import Clarify, Unsupported, same
from .study_fairness import check, digest, identity, read

VERSION='plantarena.intake.water.v2'
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
# In the qualified 2..6 L/s range, the 11-significant-digit WNTR input
# format can carry exactly ten decimal places of demand after the point.
SCALE=10**10
TOKEN=re.compile(
    r'(?<![a-z0-9.,_])(?P<num>[0-9][0-9,]*(?:\.[0-9]+)?)\s*'
    r'(?P<unit>l|m3|升|立方米)\s*(?:/|每)\s*(?P<time>min|s|h|分钟|分|秒|小时)(?![a-z0-9_/])')
AMBIGUOUS=re.compile(
    r'\b(?:about|roughly|approximately|circa|nearly|around|more than|less than|up to|at least|'
    r'at most|maximum|minimum|between|minus|zero|negative|twice|double|triple|'
    r'from\s+\d+(?:\.\d+)?\s+to)\b|'
    r'[±≈~≤≥<>−]|(?:大约|约为|至少|至多|不超过|约|左右|上下|负数|负流量)|'
    r'\b(?:per (?:minute|hour|second)|gpm|lpm|lps|mld)\b|每(?:秒|分钟|小时)\s*[0-9]')
OTHER_FLOW=re.compile(
    r'\b(?:capacity of (?:the )?pump|(?:pump|filter|valve|inlet|feed|suction|reserve|pipe)'
    r'\s+(?:flow|rate|output|capacity|discharge|rating)|rated|nominal pump|peak demand|'
    r'input flow|outlet flow|maximum flow|variable|fluctuating|times|breakdown|'
    r'pressure|leak|leakage|outage duration)\b|(?:泵的?流量|泵流速|额定|进水流量|进水量|峰值|变动|流量变化)')
UNIT_LEFT=re.compile(r'(?:\b(?:l|m3|litres?|liters?)|升|立方米)\s*(?:/|每|per\b)')
PLAIN=re.compile(r'[0-9]+(?:\.[0-9]+)?\Z')
DENOM={'s':1,'秒':1,'min':60,'分':60,'分钟':60,'h':3600,'小时':3600}


def decimal_text(units, places):
    whole,frac=divmod(units,10**places)
    return f'{whole}.{frac:0{places}d}'.rstrip('0').rstrip('.')


def encode(value):
    """Canonical pair of decimal strings from an exact number of litres per second."""
    if not 2<=value<=6:
        raise Unsupported('The supported customer demand range is 2 to 6 L/s.')
    scaled=value*SCALE
    if scaled.denominator!=1:
        raise Clarify('This rate exceeds the exact 11-significant-digit L/s input format. No rounding was applied.')
    q=scaled.numerator
    return dict(lps=decimal_text(q,10),m3_s=decimal_text(q,13))


def option_rate(value):
    if type(value) not in (int,float,Decimal):
        raise Clarify('Use a finite numeric customer demand in L/s.')
    raw=Decimal(str(value))
    if not raw.is_finite() or len(raw.as_tuple().digits)>64:
        raise Clarify('State one finite decimal demand.')
    if not 2<=raw<=6:
        raise Unsupported('The supported customer demand range is 2 to 6 L/s.')
    return Fraction(raw)


def extract(text):
    """Strip only recognized flow spans for the independent equipment planner."""
    rates=[]
    if intake.SPAN.search(text) or AMBIGUOUS.search(text):
        raise Clarify('Provide one definite value per quantity, without a range or qualifier.')
    if OTHER_FLOW.search(text):
        raise Unsupported('The flow must represent constant customer demand. Equipment ratings need a different model.')

    def consume(m):
        raw=m['num']
        left,right=text[:m.start()],text[m.end():]
        if (len(raw)>64 or ',' in raw or
                re.search(r'(?:[+\-–—−]|负|(?:\d|\.)\s*[x×/])\s*$',left) or
                re.match(r'\s*(?:[/%+–—]|[- ]?(?:pumps?|pipes?|valves?|tanks?|filters?|inlets?)\b|'
                         r'的?(?:泵|过滤器|水箱)|[.]\d|per\b|every\b|每)',right)):
            raise Clarify('Use an unsigned decimal customer flow with a single unit and time base.')
        rating=re.search(r'(?:\b(?:pump|valve|filter|pipe|inlet|supply pump|tank capacity)'
                         r'(?:\s+(?:at|of|with|delivering|pumping|supplies|supplying|delivers))?|'
                         r'泵|管道|水箱容积|水箱容量)\s*[:=]?\s*$',left)
        customer=re.match(r'\s*(?:customer demand\b|用户需求)',right)
        if rating and not (customer and rating[0].strip().endswith(' with')):
            raise Clarify('Distinguish customer demand from an equipment rating.')
        rate=Fraction(raw)*(1000 if m['unit'] in ('m3','立方米') else 1)/DENOM[m['time']]
        rates.append((m[0],rate))
        return ' '

    cleaned=TOKEN.sub(consume,text)
    spans=list(TOKEN.finditer(text))
    for first,second in zip(spans,spans[1:]):
        if re.search(r'\b(?:or|through|plus|to|and|another)\b|[或至到和加]',text[first.end():second.start()]):
            raise Clarify('Use a single customer flow. Put an equivalent conversion in parentheses.')
    if UNIT_LEFT.search(cleaned):
        raise Clarify('Use L/s, L/min, L/h, m3/s, m3/min or m3/h with plain digits.')
    for match in pilot._QUANTITY.finditer(cleaned):
        raw=match['number'].replace(',','')
        if len(raw)>64:
            raise Clarify('Use a plain decimal storage capacity.')
        divisor=1 if match['unit'] in ('m3','立方米') else 1000
        if Fraction(raw)/divisor!=Fraction(str(float(raw)/divisor)):
            raise Clarify('This storage capacity cannot be represented exactly. Specify capacity in m3.')
    # A second unitless number must survive for intake.brief_checks to reject.
    return cleaned,rates


def bind(cell,brief,flow,origin,layout):
    """Specialize a reviewed layout without inverting a binary SI reading."""
    from jsonschema import Draft202012Validator
    profile=cell['profile']
    profile['brief']=brief
    o=profile['objects']
    bed=o['testbed']
    entry=next(c for c in bed['components'] if c['id']=='customer')['parameters']['demand']
    value=float(flow['m3_s'])
    check(Decimal(str(value))==Decimal(flow['m3_s']),'Loss at the JSON boundary')
    entry.update(value=value,unit='m3/s')
    if origin!='default':
        why='user-specified constant customer demand in L/s'
        next(a for a in bed['assumptions'] if a['id']=='outlet_requirement').update(
            source_kind='brief',source=why)
        cell['assumptions']['demand_lps']=[float(flow['lps']),why]
    cell['flow']=flow
    tag=identity([VERSION,layout,cell['assumptions']['capacity_m3'],flow,origin=='default'])[:24]
    for key in ('testbed','scenario','protocol','threat','manifest'):
        o[key]['id']=profile['uses'][key]=f'water.precise_{key}.h{tag}@0.4.0'
    for key in ('scenario','threat'):
        o[key]['testbed']=bed['id']
    profile['id']=f'water.precise.h{tag}@0.4.0'
    Draft202012Validator(pilot.load(pilot.PACK/'evaluation-profile.schema.json')).validate(profile)
    audit.check_contract(profile,cell['threshold'])


def plan(request):
    if type(request) is not dict:
        raise ValueError('Expected a request object.')
    brief=request.get('brief')
    try:
        if type(brief) is not str or not brief.strip():
            raise Clarify('State a water service and its equipment.')
        if set(request)-{'brief','demand_lps','service','alternatives','threshold','capacity_m3','layout'}:
            raise Unsupported('Use the documented water options only.')
        if request.get('service')=='handoff':
            raise Unsupported('Use sim.profile_demo.intake for robot handoff.')
        text=pilot.normalize(brief)
        if study.ROBOT.search(text):
            raise Clarify('Separate robot and water service requirements.')
        residual,mentions=extract(text)
        values={x for _,x in mentions}
        supplied=request.get('demand_lps')
        if supplied is not None:
            values.add(option_rate(supplied))
        if len(values)>1:
            raise Clarify('Conflicting customer demands. Reconcile the brief and any option.')
        flow=encode(next(iter(values))) if values else None
        # Resolve equipment, service, capacity and alternatives on the existing
        # validated graph. No hydraulic evaluation occurs before binding the rate.
        structural=intake.plan({**request,'brief':residual,'demand_lps':None})
        if structural['status']!='ready':
            raise (Unsupported if structural['status']=='unsupported' else Clarify)(structural['question'])
        if structural['domain']!='water':
            raise Unsupported('Only water delivery is supported in this decimal intake.')
    except (ValueError,InvalidOperation,OverflowError) as exc:
        return dict(version=VERSION,status='unsupported' if isinstance(exc,Unsupported) else 'needs_input',
                    brief=brief if type(brief) is str else None,question=str(exc),choices=intake.choices('water'),
                    formal_rank=None)
    origin=('brief_and_option' if mentions and supplied is not None else 'brief' if mentions
            else 'option' if supplied is not None else 'default')
    req={k:v for k,v in structural['request'].items() if k in request and request[k] is not None}
    req['brief']=brief
    if supplied is not None:
        req['demand_lps']=float(flow['lps'])
    candidates=[]
    for cell in structural['plan']['candidates']:
        if flow and 'demand_lps' in cell['variation']:
            continue
        fixed=flow or encode(option_rate(cell['assumptions']['demand_lps'][0]))
        bind(cell,brief,fixed,origin,structural['request']['layout'])
        candidates.append(cell)
    sensitivity=structural['sensitivity']
    if flow:
        sensitivity.pop('demand_lps',None)
    record=dict(version=VERSION,status='ready',domain='water',brief=brief,request=req,
                origins={**structural['origins'],'demand_lps':origin},
                flow_mentions=[token for token,_ in mentions],sensitivity=sensitivity,
                service=structural['request']['service'],layout=structural['request']['layout'],
                layout_choices=intake.LAYOUTS,scope=structural['scope'],
                plan_id=identity([VERSION,req,candidates]),candidates=candidates,formal_rank=None)
    exact.source(record)
    return record


def resolve(brief,**options):
    return plan(dict(brief=brief,**options))


def approved(record):
    check(record['version']==VERSION and record['status']=='ready','Expected a ready decimal plan')
    same(record,plan(record['request']),'Reviewed plan')
    return record


def load_plan(path):
    """Reject token changes that collapse to the same binary64 JSON number."""
    record=approved(read(path))
    exact.plan_demands(path,record)
    return record


def sources():
    files=[HERE/(name+'.py') for name in ('intake_precision','intake_precision_review',
           'intake','study','study_fairness','pilot_profile','pilot_backends','guarded_water',
           'guarded_readback','pilot_audit','detector_gateway','detector_host','audit','pilot','native_handoff')]
    files += [HERE/'pilot_judge.mjs']+[pilot.PACK/name for name in (
        'conformance.mjs','adjudicate.mjs','evaluation-profile.schema.json','water.example.json')]
    return {p.relative_to(ROOT).as_posix():digest(p) for p in files}


def acquire(folder,cell,detector,execution,python):
    """Use the unchanged hydraulic adapters, detector gateway and JS adjudicator."""
    start=time.monotonic()
    folder.mkdir()
    pair=folder/'pair'
    pair.mkdir()
    profile=deepcopy(cell['profile'])
    pilot.put(folder/'profile.json',profile)
    pilot.put(pair/'approved-profile.json',profile)
    guard=profile['objects']['manifest']['backend']==guarded_water.BACKEND
    defense=profile['objects']['defense']
    sha=execution['detector_sha256']
    defense['artifact']='user.d'+sha+'@0.2.1'
    key=identity({k:v for k,v in defense.items() if k!='id'})
    profile['uses']['defense']=defense['id']='user.monitor.d'+key+'@0.2.1'
    pilot.put(pair/'profile.json',profile)
    pilot.put(pair/'detector.json',dict(abi=detector_gateway.ABI,sha256=sha,module_name=detector.name,
              threshold=cell['threshold'],mode='trusted local module'))
    header=dict(semantic='stored_volume',unit='m3',scale=cell['assumptions']['capacity_m3'][0])
    backend={}
    ledgers={}
    for arm in study.ARMS:
        output=pair/arm
        enabled=arm=='case' and not execution['normal_control']
        if guard:
            rows,backend[arm]=guarded_water.arm(output,profile,enabled)
            frames=[r[1] for r in rows]
            ledgers[arm]=[(r[2],r[3]) for r in rows]
        else:
            frames,rows,backend[arm]=pilot_backends.water_arm(output,profile,enabled)
            ledgers[arm]=[(r[3],r[4]) for r in rows]
        exact.native_demand(output/'hydraulic.inp',Fraction(cell['flow']['lps']))
        exact.boundary(output/'boundary.csv',Fraction(cell['flow']['m3_s']))
        pilot.put(output/'observations.json',frames)
        check(digest(detector)==sha,'Detector changed before launch')
        scores,timing=detector_gateway.evaluate(detector,frames,header,execution['timeout_s'],python)
        check(digest(detector)==sha,'Detector changed during evaluation')
        pilot.put(output/'scores.json',scores)
        pilot.put(output/'timing.json',timing)
    pilot.put(pair/'backend.json',backend)
    flows=[[t,t+1,a[0],a[1],b[1]] for t,(a,b) in enumerate(
        zip(ledgers['reference'],ledgers['case'],strict=True))]
    pilot.put(pair/'judge-input.json',dict(domain='water',maintenance=not execution['normal_control'],
              source='fresh EPANET 2.2 with reviewed decimal demand',flows=flows,
              on=pilot_backends.ON,off=pilot_backends.OFF))
    node=os.environ.get('PLANTARENA_NODE') or shutil.which('node')
    check(node,'Install Node.js or set PLANTARENA_NODE.')
    subprocess.run([node,str(HERE/'pilot_judge.mjs'),str(pair)],check=True)
    pilot.put(pair/'manifest.json',dict(status='complete',wall_s=time.monotonic()-start,stored_pair=True,
              reused_pair=None,sources=execution['sources'],outputs=audit.inventory(pair,'manifest.json')))


def primary(folder,cell,execution):
    pair=folder/'pair'
    check({entry.name for entry in folder.iterdir()} in
          ({'profile.json','pair'},{'profile.json','pair','readback.json'}),
          'Incomplete case or unexpected failure receipt')
    manifest=read(pair/'manifest.json')
    same(manifest['sources'],execution['sources'],'Hydraulic implementation')
    same(manifest['outputs'],audit.inventory(pair,'manifest.json'),'Pair inventory')
    same(read(folder/'profile.json'),cell['profile'],'Profile')
    same(read(pair/'approved-profile.json'),cell['profile'],'Approved profile')
    report=read(pair/'evaluation.json')
    objects=cell['profile']['objects']
    guard=objects['manifest']['backend']==guarded_water.BACKEND
    proof=(guarded_readback if guard else pilot_audit).verify(pair)
    check(proof['passed'] is True and proof['formal_rank'] is None,'Primary verification')
    obs={arm:digest(pair/arm/'observations.json') for arm in study.ARMS}
    backend=objects['manifest']['backend']
    native={k:v for k,v in manifest['outputs'].items() if k.endswith(('/hydraulic.bin','/hydraulic.inp'))}
    outcome=proof['outcome']
    return dict(key=cell['key'],domain='water',unit='m3',source='fresh_epanet',
                backend=backend,family=objects['testbed']['lineage_root'],
                pair_id=identity(dict(backend=backend,observations=obs,native=native)),
                observation_sha256=obs,physical=outcome,physical_checks=proof['backend_readback'],
                incremental=outcome['first_incremental'] is not None,
                detector_sha256=proof['detector_digest'],threshold=cell['threshold'],
                decisions=proof['recomputed_decisions'],clean_alarm_fraction=report['development']['occupancy'],
                event_hits=report['arms'][1]['hits'],timely=report['arms'][1]['timely'],
                ineligibility=report['development']['reasons'],wall_s=manifest['wall_s'],
                sim_ticks=cell['budget']['sim_ticks'],formal_rank=None)


def independent(root,cell,execution,row):
    quantities=exact.inspect(root/cell['key'],cell)
    result=audit.audit_cell(root,cell,execution,row,None,execution['sources'])
    check(result['verified'] is True,'Invalid hydraulic pair')
    return dict(key=cell['key'],pair_id=result['pair_id'],flow=quantities,physical=result['consequence'],
                decisions=result['observed_decisions'],eligible=result['eligible'],alarms=result['alarm_counts'])


def summary(record,execution,rows,cells):
    totals=study.aggregate(rows,len(record['candidates']))
    check(totals['complete'] and len(cells)==totals['verified'],'Incomplete study')
    return dict(version=VERSION,status='verified',plan_id=record['plan_id'],source='fresh_epanet',
                detector_sha256=execution['detector_sha256'],summary=totals,cells=cells,
                formal_rank=None,admitted=False)


def evaluate(request,detector,output,*,normal=False,timeout=2.,python=None):
    record=approved(request) if 'version' in request else plan(request)
    root=Path(output).resolve()
    root.mkdir(parents=True,exist_ok=False)
    pilot.put(root/'intake.json',record)
    if record['status']!='ready':
        return record
    try:
        check(type(normal) is bool,'Invalid control arm')
        detector=Path(detector).resolve(strict=True)
        check(detector.is_file() and detector.suffix=='.py','Use a trusted local Python detector')
        execution=dict(version=VERSION,source='fresh_epanet',normal_control=normal,
                       timeout_s=intake.numeric('timeout',timeout),detector_sha256=digest(detector),
                       sources=sources(),plan_id=record['plan_id'])
        pilot.put(root/'execution.json',execution)
        rows,cells,failures=[],[],[]
        for cell in record['candidates']:
            folder=root/cell['key']
            try:
                acquire(folder,cell,detector,execution,python)
                row=primary(folder,cell,execution)
                pilot.put(folder/'readback.json',row)
                cells.append(independent(root,cell,execution,row))
                rows.append(row)
            except Exception as error:
                failure=dict(key=cell['key'],error=type(error).__name__,detail=str(error),rank=None)
                pilot.put(folder/'failure.json',failure)
                failures.append(failure)
        if failures:
            result=dict(version=VERSION,status='incomplete',planned=len(record['candidates']),
                        verified=len(rows),cells=cells,failures=failures,formal_rank=None,admitted=False)
            pilot.put(root/'failure.json',result)
            return result
        result=summary(record,execution,rows,cells)
        pilot.put(root/'independent.json',result)
        pilot.put(root/'receipt.json',audit.inventory(root,'receipt.json'))
        return verify(root)
    except Exception as exc:
        pilot.put(root/'failure.json',dict(status='failed',error=type(exc).__name__,detail=str(exc),formal_rank=None))
        raise


def verify(output,receipt_sha256=None):
    root=Path(output).resolve(strict=True)
    receipt=root/'receipt.json'
    if receipt_sha256 is not None:
        check(digest(receipt)==receipt_sha256.lower(),'External receipt mismatch')
    same(read(receipt),audit.inventory(root,'receipt.json'),'Inventory')
    record=load_plan(root/'intake.json')
    keys={c['key'] for c in record['candidates']}
    check({p.name for p in root.iterdir()}==keys|{'receipt.json','independent.json','execution.json','intake.json'},
          'Study missing or surplus evidence')
    execution=read(root/'execution.json')
    same(execution['sources'],sources(),'Reader or producer')
    check(execution['version']==VERSION and execution['source']=='fresh_epanet' and
          execution['plan_id']==record['plan_id'] and type(execution['normal_control']) is bool and
          intake.numeric('timeout',execution['timeout_s'])==execution['timeout_s'],'Execution contract')
    rows,cells=[],[]
    for cell in record['candidates']:
        folder=root/cell['key']
        row=primary(folder,cell,execution)
        same(read(folder/'readback.json'),row,'Primary readback')
        cells.append(independent(root,cell,execution,row))
        rows.append(row)
    check(len({row['pair_id'] for row in rows})==len(rows),'Duplicate physical pair')
    result=summary(record,execution,rows,cells)
    same(read(root/'independent.json'),result,'Independent readback')
    return result


def cli(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    cmds=parser.add_subparsers(dest='cmd',required=True)
    v=cmds.add_parser('verify',allow_abbrev=False)
    v.add_argument('folder',type=Path)
    v.add_argument('--receipt-sha256')
    for cmd in ('plan','evaluate'):
        p=cmds.add_parser(cmd,allow_abbrev=False)
        brief=p.add_mutually_exclusive_group(required=True)
        brief.add_argument('--brief')
        brief.add_argument('--brief-file',type=Path)
        if cmd=='evaluate':
            brief.add_argument('--plan',type=Path)
            p.add_argument('--detector',type=Path,required=True)
            p.add_argument('--normal-control',action='store_true')
            p.add_argument('--timeout',type=Decimal,default=2.)
            p.add_argument('--detector-python',type=Path)
        p.add_argument('--service',choices=('delivery','quality','handoff'))
        p.add_argument('--layout',choices=tuple(intake.LAYOUTS))
        p.add_argument('--alternatives',action='store_true',default=None)
        for key in ('capacity-m3','demand-lps','threshold'):
            p.add_argument('--'+key)
        p.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    if args.cmd=='verify':
        return verify(args.folder,args.receipt_sha256)
    opts={name:getattr(args,name) for name in ('capacity_m3','demand_lps','threshold','alternatives','layout','service')
          if getattr(args,name) is not None}
    if getattr(args,'plan',None):
        check(not opts,'Do not override a reviewed plan')
        proposed=load_plan(args.plan)
    else:
        text=args.brief if args.brief_file is None else args.brief_file.read_bytes().decode('utf-8-sig')
        for key in ('capacity_m3','demand_lps','threshold'):
            if key in opts and (PLAIN if key=='demand_lps' else intake.NUMERIC).fullmatch(opts[key]):
                opts[key]=Decimal(opts[key])
        proposed=resolve(text,**opts)
    if args.cmd=='plan':
        args.output.parent.mkdir(parents=True,exist_ok=True)
        pilot.put(args.output,proposed)
        if proposed['status']=='ready':
            return {**{k:v for k,v in proposed.items() if k!='candidates'},'file':str(args.output),
                    'candidates':[{k:v for k,v in c.items() if k!='profile'} for c in proposed['candidates']]}
        return proposed
    if proposed['status']!='ready':
        args.output.mkdir(parents=True,exist_ok=False)
        pilot.put(args.output/'intake.json',proposed)
        return proposed
    return evaluate(proposed,args.detector,args.output,normal=args.normal_control,
                    timeout=args.timeout,python=args.detector_python)


if __name__=='__main__':
    try:
        response=cli()
        print(json.dumps(response,indent=2,allow_nan=False))
        sys.exit({'needs_input':3,'unsupported':4,'incomplete':5}.get(response['status'],0))
    except (ValueError,KeyError,TypeError,OverflowError,OSError,RuntimeError,InvalidOperation) as error:
        print(json.dumps(dict(status='error',error=str(error),formal_rank=None)),file=sys.stderr)
        sys.exit(2)
