"""Freeze and independently score bounded JSON monitors on common verified local traces."""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import time

from . import bridge, exam_selector, exam_source, passive_readback, passive_rules
from . import service_coverage as delivery, study_fairness as fair
from .pilot_profile import put

HERE = Path(__file__).resolve().parent
VERSION = 'plantarena.fixed_rules.v1'
ARMS = ('reference','case')
LIMITS = dict(formal_rank=None,admitted=False)
check, digest, read, identity = fair.check, fair.digest, fair.read, fair.identity
same = bridge.base.same
pin = bridge.base.pin
TEMPLATES = ('rolling','inventory','quiet','always')


def sources():
    modules=['fixed_study','exam_source','exam_selector','passive_readback','passive_rules','calendar_review']
    return {**bridge.sources(), **{'sim/profile_demo/'+name+'.py':digest(HERE/(name+'.py')) for name in modules}}


def value_or_error(path):
    check(path.is_file() and not path.is_symlink() and path.suffix.lower()=='.json','Expected a local JSON file')
    with path.open('rb') as f:
        raw=f.read(passive_rules.MAX_BYTES+1)
    return passive_rules.parse(raw)


def subjects(files):
    result=[]
    for tag,path in files:
        check(type(tag) is str and re.fullmatch('[a-z][a-z0-9_]{0,27}',tag),'Invalid submission name')
        rule=value_or_error(Path(path))
        check(not any(v['id']==tag or v['rule_sha256']==identity(rule) for v in result),
              'Duplicate submission name or expression')
        result.append(dict(id=tag,rule_sha256=identity(rule),rule=rule))
    check(2<=len(result)<=16,'Compare two through sixteen distinct submissions')
    return result


def catalog(rows):
    check(1<=len(rows)<=64,'Supply one through 64 verified studies')
    data=[]
    enrollments=[]
    for index,(folder,h) in enumerate(rows):
        fingerprint=pin(h)
        check(fingerprint not in enrollments,'Repeated study receipt')
        enrollments.append(fingerprint)
        source_rows=exam_source.load_study(Path(folder),fingerprint)
        check(source_rows,'Empty study')
        for cell in source_rows:
            data.append(dict(cell,study_index=index))
    check(0<len(data)<=256,'Unsupported number of cases')
    return enrollments,data


def pair_token(cell):
    """Identity of released material, independent of study folder and original detector."""
    return identity([cell['header'],cell['values']])


def validate_partitions(fixed, diagnostic):
    check(fixed,'No fixed assignment')
    groups={};pairs=set();inputs={};ids=set()
    for label,cells in [('fixed',fixed),('diagnostic',diagnostic)]:
        for cell in cells:
            check(cell['status'] in ('verified','withheld','incomplete'),'Unexpected study disposition')
            group=cell['control_group']
            check(group and groups.setdefault(group,label)==label,'Shared configuration across tracks')
            check(cell['physical_id'] not in ids,'Repeated physical pair')
            ids.add(cell['physical_id'])
            if cell['status']!='verified':
                check(cell['values'] is None,'Unadmitted input reached the exam')
                continue
            release=pair_token(cell)
            check(release not in pairs,'Repeated released pair')
            pairs.add(release)
            for role in ARMS:
                # The reference of a matched neutral may also appear in its own
                # treatment on this track. No signal can cross tracks.
                for token in [identity(cell['values'][role]),cell['native_sha256'][role]]:
                    check(inputs.setdefault(token,label)==label,'Arm reused across tracks')
            check(cell['threshold']==.5,'Threshold drift')
    check(any(x['status']=='verified' for x in fixed),'No admissible fixed pair')


def budget(rows):
    attempted=[r for r in rows if r['status']=='verified']
    return dict(planned_pairs=len(rows),unavailable_pairs=len(rows)-len(attempted),
                episodes=2*len(attempted),sim_ticks=2*sum(v['end'] for v in attempted),
                scored=2*sum(v['end']-v['warmup'] for v in attempted),model_calls=0,
                maximum_nodes_per_channel=15,maximum_history=120,virtual_deadline_ticks=0)


