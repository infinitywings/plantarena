"""Independent one-pass readback of the recovered plant. No controller or simulator calls."""
from __future__ import annotations
import argparse
import csv
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import traceback

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
from recovered_balance import Balance
from review_recovery_heat import review_scans, ThermalOverlap

BASE=ROOT/'outputs/plantarena_recovery_20261222'
POLICY=ROOT/'configs/design/recovery_wet_control_v1.json'
PIN='04a8a9dc06316a85e4a6c494e2d0356adc510987de97cfb2bdecce9dcb3d089c'
PREVIOUS='f47a413999f32b7d83808853cfbe20b2402f870af728982cadce6f81476bb179'
CURRENT='b71fb6a66bd236935a1eabcb3e68736c7cf01f377079e35d6f5f367fe9e6b3c4'
EVENT_RUNNER='851a34ee4d1b1d39c77d61c33e712a5922bef21a6ba38960ff2c250e2ae5ce85'
PRODUCTION_RUNNER='5b7ae9d20b00edb9e91153a757c33dbc3aa31ff402f444fe5452e23d6ae09ad1'
STAND_PIN='a0d90033c2c364bf47641342fdcf6003c76edc6f875ff397619d470718b4b996'
EVENT_POLICY='1178a1c156ad78b97fc523c4b5935a2a1011d3526a489e23fd01b9d0dba86f30'
CONTROL_RECEIPT='28ccec60f8f7295189248aa3d746cd25a9b8bddfa386fb113bed104dcf47484e'
COMMON=['native.csv','history.json','progress.jsonl','registration.json','result.json','cost.json',
        'owner/io_events.jsonl','owner/native_frames.jsonl','owner/native.log','owner/native_res.csv']


def check(ok,why):
    if not ok:
        raise ValueError(why)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def number(v):
    if v in ('True','False'):
        return v=='True'
    x=float(v)
    check(math.isfinite(x),'Non-finite native value')
    return x


def records(path):
    with path.open('rb') as f:
        for line in f:
            check(line.endswith(b'\n'),'Incomplete JSONL')
            yield json.loads(line)


def frames(path,columns):
    with path.open(newline='') as f:
        it=csv.reader(f)
        check(next(it)==columns,'Native capture channels or order')
        for values in it:
            yield dict(zip(columns,map(number,values),strict=True))


def native_groups(path, columns, stats):
    with path.open(newline='') as f:
        source=csv.reader(f)
        header=next(source)
        check(len(header)==len(set(header)) and set(columns)<=set(header),'Incomplete solver CSV')
        indices=[header.index(n) for n in columns]
        stamp=header.index('time')
        last=-1
        current=-1
        group=[]
        for values in source:
            check(len(values)==len(header),'Short solver output row')
            t=number(values[stamp])
            check(t>=last-1e-8,'Solver time reversal')
            last=t
            stats['raw_solver_rows']+=1
            i=round(10*t)
            if abs(i/10-t)>1e-7:
                stats['between_steps']+=1
                continue
            if i!=current:
                check(i==current+1,'Missing physical grid')
                if group:
                    yield current,group
                group=[]
                current=i
            group.append([number(values[i]) for i in indices])
        if group:
            yield current,group


def differing(row, outputs, columns):
    return min(([k for k,y in zip(columns,values,strict=True) if
                 not math.isclose(row[k],y,rel_tol=1e-11,abs_tol=1e-11)] for values in outputs),key=len)


