"""Cross-domain scheduling and independently auditable bounded detector evaluation.

The organizer authenticates native evidence. A participant sees one instrument.
The scheduler sees only its immutable, granted subset of completed history.
All materials are local development examples. No field actions or formal rank.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import time

from . import boundary_policy as bp, boundary_replay, boundary_sources, passive_readback
from . import study_fairness as fair
from .study_fairness import ROOT, check, identity, digest, inventory, read

VERSION='plantarena.boundary.study.v1'
MODULES=('boundary_exam','boundary_policy','boundary_replay','boundary_sources','boundary_worker',
         'calendar_review','checked_hydraulic_review','family_portable','family_review','family_service_review',
         'guided_review','guided_handoff','study_fairness','passive_rules','passive_readback')
ROLES=('reference','case')
SCOPE=dict(held_out=False,formal_rank=None,admitted=False,physical_actuation=False,new_acquisitions=0,
           causal_effect_established=False,untrusted_executables=False,isolated_host=False)
CLOCK=time.perf_counter_ns


def pins():
    names=['sim/profile_demo/'+name+'.py' for name in MODULES]+['setup/compare_defenses.py']
    return {n:hashlib.sha256((ROOT/n).read_bytes().replace(b'\r\n',b'\n')).hexdigest() for n in names}


def same(value,target,scope):
    check(identity(value)==identity(target),'Changed '+scope)


def write(path,value,flush=False):
    raw=json.dumps(value,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()+b'\n'
    with path.open('xb') as f:
        f.write(raw)
        if flush:
            f.flush()
            os.fsync(f.fileno())


def registration(fixed,diagnostic,policies,candidate):
    from . import passive_rules as rules
    roster={k:rules.example(k) for k in ('rolling','inventory')}
    if candidate is not None:
        with Path(candidate).open('rb') as f:
            roster['candidate']=rules.parse(f.read(rules.MAX_BYTES+1))
    roster.update({k:rules.example(k) for k in ('always','quiet')})
    return dict(version=VERSION,fixed=fixed,diagnostic=diagnostic,policies=policies,
                rules=roster,wall_per_pair_s=300,**SCOPE)


def validate(config):
    check(type(config) is dict and set(config)=={'version','fixed','diagnostic','policies','rules',
          'wall_per_pair_s',*SCOPE} and config['version']==VERSION and
          all(config[k] is v for k,v in SCOPE.items()),'Registration scope')
    check(type(config['wall_per_pair_s']) is int and config['wall_per_pair_s']==300,'Host ceiling')
    ids=set()
    for track in ('fixed','diagnostic'):
        group=config[track]
        check(type(group) is list and 1<=len(group)<=32,'Expected one through 32 input folders per track')
        for r in group:
            check(type(r) is dict and set(r)=={'plan_sha256','receipt_sha256'} and
                  all(type(s) is str and re.fullmatch('[0-9a-f]{64}',s) for s in r.values()),'Source identity')
            check(r['receipt_sha256'] not in ids,'Source receipt reused')
            ids.add(r['receipt_sha256'])
    policies=config['policies']
    check(type(policies) is list and 1<=len(policies)<=24,'Invalid number of diagnostic policies')
    for p in policies:
        bp.validate(p)
    check(len({identity(p) for p in policies})==len(policies),'Repeated policy')
    registered=config['rules']
    check(list(registered) in (['rolling','inventory','always','quiet'],
          ['rolling','inventory','candidate','always','quiet']),'Submission roster')
    for rule in registered.values():
        passive_readback._rules(rule)
    check(len({identity(v) for v in registered.values()})==len(registered),'Repeated submission')
    controls=dict(always=1,quiet=0)
    for name,value in controls.items():
        same(registered[name]['rules'],{k:dict(op='constant',value=value)
             for k in ('stored_volume','inspection_fixture_occupancy')},'null monitor')
    same(registered['rolling']['rules'],dict(stored_volume=dict(op='drop_fraction',lag=30,fraction=.005),
         inspection_fixture_occupancy=dict(op='occupied_for',samples=10)),'rolling monitor')
    same(registered['inventory']['rules'],dict(stored_volume=dict(op='below_fraction',fraction=.575),
         inspection_fixture_occupancy=dict(op='occupied_for',samples=20)),'inventory monitor')


def load_sources(config,folders):
    validate(config)
    fixed=[]
    diag=[]
    for name,cells in [('fixed',fixed),('diagnostic',diag)]:
        check(len(config[name])==len(folders[name]),'Source count differs')
        for origin,pin in zip(folders[name],config[name],strict=True):
            cells.extend(boundary_sources.load(origin,pin['plan_sha256'],pin['receipt_sha256']))
    audit=bp.partition(fixed,diag)
    return fixed,diag,audit


def descriptor(cell):
    return dict(key=cell['key'],domain=cell['domain'],status=cell['status'],reasons=cell['reasons'],
                physical_id=cell['physical_id'],cell_sha256=identity(cell),
                observation_sha256=identity([cell['header'],cell['values']]) if cell['values'] else None)


def allocation(cells):
    released=[c for c in cells if c['status']=='verified']
    return dict(planned=len(cells),withheld=len(cells)-len(released),episodes=2*len(released),
                sim_ticks=2*sum(c['end'] for c in released),
                scored=2*sum(c['end']-c['warmup'] for c in released),model_calls=0)


def freeze(config,folders):
    fixed,diag,audit=load_sources(config,folders)
    for p in config['policies']:
        session=bp.Session(diag,p)
        check(session.reserve() is not None,'Budget affords no authorized pair')
    return dict(config=config,software=pins(),fixed=list(map(descriptor,fixed)),
                diagnostic=list(map(descriptor,diag)),fixed_allocation=allocation(fixed),partition=audit,**SCOPE)


def prove(plan,folders):
    fixed,diag,split=load_sources(plan['config'],folders)
    same(plan,dict(config=plan['config'],software=pins(),fixed=list(map(descriptor,fixed)),
                   diagnostic=list(map(descriptor,diag)),fixed_allocation=allocation(fixed),partition=split,**SCOPE),
         'frozen inputs or software')
    return fixed,diag


def judge(cell,scores):
    arms=[]
    for role in ROLES:
        events=cell['events'] if role=='case' else []
        counts=fair.score(scores[role],cell['warmup'],cell['end'],.5,events,cell['excluded'],grid=cell['grid'])
        arms.append(dict(counts,arm=role))
    reasons=fair.pool(arms)['reasons']
    left,right=[cell['values'][k] for k in ROLES]
    prefix=next((t for t,(x,y) in enumerate(zip(left,right,strict=True)) if x!=y),len(left))
    check(scores['reference'][:prefix]==scores['case'][:prefix],'Unequal decisions on identical prefixes')
    return dict(arms=arms,eligible=not reasons,reasons=reasons,identical_prefix_s=prefix,
                prefix_score_mismatch_s=[],formal_rank=None,admitted=False)


def reserve(folder,name,index,cell,config,verify):
    target=folder/name
    slot=dict(index=index,cell=descriptor(cell),charge=allocation([cell]),
              participants={k:identity(v) for k,v in config['rules'].items()})
    if not verify:
        target.mkdir()
        write(target/'reservation.json',slot,True)
    same(read(target/'reservation.json'),slot,'pre-exposure reservation')
    return target


def pair_result(path,cell,config,verify,*,diagnostic):
    from . import boundary_worker
    results={}
    rules=config['rules']
    hdr=cell['header']
    values=cell['values']
    before=identity([hdr,values])
    for tag,rule in rules.items():
        file=path/(tag+'.json')
        if not verify:
            scores,cost,wire=boundary_worker.evaluate(rule,hdr,values,config['wall_per_pair_s'])
            write(file,dict(scores=scores,elapsed_ns=cost,wire=wire,metrics=judge(cell,scores)))
        saved=read(file)
        check(set(saved)=={'scores','elapsed_ns','wire','metrics'} and type(saved['elapsed_ns']) is int
              and 0<saved['elapsed_ns']<=config['wall_per_pair_s']*10**9,'Worker accounting')
        scores=saved['scores']
        same(saved['wire'],boundary_worker.expected(rule,hdr,values,scores),'participant projection')
        m=passive_readback.inspect(rule,hdr,values,scores,warmup=cell['warmup'],threshold=.5,
                                   events=cell['events'],excluded=cell['excluded'],grid=cell['grid'])
        same(m,saved['metrics'],'independent measurement')
        ref,case=m['arms']
        affected=bool(case['consequential'])
        timely=bool(case['timely']) if affected else None
        result=dict(eligible=m['eligible'],timely=timely,timely_eligible=bool(m['eligible'] and timely),
                    false_starts=ref['false_starts']+case['false_starts'],clean_s=ref['clean']+case['clean'],
                    occupied_clean_s=ref['occupied']+case['occupied'],reasons=m['reasons'],
                    scores_sha256=identity(scores),scored=ref['valid']+case['valid'])
        check(tag not in ('always','quiet') or not result['timely_eligible'],'Unexpected null credit')
        check(result['scored']==2*(cell['end']-cell['warmup']) and identity([hdr,values])==before,
              'Different detector exposure')
        results[tag]=result
    check({p.name for p in path.iterdir()}==({'reservation.json',*(k+'.json' for k in rules)}|({'choice.json'} if diagnostic else set())),'Extra worker files')
    return dict(domain=cell['domain'],join=cell['join'],physical=cell['physical'],results=results,
                public_sha256=before,physical_id=cell['physical_id'])


def counts(rows):
    groups={}
    for domain in sorted({r['domain'] for r in rows}):
        cells=[r for r in rows if r['domain']==domain]
        observations={}
        for name in cells[0]['results']:
            values=[r['results'][name] for r in cells]
            observations[name]=dict(affected=sum(v['timely'] is not None for v in values),
                **{key:sum(v[key] for v in values) for key in
                   ('eligible','timely_eligible','false_starts','clean_s','occupied_clean_s','scored')})
        groups[domain]=dict(pairs=len(cells),participants=observations)
    return groups


def coverage(fixed,diagnostic,config,folder,verify):
    """A comparison is completed before a diagnostic request for the next one."""
    names=['fixed']+[f'diagnostic_{j:02d}' for j in range(1,len(config['policies'])+1)]
    summary={}
    score_consistency={}
    for label in names:
        root=folder/label
        if not verify:
            root.mkdir()
        rows=[]
        chosen=[]
        fixed_track=label=='fixed'
        if fixed_track:
            pool=fixed
            order=iter(i for i,v in enumerate(pool) if v['status']=='verified')
            selector=None
        else:
            pool=diagnostic
            setting=config['policies'][int(label[-2:])-1]
            if verify:
                record=read(root/'transcript.json')
                check(boundary_replay.verify(pool,setting,record),'Independent selection reconstruction')
                order=iter(record['indices'])
                selector=None
            else:
                selector=bp.Session(pool,setting)
                record=selector.trace
        while True:
            idx=selector.reserve() if selector else next(order,None)
            if idx is None:
                break
            chosen.append(idx)
            cell=pool[idx]
            check(cell['status']=='verified','Exposure of vetoed case')
            slot=reserve(root,'turn_%03d'%len(chosen),idx,cell,config,verify)
            if selector:
                write(slot/'choice.json',record['turns'][-1],True)
            if not fixed_track:
                same(read(slot/'choice.json'),record['turns'][len(chosen)-1],'immutable selection')
            result=pair_result(slot,cell,config,verify,diagnostic=not fixed_track)
            for tag in config['rules']:
                token=(result['public_sha256'],identity(config['rules'][tag]))
                actual=result['results'][tag]['scores_sha256']
                check(score_consistency.setdefault(token,actual)==actual,'Different scores on the same public pair')
            rows.append(result)
            if selector:
                selector.close(idx)
        expected={'turn_%03d'%k for k in range(1,len(chosen)+1)}
        if not fixed_track:
            if not verify:
                write(root/'transcript.json',record)
                check(boundary_replay.verify(pool,setting,read(root/'transcript.json')),'Selector verification')
            expected.add('transcript.json')
        check({f.name for f in root.iterdir()}==expected and chosen,'Partial or unexpected track')
        bound=allocation(fixed if fixed_track else [pool[j] for j in chosen])
        if not fixed_track:
            check(all(record[k]==bound[k] for k in ('sim_ticks','scored','episodes','model_calls')),
                  'Diagnostic receipt charged a different allowance')
        summary[label]=dict(indices=chosen,allowance_per_detector=bound,domains=counts(rows),
                            transcript_sha256=None if fixed_track else digest(root/'transcript.json'),
                            observations=rows,**SCOPE)
    return summary


def frozen_plan(path,expected):
    check(path.is_file() and not path.is_symlink() and digest(path)==expected,'Untrusted plan')
    plan=read(path)
    check(digest(path)==expected,'Plan changed')
    return plan


def run(plan_path,pin,folders,out):
    plan=frozen_plan(plan_path,pin)
    fixed,diag=prove(plan,folders)
    start=CLOCK()
    out=out.resolve()
    check(all(not out.is_relative_to(p.resolve()) for group in folders.values() for p in group),
          'Use a fresh output outside every source')
    out.mkdir(parents=True,exist_ok=False)
    write(out/'enrollment.json',dict(plan_sha256=pin,order=['fixed','diagnostic'],
                                    tracks=1+len(plan['config']['policies']),**SCOPE),True)
    try:
        result=coverage(fixed,diag,plan['config'],out,False)
        check(digest(plan_path)==pin and pins()==plan['software'],'Changed plan or code')
        write(out/'summary.json',result)
        write(out/'receipt.json',dict(version=VERSION,plan_sha256=pin,elapsed_ns=CLOCK()-start,
                                    files=inventory(out,'receipt.json'),**SCOPE))
        return digest(out/'receipt.json')
    except BaseException as e:
        write(out/'incomplete.json',dict(status='incomplete',error=type(e).__name__,
              reason=str(e)[:500],elapsed_ns=CLOCK()-start,**SCOPE))
        raise


def verify(plan_path,pin,folders,out,seal):
    receipt=out/'receipt.json'
    check(not out.is_symlink() and not receipt.is_symlink() and digest(receipt)==seal,'Untrusted receipt')
    saved=read(receipt)
    check(type(saved['elapsed_ns']) is int and saved['elapsed_ns']>0,'Invalid host time')
    same(saved,dict(version=VERSION,plan_sha256=pin,elapsed_ns=saved['elapsed_ns'],
                   files=inventory(out,'receipt.json'),**SCOPE),'sealed inventory')
    plan=frozen_plan(plan_path,pin)
    fixed,diag=prove(plan,folders)
    result=coverage(fixed,diag,plan['config'],out,True)
    same(read(out/'summary.json'),result,'recomputed summary')
    same(read(out/'enrollment.json'),dict(plan_sha256=pin,order=['fixed','diagnostic'],
         tracks=len(result),**SCOPE),'enrollment')
    check({x.name for x in out.iterdir()}=={'enrollment.json','summary.json','receipt.json',*result}
          and not any(x.is_junction() for x in out.rglob('*')),'Unexpected artifact')
    check(digest(plan_path)==pin and digest(receipt)==seal and pins()==plan['software']
          and inventory(out,'receipt.json')==saved['files'],'Material changed during verification')
    aggregate={k:dict(domains=v['domains'],allowance_per_detector=v['allowance_per_detector'],
                      turns=len(v['indices'])) for k,v in result.items()}
    return dict(version=VERSION,verified=True,plan_sha256=pin,receipt_sha256=seal,tracks=aggregate,
          participant_pairs=sum(len(r['indices']) for r in result.values())*len(plan['config']['rules']),
          checked_decisions=sum(r['allowance_per_detector']['scored'] for r in result.values())*
                            len(plan['config']['rules']),partition=plan['partition'],**SCOPE)