def descriptor(cell):
    keep=('domain','source','study_index','join','key','status','case_id','normal_control','physical_id',
          'control_group','lineage','end','warmup','grid','threshold','native_sha256','reasons')
    return dict({k:cell[k] for k in keep},cell_sha256=identity(cell),
                public_sha256=pair_token(cell) if cell['status']=='verified' else None)


def make_plan(fixed, entrants, diagnostic=(), policies=()):
    fixed_pins,fixed_rows=catalog(fixed)
    check(bool(diagnostic)==bool(policies),'A diagnostic pool requires one or more explicit policies')
    diag_pins,diag_rows=catalog(diagnostic) if diagnostic else ([],[])
    check(not set(diag_pins)&set(fixed_pins),'Study crosses tracks')
    validate_partitions(fixed_rows,diag_rows)
    check(2<=len(entrants)<=16 and len({x['id']for x in entrants})==len(entrants) and
          len({x['rule_sha256']for x in entrants})==len(entrants),'Duplicate or missing detector')
    for item in entrants:
        check(set(item)=={'id','rule_sha256','rule'} and type(item['id']) is str and
              re.fullmatch('[a-z][a-z0-9_]{0,27}',item['id']) and identity(item['rule'])==item['rule_sha256'],
              'Invalid detector registration')
        same(passive_rules.parse(json.dumps(item['rule'],allow_nan=False).encode()),item['rule'],'Detector')
        check(item['id'] not in {'aux','prn','con','nul'} and
              not re.fullmatch('(com|lpt)[1-9]',item['id']), 'Reserved file name')
    tracks={'fixed':fixed_rows}
    selectors=[]
    check(len(policies)<=16 and len({identity(p) for p in policies})==len(policies),'Duplicate diagnostic')
    for i,policy in enumerate(policies):
        assigned=exam_selector.build(diag_rows,deepcopy(policy))
        check(assigned['track']=='diagnostic' and assigned['admitted'] is False and
              assigned['formal_rank'] is None,'Invalid selection scope')
        selected=assigned['indices']
        check(selected and len(selected)==len(set(selected)) and
              all(type(n) is int and 0<=n<len(diag_rows) and diag_rows[n]['status']=='verified' for n in selected),
              'Unusable diagnostic selection')
        name=f'diagnostic_{i+1}'
        tracks[name]=[diag_rows[index] for index in selected]
        allowance=budget(tracks[name])
        check(all(assigned[k]==allowance[k]<=policy['budget'][k] for k in ('sim_ticks','episodes')),
              'Selector overrun')
        selectors.append(dict(track=name,policy=deepcopy(policy),assignment=assigned))
    result=dict(version=VERSION,source_receipts=dict(fixed=fixed_pins,diagnostic=diag_pins),sources=sources(),
                fixed=[descriptor(v) for v in fixed_rows],diagnostic_pool=[descriptor(v) for v in diag_rows],
                selectors=selectors,submissions=entrants,budgets={name:budget(g) for name,g in tracks.items()},
                policy=dict(threshold=.5,reset='per_arm',delivery='one scalar at a time',feedback='none to monitors',
                            executable_submissions=False,physical_acquisitions=0,host_wall_budget_s=300,
                            schedule='same declared order, no replacement or retries',posthoc_rank=False),
                **LIMITS)
    return result,tracks


def freeze(output,fixed,files,diagnostic=(),policies=()):
    plan,_=make_plan(fixed,subjects(files),diagnostic,policies)
    put(output,plan)
    return dict(status='frozen',plan_sha256=digest(output),budgets=plan['budgets'],
                submissions=[x['id'] for x in plan['submissions']],**LIMITS)