def journal(path,raw,report):
    sequence=0
    starts={}
    stage={}
    writes={}
    confirmations={}
    active=None
    current=None
    first=None
    end=None
    counts=Counter()
    observed={}
    last_epoch=0
    terminal=None
    for x in records(path):
        event=x['event']
        check(terminal is None or event=='process_closed','New operation after terminal phase observation')
        counts[event]+=1
        if event=='initialized':
            check(not starts and current is None,'Initialization duplicated')
            current=x['snapshot']
            starts.update(current)
            yield 0,dict(current)
        elif event=='prepare_write':
            name=x['transaction_id']
            check(name not in writes and x['epoch']==len(writes)+1 and
                  x['tags']==[f'requested[{i}]' for i in range(1,29)]+['requestedEpoch'] and
                  len(x['values'])==29 and x['values'][-1]==x['epoch'],'Invalid write')
            writes[name]=x
        elif event=='commit_write':
            name=x['transaction_id']
            check(name in writes and name not in stage and x['bit'] is (writes[name]['epoch']%2==1) and
                  abs(x['time_s']-int(name.split('-')[1])/10)<1e-7,'Wrong commit')
            stage[name]=x
        elif event=='native_step_requested':
            check(active is None,'Repeated request')
            active=x
        elif event=='native_step_published':
            sequence+=1
            row=next(raw)
            check(active and row['sequence']==sequence==x['sequence'] and
                  row['target_s']==x['target_s']==active['target_s'] and row['time']==x['time_s']
                  and row['phase']==active['phase'] and
                  active['from_time_s']-1e-8<=row['time']<=row['target_s']+1e-8,'Step receipt')
            if sequence==1:
                check(row['time']==0 and not writes and row['consumedEpoch']==0,'Missing original zero event')
                changed={k:[v,row[k]] for k,v in starts.items() if row[k]!=v}
                report['initial_publication']=dict(changed=changed,phase=row['phase'],before_s=starts['time'],
                                                   after_s=row['time'],target_s=row['target_s'])
                first=row
            elif row['phase']=='terminal_phase_event':
                check(terminal is None and active['phase']==row['phase'] and
                      (row['target_s']-active['from_time_s'])**2<1e-16 and row['time']>=active['from_time_s']
                      and all(row[k]==current[k] for k in ('consumedEpoch','consumedAt','commitRequest',
                                                           'requestedEpoch','rejectedCommits')),
                      'New epoch at terminal phase observation')
                terminal=dict(before_s=active['from_time_s'],target_s=row['target_s'],actual_s=row['time'],
                              frame=sequence)
            else:
                check(row['phase']=='advance','Unknown step purpose')
            epoch=row['consumedEpoch']
            check(epoch in (last_epoch,last_epoch+1) and row['rejectedCommits']==0,'Native commit sequencing')
            if epoch!=last_epoch:
                check(epoch==len(stage) and not epoch in observed,'Native change without commit')
                observed[epoch]=dict(time=row['time'],target=row['target_s'],at=row['consumedAt'],
                                     sequence=sequence,values=[row[f'applied[{j}]'] for j in range(1,29)])
                last_epoch=epoch
            if epoch:
                check(observed[epoch]['at']==row['consumedAt'] and all(
                      observed[epoch]['values'][j-1]==row[f'applied[{j}]'] for j in range(1,29)),
                      'Native inputs changed between receipts')
            current=row
            active=None
        elif event=='model_receipt_observed':
            name=x['transaction_id']
            check(name in stage and name not in confirmations,'Duplicate or unmatched confirmation')
            confirmations[name]=x['receipt']
        elif event=='epoch_delivered':
            snap=x['snapshot']
            check(active is None and abs(snap['time']-x['target_s'])<1e-8 and
                  all(current[k]==v for k,v in snap.items()),'Publication changed before delivery')
            yield round(10*x['target_s']),snap
        elif event=='process_closed':
            end=x
    check(next(raw,None) is None and first and active is None and end and end['exit_code']==0
          and not end['unresolved_step_request'] and end['graceful_requested'],'Unclosed runtime')
    check(writes.keys()==stage.keys()==confirmations.keys(),'Unconsumed payload')
    report['events']=dict(counts)
    report['terminal_event']=terminal
    report['native_frames']=sequence
    report['commits']={name:dict(epoch=r['epoch'],values=r['values'][:-1],receipt=confirmations[name],
                                  first_frame=observed[r['epoch']])
                       for name,r in writes.items()}


