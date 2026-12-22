"""Reference comparison over the 24 original elevated supply configurations.

Independent tank ODE and raw EPANET evidence. The logger preserves numerical,
label, and alarm deviations even when aggregate loss appears unchanged.
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import sys
from decimal import Decimal

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo import gravity_reference as independent, gravity_review, gravity_service
from sim.profile_demo import gravity_study, passive_readback
from sim.profile_demo.study_fairness import check, read, identity, digest

SPEC=ROOT/'configs/design/elevated_independent_reference_v1.json'
POLICY='f46fb67ce0448484b197526171159d8ca4c24e2ef1c88cff388d9a56e63e6246'
ROLES=('reference','case')


def service(spec,arms):
    # Alternative accumulation independent of the evidence reader. Integrate
    # one tap before clipping, then sum across taps for each ten-second bin.
    names=['CUSTOMER','CUSTOMER2'][:spec['outlets']]
    expected=float(Decimal(spec['demand_lps'])/(1000*len(names)))
    quantity=math.fsum([expected]*10)
    losses={}
    for role in ROLES:
        stream=arms[role]
        check(set(stream)==set(names) and all(len(x)==3600 and all(math.isfinite(y) and y>=0 for y in x)
              for x in stream.values()),'Invalid reference delivery')
        losses[role]=[math.fsum(max(0.,quantity-math.fsum(stream[name][k:k+10])) for name in names)
                      for k in range(60,3600,10)]
    ref,case=[losses[k] for k in ROLES]
    times=list(range(60,3600,10))
    separated=[b-a for a,b in zip(ref,case,strict=True)]
    on=[t for t,d in zip(times,separated,strict=True) if d>=.0001]
    onset=on[0] if on else None
    clear=next((times[i] for i in range(len(times)-1) if times[i]>=max(1800,onset or 0)
                and max(separated[i:i+2])<.0001),None)
    return dict(onset_s=onset,clear_s=clear,recovery_s=clear if on else None,qualifying=on,
                excluded=[[t,t+10] for t,x in zip(times,ref,strict=True) if x>=.0001],
                excess_l=1000*math.fsum(case)-1000*math.fsum(ref),
                margin_l=min(abs(x*1000-.1) for x in separated))


def alarms(rules,scale,values,result):
    header=dict(abi='plantarena.passive.v1',port='instrument.reported',sample_period_s=1,
                semantic='stored_volume',unit='m3',scale=scale)
    outcomes={}
    for name,rule in rules.items():
        traces={}
        for role,volume in values.items():
            active=passive_readback._positive(rule['rules']['stored_volume'],volume,scale)
            traces[role]=[[t,t,float(t in active)] for t in range(3600)]
        m=passive_readback.inspect(rule,header,values,traces,warmup=60,threshold=.5,
              events=[[360,result['clear_s'],result['onset_s']]],excluded=result['excluded'],grid=10)
        case=m['arms'][1]
        outcomes[name]=dict(eligible=m['eligible'],timely=bool(case['timely']) if case['consequential'] else None,
               lead_s=case['leads'][0],start_s=case['starts'][0] if case['starts'] else None,
               alarms={r:[x[0] for x in traces[r] if x[2]] for r in ROLES},score_sha256=identity(traces))
    return outcomes


def delta(a,b):
    return b-a if a is not None and b is not None else None


def compare(a,b):
    x,y=a['service'],b['service']
    changed={}
    for name,u in a['monitors'].items():
        v=b['monitors'][name]
        changed[name]=dict(lead_shift_s=delta(u['lead_s'],v['lead_s']),
                    changed_lead=u['lead_s']!=v['lead_s'],changed_eligibility=u['eligible']!=v['eligible'],
                    changed_timely=u['timely']!=v['timely'],changed_first_start=u['start_s']!=v['start_s'],
                    changed_samples={role:len(set(u['alarms'][role])^set(v['alarms'][role])) for role in ROLES})
    return dict(excess_shift_l=y['excess_l']-x['excess_l'],
        onset_shift_s=delta(x['onset_s'],y['onset_s']),recovery_shift_s=delta(x['recovery_s'],y['recovery_s']),
        event_changed=bool(x['qualifying'])!=bool(y['qualifying']),
        recovery_class_changed=(x['recovery_s'] is None)!=(y['recovery_s'] is None),
        qualifying_bin_changes=sorted(set(x['qualifying'])^set(y['qualifying'])),monitors=changed)


def peak(left,right):
    return max(abs(a-b) for a,b in zip(left,right,strict=True))


def variant(spec,rules,volumes,flows):
    check(all(len(v)==3601 for v in volumes.values()),'Missing terminal state')
    check(volumes['case'][:361]==volumes['reference'][:361],'Changed unaffected prefix')
    s=service(spec,flows)
    return dict(service=s,monitors=alarms(rules,spec['capacity_m3'],{k:v[:-1] for k,v in volumes.items()},s))


def native(folder,item,rules,row):
    spec=item['spec']
    g=gravity_review.Layout(spec)
    arms={role:gravity_review.audit_arm(spec,folder/role,role=='case') for role in ROLES}
    witness=gravity_service.outcome(spec,arms)
    volumes={}
    for role in ROLES:
        raw=(folder/role/'hydraulic.bin').read_bytes()
        grid=gravity_review.decode(raw,g,role=='case')[0]
        volumes[role]=[record[2*g.n+g.index['BUFFER']]*(spec['capacity_m3']/4) for record in grid]
        check(volumes[role][:-1]==arms[role]['observations_m3'],'Changed meter time')
    flows={k:v['delivery_m3_s'] for k,v in arms.items()}
    baseline=variant(spec,rules,volumes,flows)
    for name,value in baseline['service'].items():
        if name!='margin_l':
            check(witness[name]==value,'Mismatch with frozen service '+name)
    for tag,rule in baseline['monitors'].items():
        check(all(rule[k]==row['monitors'][tag][k] for k in ('lead_s','timely','eligible','score_sha256')),
              'Mismatch with original detector evidence')
    return volumes,flows,baseline


def evaluate(folder,item,rules,row,bands,steps):
    spec=item['spec']
    area=spec['capacity_m3']/4
    stored,delivered,baseline=native(folder,item,rules,row)
    previous=None
    prev_state=None
    result=[]
    check(steps==[1,.5,.25],'Changed refinement order')
    for step in steps:
        raw={k:independent.solve(spec,k=='case',step_s=step) for k in ROLES}
        states={k:v['storage_m3'] for k,v in raw.items()}
        mean={k:v['delivery_m3_s'] for k,v in raw.items()}
        start={k:v['instant_m3_s'] for k,v in raw.items()}
        integral=variant(spec,rules,states,mean)
        instant=variant(spec,rules,states,start)
        spread=compare(baseline,integral)
        instant_delta=compare(baseline,instant)
        errors={}
        for role in ROLES:
            m=raw[role]['metrics']
            errors[role]=dict(peak_level_m=peak(stored[role],states[role])/area,
               peak_instantaneous_lps=1000*max(peak(delivered[role][k],start[role][k]) for k in mean[role]),
               peak_interval_mean_lps=1000*max(peak(delivered[role][k],mean[role][k]) for k in mean[role]),
               peak_volume_refinement_m3=peak(prev_state[role],states[role]) if prev_state else None,
               storage_digest=identity(states[role]),delivery_digest=identity(mean[role]),metrics=m)
        result.append(dict(step_s=step,arms=errors,reference_service=integral['service'],
                           native_to_integral=spread,native_to_instant=instant_delta,
                           refinement=compare(previous,integral) if previous else None))
        prev_state=states
        previous=integral
    fine=result[-1]
    v=bands['native_vs_quarter']
    r=bands['half_vs_quarter']
    gates=dict(level=all(x['peak_level_m']<=v['peak_level_m'] for x in errors.values()),
        instantaneous=all(x['peak_instantaneous_lps']<=v['peak_instantaneous_delivery_lps_per_customer']
                          for x in errors.values()),
        shortage=abs(spread['excess_shift_l'])<=v['extra_shortage_difference_l'],
        timing=all(abs(spread[k] or 0)<=v['maximum_confirmed_onset_and_recovery_bin_shift_s']
                   for k in ('onset_shift_s','recovery_shift_s')),
        classification=not spread['event_changed'] and not spread['recovery_class_changed'],
        ref_volume=all(x['peak_volume_refinement_m3']<=r['peak_storage_m3'] for x in errors.values()),
        ref_shortage=abs(fine['refinement']['excess_shift_l'])<=r['integrated_extra_shortage_l'],
        ref_level=all(x['metrics']['level_screen_passed'] for x in errors.values()))
    return dict(id=row['id'],spec=spec,native_service=baseline['service'],levels=result,bands=gates)


def overview(rows):
    valid=[r for r in rows if 'levels' in r]
    failed=[r['id'] for r in rows if 'levels' not in r]
    if not valid:
        return dict(completed=0,failed=failed)
    fine=[r['levels'][-1] for r in valid]
    arms=[x for v in fine for x in v['arms'].values()]
    contrasts={}
    for k in ('native_to_integral','native_to_instant','refinement'):
        obs=[v[k] for v in fine]
        contrasts[k]=dict(
             max_abs_excess_l=max(abs(z['excess_shift_l']) for z in obs),
             event_flips=sum(z['event_changed'] for z in obs),
             recovery_flips=sum(z['recovery_class_changed'] for z in obs),
             changed_bins=sum(len(z['qualifying_bin_changes']) for z in obs),
             pairs_with_shifted_bins=sum(bool(z['qualifying_bin_changes']) for z in obs),
             rules={name:dict(eligibility_flips=sum(z['monitors'][name]['changed_eligibility'] for z in obs),
                 warning_flips=sum(z['monitors'][name]['changed_timely'] for z in obs),
                 first_start_changes=sum(z['monitors'][name]['changed_first_start'] for z in obs),
                 lead_changes=sum(z['monitors'][name]['changed_lead'] for z in obs),
                 different_samples=sum(sum(z['monitors'][name]['changed_samples'].values()) for z in obs))
                 for name in obs[0]['monitors']})
    return dict(completed=len(valid),failed=failed,
          outside={k:[v['id'] for v in valid if not v['bands'][k]] for k in valid[0]['bands']},
          peaks={k:max(v[k] for v in arms) for k in
                 ('peak_level_m','peak_instantaneous_lps','peak_interval_mean_lps','peak_volume_refinement_m3')},
          reference_max_abs={k:max(abs(z['metrics'][k]) for z in arms)
                             for k in ('global_residual_m3','energy_residual_J','pda_residual_m3_s','pump_head_residual_m')},
          comparisons=contrasts)


def run(folder):
    config=SPEC.read_bytes().replace(b'\r\n',b'\n')
    check(hashlib.sha256(config).hexdigest()==POLICY,'Changed sensitivity design')
    policy=json.loads(config)
    plan=read(folder/'plan.json')
    native_check=gravity_study.verify(folder,policy['plan_sha256'],policy['receipt_sha256'])
    check(native_check['registered'] and native_check['verified'] and plan['primary']==policy['pairs']==24,
          'Different native cohort')
    rows=read(folder/'summary.json')['rows']
    results=[]
    for number,(i,j) in enumerate(plan['order'][:plan['primary']]):
        r=rows[number]
        try:
            check(r['status']=='verified','No physical admission for this configuration')
            result=evaluate(folder/r['id'],plan['panels'][i]['cells'][j],plan['rules'],r,
                            policy['diagnostic_bands'],policy['steps_s'])
        except (ValueError,KeyError,TypeError,IndexError,ArithmeticError,OSError) as err:
            result=dict(id=r['id'],error=type(err).__name__,message=str(err)[:400])
        results.append(result)
        print(r['id'],result.get('message',result.get('bands')),flush=True)
    check(digest(folder/'receipt.json')==policy['receipt_sha256'] and
          digest(folder/'plan.json')==policy['plan_sha256'] and
          gravity_study.inventory(folder,'receipt.json')==read(folder/'receipt.json')['files'],'Study drift')
    return dict(version='plantarena.gravity.sensitivity.v1',policy_sha256=POLICY,
       reference_sha256=hashlib.sha256(Path(independent.__file__).read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
       reader_sha256=hashlib.sha256(Path(__file__).read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
       plan=policy['plan_sha256'],receipt=policy['receipt_sha256'],summary=overview(results),rows=results,
       admitted=False,formal_rank=None,held_out=False,calibrated=False,
       scope='A reduced, continuous, independently solved version of the specified model. '
             'Differences use reference minus native. Refinement is quarter minus half second. '
             'The comparison cannot establish real-system accuracy or replace the frozen native score.')


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('folder',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args=cli.parse_args()
    check(not args.output.exists() and not args.output.resolve().is_relative_to(args.folder.resolve()),
          'Save to a new file outside original evidence')
    report=run(args.folder)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        json.dump(report,f,indent=2,allow_nan=False)
        f.write('\n')
    print(json.dumps(dict(completed=report['summary']['completed'],sha256=digest(args.output),admitted=False)))
    sys.exit(0 if not report['summary']['failed'] else 3)
