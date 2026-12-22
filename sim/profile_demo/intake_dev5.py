"""Add explicit missing measurements to the frozen decimal water intake.

A missing quantity is neither a zero nor an instruction to remove equipment.
Only entire, unambiguous statements are removed from the equipment parser's
view. Retain the original user text in every reviewed and executed profile.
"""
from __future__ import annotations

from pathlib import Path
import hashlib
import re

from . import intake_precision as v2
from .intake import same
from .study_fairness import check, digest, identity, read

VERSION='plantarena.intake.water.v3'
pilot=v2.pilot
CAP='capacity_m3'
DEMAND='demand_lps'
# Clause boundaries deliberately exclude the separators in 10,000 and 3.97.
BOUNDARY=re.compile(r'[!?;。！？；\n]+|[.,，](?![0-9])')
QUANTITIES={
    CAP:r'(?:(?:storage |water )?tank(?:[’\']s)? (?:size|capacity|volume)|storage capacity)',
    DEMAND:r'(?:(?:customer |water )?demand(?: (?:rate|value|figure))?)',
}
ZH={CAP:r'(?:储水罐|水箱|水池|储罐)(?:的)?(?:大小|容量|容积)',
    DEMAND:r'(?:用户需求|需水量|用水需求|用水量)'}
ABSENT=re.compile(
    r'\b(?:no|without|omit|remov(?:e|ing)|exclude|lacks?|(?:do |does )?not (?:have|include|use)|'
    r'(?:do|does)n[’\']t (?:have|include|use))\s+(?:(?:a|the|any|one|storage|water)\s+)*'
    r'(?:tank|pump|filter|reserve|backup)\b|'
    r'\b(?:pump|tank|storage|filter|reserve|backup)\s*[:=]\s*(?:none|no|absent)\b|'
    r'\b(?:isn[’\']t|is not|have not got|haven[’\']t got)\s+(?:a |any )?(?:storage |water )?'
    r'(?:tank|filter|pump|backup|reserve)\b|'
    r'\b(?:no|without|zero)\s+(?:a |any )?(?:storage|water storage)\b|'
    r'\b(?:tank|pump|filter|reserve|backup)\s+(?:is |was )?(?:absent|missing|excluded|omitted|'
    r'removed|unavailable|not (?:included|installed|used|available|present))\b|'
    r'\b(?:no|zero|without)\s+(?:customer |water )?demand\b|\bdemand (?:is )?(?:zero|absent|none)\b|'
    r'(?:没有|不含|未配|去掉|不需要|无)(?:水箱|水罐|泵|过滤器|水池|备用|用水需求)')
UNRESOLVED=re.compile(r'\b(?:unknown|unspecified|undetermined|missing|unavailable|uncertain|'
                     r'not (?:known|specified|given|decided|provided|measured)|tbd|'
                     r'(?:don[’\']t|do not) know)\b|未知|不清楚|未定|不确定|尚无|不知道')


def missing(clause):
    for key,noun in QUANTITIES.items():
        zh=ZH[key]
        # "No demand yet" may mean zero production. Accept only explicit
        # missing information for a rate, never a missing service.
        if key==CAP and 'size' in clause and re.fullmatch(
                rf'(?:(?:i|we) have )?no {noun}(?: yet)?|'
                rf'(?:i|we) (?:do not|don[’\']t) have (?:the |a )?{noun}(?: yet)?',clause):
            return key
        if re.fullmatch(
            rf'(?:the )?{noun}(?: is|:)? (?:still )?(?:unknown|unspecified|undetermined|tbd|'
            rf'not (?:yet )?(?:known|specified|given|provided|measured|decided))(?: yet)?|'
            rf'(?:i|we) (?:do not|don[’\']t) (?:yet )?know (?:the )?{noun}(?: yet)?|'
            rf'(?:i|we) have no (?:information (?:on|about) |estimate (?:of|for) ){noun}(?: yet)?|'
            rf'no {noun} (?:is |was |has been )?(?:specified|given|provided|measured)(?: yet)?|'
            rf'{zh}(?:尚未确定|未知|不清楚|未定|尚不明确|不确定)|'
            rf'(?:我|我们)?(?:还|暂时)?(?:不知道|不清楚|没有确定){zh}',clause):
            return key
    return None


def separate(brief):
    """Return a view for equipment validation and an auditable missing-value list."""
    if type(brief) is not str:
        raise ValueError('Provide a text brief.')
    notes=[]
    parts=[]
    start=0
    for end,following in [(m.start(),m.end()) for m in BOUNDARY.finditer(brief)]+[(len(brief),len(brief))]:
        raw=brief[start:end]
        fragment=' '.join(pilot.normalize(raw).strip().split())
        key=missing(fragment)
        if key:
            if re.match(r'\s*(?:or|nor)\b',pilot.normalize(brief[following:])):
                raise ValueError('Separate a missing measurement from any equipment exclusion.')
            notes.append(dict(field=key,statement=raw.strip(),
                              span=[start+len(raw)-len(raw.lstrip()),start+len(raw.rstrip())]))
            parts.append(' ')
        else:
            parts.append(raw)
        parts.append(brief[end:following])
        start=following
    return ''.join(parts),notes


def refusal(brief,question,unsupported=False):
    return dict(version=VERSION,status='unsupported' if unsupported else 'needs_input',
                brief=brief if type(brief) is str else None,question=question,
                choices=v2.intake.choices('water'),formal_rank=None)