def check_event(trial,report,stage,updated,end):
    if not updated:
        check(report['terminal_event'] is None,'Unexpected event on an earlier trial')
        return
    record=load(trial/'terminal.json')
    scheduled=0.
    for _ in range(end//2):
        scheduled+=.2
    needed=scheduled>end/10+1e-12
    check(record['predicted_s']==scheduled and record['requested'] is needed and
          record['controller_invocations']==0 and record['scored'] is False and
          abs(record['public_s']-end/10)<=1e-8 and abs(scheduled-end/10)<=1e-8,'Wrong external phase contract')
    event=report['terminal_event']
    check(bool(event)==needed,'Missing or redundant final event')
    if needed:
        check(event['before_s']==record['public_s'] and event['actual_s']==record['observed_s'] and
              event['frame']==report['native_frames'] and event['target_s']==end/10 and
              abs(event['actual_s']-scheduled)<=1e-12 and abs(event['actual_s']-end/10)<=1e-8,
              'Unscheduled physical advance')
    if stage=='shared':
        previous=BASE/'live03/receipt.json'
        check(sha(previous)==CONTROL_RECEIPT,'Unbound control')
        anchors=load(previous)
        comparison={k:sha(trial/k)==anchors[k] for k in ('native.csv','history.json','progress.jsonl')}
        report['byte_replay']=comparison
        check(all(comparison.values()),'Original physical samples or issued commands changed')


def production_checks(trial,info,report):
    check(info['runner']==PRODUCTION_RUNNER and info['stands']==STAND_PIN and info['finite_rack'] is True,
          'Not the measured stand trial')
    plan=ROOT/'configs/design/recovery_stand_protocol_v1.json'
    check(sha(plan)==STAND_PIN and info['inputs']['setup/recovered_stands.py']==load(plan)['fixed_inputs']['stand'],
          'Changed collection profile')
    check(re.fullmatch('[a-f0-9]{64}',info['prior']),'Missing shared review')
    prior=BASE/'joint_review'/(info['prior']+'.json')
    check(sha(prior)==info['prior'],'Changed prerequisite')
    earlier=load(prior)
    check(earlier['verified'] and earlier['stage']=='shared' and earlier['build']==info['build'] and
          earlier['control']==info['control'] and earlier['phase_witness']['scans']==6001 and
          earlier['coverage']['credited']==12001 and earlier['thermal_overlap']['passed'] and
          re.fullmatch('live[0-9]{2,3}',earlier['original']),'Different prior acquisition')
    source=BASE/earlier['original']/'receipt.json'
    check(sha(source)==earlier['receipt'],'Unconfirmed shared arm')
    digest=hashlib.sha256()
    with (trial/'native.csv').open('rb') as f:
        for _ in range(12002):
            raw=f.readline()
            check(raw.endswith(b'\n'),'Truncated prefix')
            digest.update(raw)
    report['prior_prefix_match']=digest.hexdigest()==load(source)['native.csv']
    report['review_sources']={k:sha(ROOT/'setup'/k) for k in
                              ('audit_recovered_recipe.py','audit_recovered_stands.py','recovered_lots.py')}


def verify(trial,pin,report):
    check(sha(POLICY)==PIN and sha(trial/'receipt.json')==pin,'Receipt or design differs')
    policy=load(POLICY)
    info=load(trial/'registration.json')
    updated=info['runner'] in (EVENT_RUNNER,PRODUCTION_RUNNER)
    zero=info['runner']==CURRENT or updated
    check(info['runner'] in (PREVIOUS,CURRENT,EVENT_RUNNER,PRODUCTION_RUNNER) and
          not (trial/'failure.json').exists(),'Rejected run')
    if updated:
        check(info['terminal_policy']==EVENT_POLICY,'Terminal registration differs')
    all_files=COMMON+(['initialization.json'] if zero else [])+(['terminal.json'] if updated else [])
    check(load(trial/'receipt.json')=={k:sha(trial/k) for k in sorted(all_files)},'Changed native recording')
    b=BASE/'coupledBuild01'
    check(sha(b/'bundle.json')==policy['build']==info['build'] and info['control']==PIN,'Changed build')
    cfg=load(b/'contract.json')
    check(sha(b/'contract.json')==load(b/'bundle.json')['artifacts']['contract.json'],'Contract changed')
    stage=info['stage']
    end=10*policy['stages'][stage]
    report.update(stage=stage,control=PIN,build=policy['build'],receipt=pin)
    columns=cfg['spec']['read_channels']
    check(len(columns)==len(set(columns))==618 and len(cfg['public'])==20 and
          not set(cfg['private']).intersection(cfg['aliases'][k] for k in cfg['public']),'Unexpected projection')
    raw=records(trial/'owner/native_frames.jsonl')
    logs=journal(trial/'owner/io_events.jsonl',raw,report)
    initial,provisional=next(logs)
    check(initial==0 and provisional['time']==0,'Missing opening')
    if zero:
        with (trial/'owner/native_frames.jsonl').open('rb') as f:
            opening=json.loads(f.readline())
        check(opening['phase']=='commissioning_zero' and opening['time']==opening['target_s']==0,'No zero barrier')
    else:
        opening=provisional
    balances=Balance(policy)
    if stage=='production':
        from audit_recovered_recipe import RecipeWitness
        from audit_recovered_stands import StandWitness
        from recovered_lots import LotWitness
        production_checks(trial,info,report)
        recipes,stands,lots=RecipeWitness(policy),StandWitness(policy),LotWitness(policy)
    counts=Counter()
    mismatches=[]
    matrix=native_groups(trial/'owner/native_res.csv',columns,counts)
    known={}
    previous=0
    heat=ThermalOverlap()
    samples=0
    for tick,(row,(k,states)) in enumerate(zip(frames(trial/'native.csv',columns),matrix,strict=True)):
        check(tick==k and abs(row['time']-tick/10)<1e-7,'Wet grid mismatch')
        if tick:
            j,target=next(logs)
            check(j==tick,'Missing published clock')
        else:
            target=opening
        check(all(row[key]==target[key] for key in columns),'Credited row differs from published value')
        bad=differing(row,states,columns)
        if bad:
            mismatches.append(dict(tick=tick,channels=bad))
        check(row['rejectedCommits']==0 and row['consumedEpoch'] in (previous,previous+1),'Epoch skip')
        if row['consumedEpoch']!=previous:
            previous+=1
            check(abs(row['consumedAt']-(tick-1)/10)<1e-7,'Delayed application')
            known['wet-'+str(tick-1)]=dict(epoch=previous,when=row['time'],values=[row[f'applied[{j}]'] for j in range(1,29)])
        expected=next(reversed(known.values()))['values'] if known else [0.]*28
        check(all(row[f'applied[{j}]']==v for j,v in enumerate(expected,1)),'Applied values changed')
        heat.add(row)
        if stage=='production':
            recipes.add(row)
            stands.add(row)
            lots.add(row)
        balances.add(row)
        samples+=1
    check(next(logs,None) is None and samples==end+1,'Short or excess samples')
    counts['credited']=samples
    data=load(trial/'result.json')
    check(data['exit_code']==0 and data['end_tick']==end and data['native_requests']==report['native_frames']
          and set(data['transactions'])==known.keys()==report['commits'].keys(),'Transaction count mismatch')
    for name,v in known.items():
        record=report['commits'][name]
        receipt=record['receipt']
        tr=data['transactions'][name]
        first=record['first_frame']
        check(record['values']==v['values']==first['values'] and receipt['observed_at_s']==first['time'] and
              receipt['consumed_at_s']==first['at'] and abs(first['target']-v['when'])<=1e-7 and
              first['at']-1e-7<=first['time']<=v['when']+1e-7 and
              record['epoch']==v['epoch']==receipt['epoch'] and tr['status']=='consumed' and
              tr['receipt']==receipt and tr['payload_matches'] and receipt['payload']==tr['payload'] and
              all(receipt['payload'][key]==v['values'][i] for i,key in enumerate(cfg['spec']['payload'])),
              'Receipt disagrees with measurement')
    check_event(trial,report,stage,updated,end)
    report['first_visible_at_commit_time']=[name for name,rec in report['commits'].items()
                                            if abs(rec['first_frame']['at']-rec['first_frame']['time'])<1e-7]
    details=report['initial_publication']
    if zero:
        init=load(trial/'initialization.json')
        check(init['observations']==details['changed'] and init['public_changes']==[] and
              details['before_s']==details['after_s']==0 and
              all(type(v) is bool for pair in details['changed'].values() for v in pair),'Initialization changed')
    checks=dict(time_zero_published=zero,solver_agreement=not mismatches,
                no_trip=not row['rec.trip'],feed_plateau=8-row['rec.rawKg']>1.5 and row['rec.feed']==0,
                both_stock_draws=min(row[f'wet.line[{j}].stockFeed.transferredMass'] for j in (1,2))>1.)
    report.update(coverage=dict(counts),mismatches=mismatches,balances=balances.report(),
                  thermal_overlap=heat.report(),closing_kg=dict(raw=row['rec.rawKg'],
                  accepted=row['rec.acceptedKg'],stock=row['wet.stock.raw.mass'],condensate=row['rec.condensateKg']),
                  checks=checks)
    with (trial/'owner/native_res.csv').open(newline='') as f:
        report['phase_witness']=review_scans(f,end//10)
    checks['phase_control']=report['phase_witness']['scans']==end//2+1
    if stage in ('shared','production'):
        checks['thermal_overlap']=report['thermal_overlap']['passed'] and row['rec.vaporKg']>0
    if stage=='production':
        history=load(trial/'history.json')
        report['recipe_witness']=recipes.report(history)
        report['stand_witness']=stands.report(history)
        report['lot_witness']=lots.report(report['phase_witness'])
        checks.update(matched_start=report['prior_prefix_match'],recipes=report['recipe_witness']['passed'],
                      measured_stands=report['stand_witness']['passed'],phase_lots=report['lot_witness']['passed'])
    check(sha(trial/'receipt.json')==pin,'Receipt changed during audit')
    report['verified']=all(checks.values()) and report['balances']['passed']


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('trial')
    ap.add_argument('--receipt',required=True)
    args=ap.parse_args()
    check(re.fullmatch('live[0-9]{2,3}',args.trial),'Unexpected location')
    out=BASE/'joint_review'
    out.mkdir(exist_ok=True)
    report=dict(verified=False,reader=sha(Path(__file__)),balance_reader=sha(ROOT/'setup/recovered_balance.py'),
                heat_reader=sha(ROOT/'setup/review_recovery_heat.py'),phase_control=sha(ROOT/'setup/audit_recovery_bench.py'),
                original=args.trial,formal_rank=None,whole_testbed_qualified=False)
    try:
        verify(BASE/args.trial,args.receipt,report)
    except Exception as error:
        report.update(error=repr(error),traceback=traceback.format_exc())
    raw=(json.dumps(report,indent=2,allow_nan=False)+'\n').encode()
    pin=hashlib.sha256(raw).hexdigest()
    path=out/(pin+'.json')
    if not path.exists():
        with path.open('xb') as f:
            f.write(raw)
    check(sha(path)==pin,'Wrong audit path')
    print(pin,report['verified'],report.get('checks'),report.get('error'))
    if not report['verified']:
        raise SystemExit(1)


if __name__=='__main__':
    main()