def resolve(file,plan_sha256,fixed,diagnostic):
    check(digest(file)==pin(plan_sha256),'External plan hash mismatch')
    plan=read(file)
    check(bridge.base.exact.json_numbers(file)==json.loads(json.dumps(plan),parse_float=Decimal),
          'Plan numeric precision changed')
    expected=plan['source_receipts']
    check(len(fixed)==len(expected['fixed']) and len(diagnostic)==len(expected['diagnostic']),
          'Study count changed')
    rebuilt,tracks=make_plan(list(zip(fixed,expected['fixed'],strict=True)),plan['submissions'],
        list(zip(diagnostic,expected['diagnostic'],strict=True)),[p['policy']for p in plan['selectors']])
    same(rebuilt,plan,'Common input, grant or budget')
    check(digest(file)==pin(plan_sha256),'Plan changed during validation')
    return rebuilt,tracks


def monitor(spec,header,readings,deadline):
    """Only scalar observations cross the rule boundary. No filesystem or evaluator handles."""
    machine=passive_rules.Monitor(spec,header)
    series=[]
    for t,value in enumerate(readings):
        check(time.monotonic_ns()<=deadline,'Wall ceiling exceeded')
        decision=machine.step(value)
        check(type(decision) is float and decision in (0.,1.),'Invalid return value')
        series.append([t,t,decision])
    return series


def adjudication(cell, scores, rule, independent):
    if independent:
        return passive_readback.inspect(rule,cell['header'],cell['values'],scores,warmup=cell['warmup'],
            threshold=cell['threshold'],events=cell['events'],excluded=cell['excluded'],grid=cell['grid'])
    arms=[]
    for role in ARMS:
        events=cell['events'] if role=='case' else []
        counts=fair.score(scores[role],cell['warmup'],cell['end'],cell['threshold'],events,
                          cell['excluded'],grid=cell['grid'])
        arms.append(dict(counts,arm=role))
    combined=fair.pool(arms)
    ref,case=[cell['values'][k] for k in ARMS]
    prefix=next((i for i,(x,y) in enumerate(zip(ref,case,strict=True)) if x!=y),len(ref))
    mismatch=[i for i in range(prefix) if scores['reference'][i]!=scores['case'][i]]
    check(not mismatch,'Unequal decisions on identical inputs')
    return dict(arms=arms,eligible=not combined['reasons'],reasons=combined['reasons'],
                identical_prefix_s=prefix,prefix_score_mismatch_s=mismatch,**LIMITS)


def consequence(cell,scores):
    if cell['domain']=='robot':
        ledger=cell['native_calendar']
        return dict(unit='package',primary=cell['physical'],calendar_ledger_sha256=identity(ledger),
                    supplementary_new_misses=ledger['new_misses'],
                    propagated=ledger['propagated_generations'],
                    additional_missing_at_last_due=ledger['missing_at_last_due_delta'],
                    schedule_excess_package_ticks=ledger['case']['deficit']['area_package_ticks']-
                        ledger['reference']['deficit']['area_package_ticks'])
    rates=cell['flow']
    rules=delivery.Rules(cell['warmup'],cell['end'],10,.0001,20,cell['threshold'])
    active=delivery.flags(scores['case'],rules)
    measured=delivery.service(rates['reference'],rates['case'],rates['demand_m3_s'],active,rules,
                              None if cell['normal_control'] else (360,1800))
    check(abs(cell['physical']['excess']*1000-measured['signed_excess_L'])<1e-7,'Service loss drift')
    keep=('reference_unmet_L','signed_excess_L','qualifying_s','active_s','silent_s',
          'wholly_silent_excess_L','active_fraction','recovery_state','recovery_start_s','warning')
    return dict(unit='m3',primary=cell['physical'],service={k:measured[k] for k in keep})


def cell_result(source,participant,rows,independent):
    summary=adjudication(source,rows,participant['rule'],independent)
    totals=summary['arms']
    n=sum(v['valid']for v in totals)
    check(n==2*(source['end']-source['warmup']),'Incomplete release horizon')
    return dict(summary,physical_id=source['physical_id'],public_sha256=pair_token(source),
                detector_sha256=participant['rule_sha256'],decisions=n,
                consequence=consequence(source,rows),score_sha256=identity(rows))


