"""Portable, independent review of a sealed water-family study.

Read the raw EPANET pair and stored passive decisions. Do not execute a solver,
a supplied detector or the producer. The trusted external receipt binds the
study, including its planner's choices. This reader makes no claim about
language interpretation, field validity, isolation or actual runtime limits.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

from . import family_review, family_service_review, passive_readback
from .study_fairness import check, digest, identity, inventory, read


RECEIPT='plantarena.water_family.receipt.v1'
STUDY='plantarena.water_family.study.v1'
REPORT='plantarena.water_family.report.v1'
ARMS=('reference','case')
RULES=('rolling','inventory','candidate')
LABELS=('reference_l','case_l','excess_l','onset_s','recovery_s','qualifying_s','series','by_customer')
UNSCORED=dict(reference_l=None,case_l=None,excess_l=None,onset_s=None,recovery_s=None,
              qualifying_s=None,series=[],by_customer={},electric_kwh={},monitors={},public_group=None)
LIMITS=dict(admitted=False,formal_rank=None)


def _same(actual, expected, scope):
    """Canonical JSON keeps the original scalar types, timestamps and all counters."""
    check(identity(actual)==identity(expected), 'Changed '+scope)


def _sealed(record):
    return record['formal_rank'] is None and record['admitted'] is False


def _order(plan,summary):
    check(plan['version']==STUDY and summary['version']==REPORT and _sealed(summary),'Wrong study or report scope')
    rules=plan['rules']
    check(type(rules) is dict and set(rules) in (set(RULES[:2]),set(RULES)) and
          type(summary['roster']) is list and len(summary['roster'])==len(rules)
          and set(summary['roster'])==set(rules),'Unexpected monitor roster')
    for key in rules:
        passive_readback._rules(rules[key])
    panels=plan['panels']
    check(type(panels) is list and panels,'Missing scheduled panels')
    check(_sealed(plan) and type(plan['registered']) is bool and type(plan['primary']) is int
          and plan['arms']==list(ARMS),'Unsupported study disposition')
    _same(plan['allowance'],dict(episodes=2,sim_ticks=7200,scored=7080,wall_s=300,model_calls=0,feedback='none'),
          'detector budget')
    expected=[[i,j] for i,panel in enumerate(panels) for j in range(len(panel['cells']))]
    check(len(expected)==plan['primary'] and 1<=len(expected)<=40,'Missing or repeated planned pair')
    if plan['registered']:
        check(len(panels)==4 and all(len(p['cells'])==8 for p in panels),'Unexpected registered panels')
        expected+=expected[:8][::-1]
    order=plan['order']
    _same(order,expected,'primary and repeat order')
    _same(summary['roster'],list(rules),'ordered monitor roster')
    _same(summary['coverage'],dict(scheduled=len(order),**Counter(x['status'] for x in summary['rows'])),
          'recorded coverage')
    for n,((i,j),entry) in enumerate(zip(order,summary['rows'],strict=True),1):
        key=f'case_{n:03d}'
        check(set(entry)==set(UNSCORED)|{'id','spec','status','reasons'},'Unexpected report fields')
        check(entry['id']==key and entry['status'] in ('verified','withheld','failed'),
              'Unexpected row identity or disposition')
        spec=panels[i]['cells'][j]['spec']
        _same(entry['spec'],spec,key+' specification')
        yield key,i,j,spec,entry


def _native(pair,spec,arm):
    folder=pair/arm
    check({p.name for p in folder.iterdir()}==set(family_review.FILES),'Unexpected native files')
    result=family_review.audit_arm(spec,folder,arm=='case')
    metadata=read(pair/(arm+'.json'))
    expected=dict(backend=result['backend'],engine_sha256=result['expected_engine_sha256'],
                  api_version=result['expected_api_version'],wntr_version=result['expected_wntr_version'],
                  direct_peak_lps=result['metrics']['direct_peak_lps'],standby=arm=='case',
                  customers=list(result['delivery_m3_s']),files=result['files'],official_engine=False,**LIMITS)
    _same(metadata,expected,arm+' acquisition identity or numerical evidence')
    return result


def _monitor(record,rule,header,values,service):
    check(type(record) is dict and set(record)=={'scores','elapsed_ns','metrics'} and
          type(record['elapsed_ns']) is int and 0<record['elapsed_ns']<=300_000_000_000,
          'Missing score evidence or invalid recorded monitor time')
    tape=record['scores']
    events=[[360,service['clear_s'],service['onset_s']]]
    raw=passive_readback.inspect(rule,header,values,tape,warmup=60,threshold=.5,
                                 events=events,excluded=service['excluded'],grid=10)
    _same(record['metrics'],raw,'per-arm alarm metrics')
    a,b=raw['arms']
    check(b['consequential']==int(service['onset_s'] is not None) and
          a['valid']==b['valid']==3540 and len(b['leads'])==1,'Incomplete alarm horizon')
    qualifying={s for left in service['qualifying'] for s in range(left,left+10)}
    active={t for t,_,score in tape['case'] if score>.5}
    check(len(qualifying)==service['qualifying_s'],'Inconsistent shortage windows')
    # A timely entry is a time observation even when the pooled false alarm
    # or occupancy gate fails. Timing is undefined when there is no consequence.
    return dict(eligible=raw['eligible'],timely=bool(b['timely']) if b['consequential'] else None,
                false_starts=a['false_starts']+b['false_starts'],occupied_clean_s=a['occupied']+b['occupied'],
                clean_s=a['clean']+b['clean'],silent_s=len(qualifying-active),lead_s=b['leads'][0],
                reasons=raw['reasons'],scored=a['valid']+b['valid'],score_sha256=identity(tape))


def _unscored(folder,entry):
    check(type(entry['reasons']) is list and entry['reasons'] and
          all(type(reason) is str and reason for reason in entry['reasons']),'Missing non-completion reason')
    _same({k:entry[k] for k in UNSCORED},UNSCORED,'unscored sentinel values')
    check(not any((folder/(tag+'.json')).exists() for tag in RULES),'Decisions recorded on an unavailable pair')


def _timing(folder):
    cost=read(folder/'timing.json')
    check(set(cost)=={'arms','review_and_scoring_ns'} and set(cost['arms'])==set(ARMS)
          and type(cost['review_and_scoring_ns']) is int and cost['review_and_scoring_ns']>0,'Missing review cost')
    for role,record in cost['arms'].items():
        arm=folder/role
        size=sum(f.stat().st_size for f in arm.iterdir() if f.is_file()) if arm.is_dir() else 0
        check(set(record)=={'elapsed_ns','raw_bytes'} and type(record['elapsed_ns']) is int
              and record['elapsed_ns']>0 and type(record['raw_bytes']) is int and record['raw_bytes']==size,
              'Incorrect recorded cost or evidence size')


def _pair(folder,spec,entry,rules,common):
    check(folder.is_dir() and not folder.is_symlink(),'Missing pair evidence')
    state=entry['status']
    _timing(folder)
    if state=='failed':
        _unscored(folder,entry)
        failures=read(folder/'failure.json')
        check(type(failures) is list and failures and all(set(f)=={'stage','kind','detail'} and
              f['stage'] in (*ARMS,'review') and all(type(v) is str for v in f.values()) for f in failures),
              'Invalid failure record')
        _same(entry['reasons'],[f['stage']+':'+f['kind'] for f in failures],'reported failure')
        return dict(status=state,verified=False,reasons=entry['reasons'],scored_decisions=0)
    check(not (folder/'failure.json').exists(),'Scored or withheld a failed submission')
    arms={k:_native(folder,spec,k) for k in ARMS}
    vetoes=sorted(k+':'+why for k in ARMS for why in arms[k]['reasons'])
    check((not vetoes)==all(x['valid'] for x in arms.values()),'Unexplained hydraulic disposition')
    if vetoes:
        check(state=='withheld','Scored a physically withheld pair')
        _same(entry['reasons'],vetoes,'hydraulic vetoes')
        _unscored(folder,entry)
        return dict(status=state,verified=True,reasons=vetoes,scored_decisions=0)
    check(state=='verified' and entry['reasons']==[], 'Valid physical pair removed or vetoed')
    service=family_service_review.outcome(spec,arms)
    for key in LABELS:
        _same(entry[key],service[key],'service '+key)
    electricity={k:arms[k]['metrics']['electric_kWh'] for k in ARMS}
    _same(entry['electric_kwh'],electricity,'energy ledger')
    values={k:arms[k]['observations_m3'] for k in ARMS}
    header=dict(abi='plantarena.passive.v1',port='instrument.reported',sample_period_s=1,
                semantic='stored_volume',unit='m3',scale=spec['capacity_m3'])
    public=identity([header,values])
    check(entry['public_group']==public,'Incorrect public exposure group')
    monitors={}
    check(set(entry['monitors'])==set(rules),'Incomplete scored monitor roster')
    for tag,rule in rules.items():
        monitor=_monitor(read(folder/(tag+'.json')),rule,header,values,service)
        _same(entry['monitors'][tag],monitor,'monitor summary '+tag)
        key=public,identity(rule)
        check(common.setdefault(key,monitor['score_sha256'])==monitor['score_sha256'],
              'Identical inputs and rule with different decisions')
        monitors[tag]=monitor
    return dict(status=state,verified=True,reasons=[],public_group=public,monitors=monitors,
                reference_l=service['reference_l'],case_l=service['case_l'],excess_l=service['excess_l'],
                onset_s=service['onset_s'],recovery_s=service['recovery_s'],qualifying_s=service['qualifying_s'],
                service_sha256=identity(service),scored_decisions=sum(m['scored'] for m in monitors.values()))


def verify(folder:Path,receipt_sha256:str)->dict:
    """Verify independently from a trusted receipt. Failed slots stay unverified."""
    try:
        check(type(receipt_sha256) is str and re.fullmatch('[A-Fa-f0-9]{64}',receipt_sha256),
              'Expected the external receipt SHA-256')
        pin=receipt_sha256.lower()
        root=Path(folder)
        check(root.is_dir() and not root.is_symlink(),'Missing or indirect study')
        root=root.resolve(strict=True)
        seal=root/'receipt.json'
        check(seal.is_file() and not seal.is_symlink() and digest(seal)==pin,'External receipt mismatch')
        receipt=read(seal)
        check(set(receipt)=={'version','files','plan_sha256','admitted','formal_rank'} and
              receipt['version']==RECEIPT and _sealed(receipt),'Receipt scope')
        actual=inventory(root,'receipt.json')
        _same(receipt['files'],actual,'study inventory')
        plan,summary=read(root/'plan.json'),read(root/'summary.json')
        check(receipt['plan_sha256']==actual['plan.json']==summary['plan_sha256'],'Unbound study plan')
        rows=[]
        common={}
        for key,panel,cell,spec,entry in _order(plan,summary):
            case=_pair(root/key,spec,entry,plan['rules'],common)
            rows.append(dict(id=key,panel_index=panel,cell_index=cell,**case))
        def count(part):
            return dict(scheduled=len(part),verified_pairs=sum(v['status']=='verified' for v in part),
                        failed_pairs=sum(v['status']=='failed' for v in part),
                        withheld_pairs=sum(v['status']=='withheld' for v in part),
                        scored_decisions=sum(r['scored_decisions'] for r in part),
                        public_groups=len({r['public_group'] for r in part if r['status']=='verified'}))
        n=plan['primary']
        check({p.name for p in root.iterdir() if p.is_dir() and p.name.startswith('case_')}==
              {r['id'] for r in rows},'Missing or extra case folder')
        check(digest(seal)==pin and inventory(root,'receipt.json')==actual,'Study changed during readback')
        status=Counter(row['status'] for row in rows)
        return dict(verified=not status['failed'],scheduled=len(rows),verified_pairs=status['verified'],
                    withheld_pairs=status['withheld'],failed_pairs=status['failed'],
                    scored_decisions=sum(r['scored_decisions'] for r in rows),
                    public_groups=len({r['public_group'] for r in rows if r['status']=='verified'}),
                    receipt_sha256=pin,plan_sha256=receipt['plan_sha256'],roster=summary['roster'],rows=rows,
                    primary=count(rows[:n]),repeat=count(rows[n:]),
                    scope='Paired hydraulic, service and recorded alarm evidence only. Failed slots remain '
                          'unverified. No controller, simulator, executable detector or planner was run.',
                    **LIMITS)
    except (OSError,ArithmeticError,KeyError,TypeError,IndexError,AttributeError,RecursionError) as exc:
        raise ValueError('Malformed family evidence: '+str(exc)) from exc