def plan(request):
    if type(request) is not dict:
        raise ValueError('Expected a request object.')
    brief=request.get('brief')
    if type(brief) is not str:
        return refusal(brief,'Provide a water delivery brief.')
    try:
        view,notes=separate(brief)
    except ValueError as exc:
        return refusal(brief,str(exc))
    normalized=pilot.normalize(view)
    if ABSENT.search(normalized):
        return refusal(brief,'A required component or service is excluded. Specify missing measurements separately.',True)
    if UNRESOLVED.search(normalized):
        return refusal(brief,'Clarify the unknown quantity in a separate sentence, for example “Tank capacity is unknown.”')
    fields={note['field'] for note in notes}
    for field in sorted(fields):
        if request.get(field) is not None:
            return refusal(brief,'Reconcile the missing '+field+' statement with the supplied option.')
    record=v2.plan({**request,'brief':view})
    if record['status']!='ready':
        return refusal(brief,record['question'],record['status']=='unsupported')
    for field in sorted(fields):
        if record['origins'][field]!='default':
            return refusal(brief,'Reconcile the missing '+field+' statement with the numeric value in the brief.')
    # The original immutable v2 graph has already passed equipment and unit checks.
    # Restore author text everywhere before assigning the plan ID or executing it.
    record['brief']=record['request']['brief']=brief
    for cell in record['candidates']:
        cell['profile']['brief']=brief
    record.update(version=VERSION,explicit_unknowns=notes)
    record['plan_id']=identity([VERSION,record['request'],record['candidates'],notes])
    v2.exact.source(record)
    return record


def resolve(brief,**options):
    return plan(dict(brief=brief,**options))


def approved(record):
    check(record['version']==VERSION and record['status']=='ready','Expected a ready water v3 plan')
    same(record,plan(record['request']),'Reviewed plan and missing quantities')
    return record


def load_plan(path):
    record=read(path)
    if record['version']==v2.VERSION:
        return v2.load_plan(path)
    approved(record)
    v2.exact.plan_demands(path,record)
    return record


def sources():
    return {**v2.sources(),'sim/profile_demo/intake_dev5.py':digest(Path(__file__))}


def summarize(record,execution,rows,cells):
    return dict(v2.summary(record,execution,rows,cells),version=VERSION,
                brief_sha256=hashlib.sha256(record['brief'].encode('utf8')).hexdigest(),explicit_unknowns=record['explicit_unknowns'])


def evaluate(request,detector,output,*,normal=False,timeout=2.,python=None):
    if request.get('version')==v2.VERSION:
        v2.approved(request)
        review=plan(request['request'])
        check(review['status']=='ready','Resolve conflicting claims in a new plan before execution.')
        return v2.evaluate(request,detector,output,normal=normal,timeout=timeout,python=python)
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
                       timeout_s=v2.intake.numeric('timeout',timeout),detector_sha256=digest(detector),
                       sources=sources(),plan_id=record['plan_id'])
        pilot.put(root/'execution.json',execution)
        rows,cells,failures=[],[],[]
        for cell in record['candidates']:
            folder=root/cell['key']
            try:
                v2.acquire(folder,cell,detector,execution,python)
                row=v2.primary(folder,cell,execution)
                pilot.put(folder/'readback.json',row)
                cells.append(v2.independent(root,cell,execution,row))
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
        pilot.put(root/'independent.json',summarize(record,execution,rows,cells))
        pilot.put(root/'receipt.json',v2.audit.inventory(root,'receipt.json'))
        return verify(root)
    except Exception as exc:
        pilot.put(root/'failure.json',dict(status='failed',error=type(exc).__name__,detail=str(exc),formal_rank=None))
        raise


def verify(output,receipt_sha256=None):
    root=Path(output).resolve(strict=True)
    receipt=root/'receipt.json'
    if receipt_sha256 is not None:
        check(digest(receipt)==receipt_sha256.lower(),'External receipt mismatch')
    same(read(receipt),v2.audit.inventory(root,'receipt.json'),'Inventory')
    record=load_plan(root/'intake.json')
    if record['version']==v2.VERSION:
        return v2.verify(root,receipt_sha256)
    keys={c['key'] for c in record['candidates']}
    check({p.name for p in root.iterdir()}==keys|{'receipt.json','independent.json','execution.json','intake.json'},
          'Study missing or surplus evidence')
    execution=read(root/'execution.json')
    same(execution['sources'],sources(),'Reader or producer')
    check(execution['version']==VERSION and execution['source']=='fresh_epanet' and
          execution['plan_id']==record['plan_id'] and type(execution['normal_control']) is bool and
          v2.intake.numeric('timeout',execution['timeout_s'])==execution['timeout_s'],'Execution contract')
    rows,cells=[],[]
    for cell in record['candidates']:
        row=v2.primary(root/cell['key'],cell,execution)
        same(read(root/cell['key']/'readback.json'),row,'Primary readback')
        cells.append(v2.independent(root,cell,execution,row))
        rows.append(row)
    check(len({row['pair_id'] for row in rows})==len(rows),'Duplicate physical pair')
    result=summarize(record,execution,rows,cells)
    same(read(root/'independent.json'),result,'Independent readback')
    return result