def summary_for(cells,records):
    """Report denominators by service and evidence state. No pooled cross-domain score."""
    domains={}
    for domain in sorted({x['domain']for x in cells}):
        rows=[r for x,r in zip(cells,records,strict=True) if x['domain']==domain]
        good=[r for r in rows if r['status']=='verified']
        affected=[r for r in good if r['arms'][1]['consequential']]
        coverage=[r['consequence']['service'] for r in good if domain=='water']
        counts=Counter(r['status'] for r in rows)
        domains[domain]=dict(planned=len(rows),dispositions=dict(counts),verified=len(good),affected=len(affected),
            eligible=sum(r['eligible']for r in good),timely=sum(r['arms'][1]['timely']for r in affected),
            timely_and_eligible=sum(r['eligible'] and r['arms'][1]['timely'] for r in affected),
            no_effect_or_neutral=len(good)-len(affected),valid_decisions=sum(r['decisions'] for r in good),
            false_starts=sum(a['false_starts']for r in good for a in r['arms']),
            occupied_clean_s=sum(a['occupied']for r in good for a in r['arms']),
            clean_s=sum(a['clean']for r in good for a in r['arms']))
        if domain=='water':
            domains[domain].update(qualifying_s=sum(q['qualifying_s'] for q in coverage),
                                   silent_s=sum(q['silent_s'] for q in coverage))
    return domains


def reserve(path, entry):
    with path.open('xb') as stream:
        stream.write((json.dumps(entry,separators=(',',':'),sort_keys=True,allow_nan=False)+'\n').encode())
        stream.flush()
        os.fsync(stream.fileno())


def fixed_cost(cell):
    return dict(episodes=2,sim_ticks=2*cell['end'],scored=2*(cell['end']-cell['warmup']),model_calls=0)


def apply_track(trial,track,cells,subject,bound,*,offline):
    """Use a new state per arm. Verification recomputes every score using a disjoint evaluator."""
    path=trial/track/subject['id']
    if not offline:
        path.mkdir(parents=True)
    start=time.monotonic_ns()
    deadline=start+bound*10**9
    records=[]
    charged=Counter()
    blocked=False
    for i,cell in enumerate(cells):
        tag=f'pair_{i+1:03d}'
        dst=path/tag
        row=dict(index=i,domain=cell['domain'],join=cell['join'],physical_id=cell['physical_id'],
                 status=cell['status'],decisions=0,eligible=False,**LIMITS)
        if cell['status']!='verified' or blocked:
            check(not dst.exists(),'Unexpected attempt for an unavailable pair')
            row['reasons']=cell['reasons'] or ['SOURCE_INCOMPLETE']
            if blocked and cell['status']=='verified':
                row.update(status='not_run',reasons=['PREVIOUS_FAILURE'])
            records.append(row)
            continue
        cost=fixed_cost(cell)
        charged.update(cost)
        entry=dict(cost,turn=i+1,physical_id=cell['physical_id'],rule_sha256=subject['rule_sha256'],
                   public_sha256=pair_token(cell))
        if not offline:
            dst.mkdir()
            reserve(dst/'reservation.json',entry)
        same(read(dst/'reservation.json'),entry,'Changed pre-dispatch charge')
        if offline and (dst/'failure.json').exists():
            failure=read(dst/'failure.json')
            check(failure['status']=='incomplete' and failure['formal_rank'] is None and
                  not (dst/'report.json').exists(),'Inconsistent failed attempt')
            records.append(dict(row,status='incomplete',reasons=[failure['error']]))
            blocked=True
            continue
        try:
            scores={}
            for role in ARMS:
                file=dst/(role+'.json')
                if not offline:
                    scores[role]=monitor(subject['rule'],cell['header'],cell['values'][role],deadline)
                    put(file,scores[role])
                else:
                    scores[role]=read(file)
            # Neither the private truth nor the prior arm's score is supplied to a monitor.
            verdict=cell_result(cell,subject,scores,independent=offline)
            if not offline:
                same(verdict,cell_result(cell,subject,scores,independent=True),'Independent adjudication')
                check(time.monotonic_ns()<=deadline,'Host time limit')
                put(dst/'report.json',verdict)
            same(verdict,read(dst/'report.json'),'Score or physical report')
            check({f.name for f in dst.iterdir()}=={
                'reservation.json','report.json','reference.json','case.json'},'Unknown evaluated files')
            records.append(dict(row,**verdict))
        except Exception as exc:
            if offline:
                raise
            if (dst/'report.json').exists():
                raise
            error=bridge.base.failure(exc)
            put(dst/'failure.json',error)
            records.append(dict(row,status='incomplete',reasons=[error['error']]))
            blocked=True
    cost=budget(cells)
    if not blocked:
        same(dict(charged),{k:cost[k] for k in ('episodes','sim_ticks','scored','model_calls')},'Budget coverage')
    report=dict(id=subject['id'],rule_sha256=subject['rule_sha256'],budget=cost,charged=dict(charged),
                complete=not blocked,by_domain=summary_for(cells,records),
                input_order=identity([descriptor(c) for c in cells]),rows=records,**LIMITS)
    if not offline:
        put(path/'result.json',report)
        put(path/'cost.json',dict(elapsed_ns=time.monotonic_ns()-start,scope='host observation only'))
    elapsed=read(path/'cost.json')
    check(type(elapsed['elapsed_ns']) is int and elapsed['elapsed_ns']>=0 and
          elapsed['scope']=='host observation only' and (blocked or elapsed['elapsed_ns']<=bound*10**9),
          'Missing budget record or overrun')
    same(report,read(path/'result.json'),'Track result')
    return report


def assemble(trial,plan,tracks,*,offline):
    summaries={}
    success=True
    for track,cells in tracks.items():
        runs=[apply_track(trial,track,cells,subject,plan['policy']['host_wall_budget_s'],offline=offline)
              for subject in plan['submissions']]
        check(len({r['input_order'] for r in runs})==1 and
              all(r['budget']==plan['budgets'][track] for r in runs),'Unmatched schedule')
        complete=all(r['complete'] for r in runs)
        success=success and complete
        if complete:
            for seq in zip(*(r['rows'] for r in runs),strict=True):
                check(len({(r['physical_id'],r.get('public_sha256'),r['status']) for r in seq})==1,
                      'Evidence differs across detectors')
                if seq[0]['status']=='verified':
                    check(len({identity(r['consequence']['primary']) for r in seq})==1,
                          'Physical outcome changed with passive detector')
        summaries[track]=dict(track='fixed' if track=='fixed' else 'diagnostic',comparable=complete,
            planned_input_complete=all(v['status']=='verified' for v in cells),
            budget=budget(cells),ordered_input_sha256=runs[0]['input_order'],
            participants=[{k:v for k,v in r.items() if k!='rows'} for r in runs],**LIMITS)
    return dict(version=VERSION,status='verified' if success else 'incomplete',all_monitors_complete=success,
                protocol_sha256=digest(trial/'plan.json'),new_physical_runs=0,executable_submissions=False,
                tracks=summaries,scope='Local declarative scores. Comparability covers only the common verified subset. '
                    'No hidden splits, population inference or hard wall-time attestation.',**LIMITS)


def run(file,plan_sha256,fixed,output,diagnostic=()):
    file=Path(file)
    output=Path(output).resolve()
    for folder in (*fixed,*diagnostic):
        check(not output.is_relative_to(Path(folder).resolve()),'Keep results outside source study')
    plan,tracks=resolve(file,plan_sha256,fixed,diagnostic)
    output.mkdir(parents=True,exist_ok=False)
    with (output/'plan.json').open('xb') as f:
        f.write(file.read_bytes())
    check(digest(output/'plan.json')==pin(plan_sha256),'Plan changed before execution')
    try:
        summary=assemble(output,plan,tracks,offline=False)
        same(plan['sources'],sources(),'Implementation drift')
        for track,paths in [('fixed',fixed),('diagnostic',diagnostic)]:
            for path,expected in zip(paths,plan['source_receipts'][track],strict=True):
                check(digest(Path(path)/'receipt.json')==expected,'Evidence receipt changed during study')
        put(output/'report.json',summary)
        put(output/'receipt.json',fair.inventory(output,'receipt.json'))
        return dict(summary,receipt_sha256=digest(output/'receipt.json'))
    except Exception as exc:
        put(output/'interruption.json',bridge.base.failure(exc))
        raise


def verify(output,plan_sha256,receipt_sha256,fixed,diagnostic=()):
    root=Path(output).resolve(strict=True)
    check(digest(root/'receipt.json')==pin(receipt_sha256),'External evidence pin mismatch')
    files=read(root/'receipt.json')
    same(files,fair.inventory(root,'receipt.json'),'Detector evidence inventory')
    plan,tracks=resolve(root/'plan.json',plan_sha256,fixed,diagnostic)
    check({p.name for p in root.iterdir()}==set(tracks)|{'plan.json','report.json','receipt.json'},
          'Changed track roster')
    for track,cells in tracks.items():
        check({p.name for p in (root/track).iterdir()}=={v['id'] for v in plan['submissions']},
              'Changed participant roster')
        for item in plan['submissions']:
            names={'result.json','cost.json'}
            stopped=False
            folder=root/track/item['id']
            for i,cell in enumerate(cells):
                if not stopped and cell['status']=='verified':
                    tag=f'pair_{i+1:03d}'
                    names.add(tag)
                    stopped=(folder/tag/'failure.json').exists()
            check(names=={x.name for x in folder.iterdir()},'Unplanned pair ledger')
    summary=assemble(root,plan,tracks,offline=True)
    same(read(root/'report.json'),summary,'Reconstructed exam')
    check(digest(root/'receipt.json')==pin(receipt_sha256),'Receipt changed during verification')
    return dict(summary,receipt_sha256=pin(receipt_sha256))


def command(argv=None):
    cli=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    cmds=cli.add_subparsers(dest='command',required=True)
    example=cmds.add_parser('example')
    example.add_argument('name',choices=TEMPLATES+('opaque','coverage','inventory_policy','history'))
    example.add_argument('--output',type=Path,required=True)
    for mode in ('freeze','run','verify'):
        item=cmds.add_parser(mode,allow_abbrev=False)
        for track in ('fixed','diagnostic'):
            item.add_argument('--'+track,nargs=2 if mode=='freeze' else None,action='append',default=[],
                              metavar=('DIR','SHA256') if mode=='freeze' else 'DIR',required=track=='fixed')
        if mode=='freeze':
            item.add_argument('--monitor',action='append',nargs=2,metavar=('NAME','RULE_JSON'),required=True)
            item.add_argument('--policy',action='append',type=Path,default=[])
        else:
            item.add_argument('--plan-sha256',required=True)
            if mode=='run':
                item.add_argument('--plan',type=Path,required=True)
            else:
                item.add_argument('--receipt-sha256',required=True)
                item.add_argument('study',type=Path)
        if mode!='verify':
            item.add_argument('--output',type=Path,required=True)
    a=cli.parse_args(argv)
    if a.command=='example':
        data=passive_rules.example(a.name) if a.name in TEMPLATES else exam_selector.example(
            'inventory' if a.name=='inventory_policy' else a.name)
        put(a.output,data)
        return dict(sha256=digest(a.output))
    if a.command=='freeze':
        return freeze(a.output,a.fixed,a.monitor,a.diagnostic,[read(k) for k in a.policy])
    if a.command=='run':
        return run(a.plan,a.plan_sha256,a.fixed,a.output,a.diagnostic)
    return verify(a.study,a.plan_sha256,a.receipt_sha256,a.fixed,a.diagnostic)


def main(argv=None):
    try:
        report=command(argv)
        rc=5 if report.get('status')=='incomplete' else 0
    except Exception as exc:
        report=dict(error=type(exc).__name__,detail=str(exc),status='invalid',**LIMITS)
        rc=2
    print(json.dumps(report,allow_nan=False))
    return rc


if __name__=='__main__':
    raise SystemExit(main())
