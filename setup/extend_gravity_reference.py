"""Post-study extension of the independent tank reference through hour four.

All horizons and algebraic coefficients are frozen before evaluating tails.
Primary native evidence and the original independent calculation stay intact.
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo import gravity_reference as ref, passive_readback
from sim.profile_demo.study_fairness import check, read, identity, digest

POLICY=ROOT/'configs/design/elevated_recovery_extension_v1.json'
POLICY_PIN='659c57b4a45cf5f9315cbb3f6e312a573b47341f84fe852afcd1add2dc27f6c3'
RECORD=ROOT/'docs/evidence/plantarena-gravity-20261222'
ODE='314eef4ae29a5cd225923ea1d27411d7eaaac87135687b575dc09d72b07b0c98'
PRIMARY='93d4870ae3c1f0511b6fb69c28c02782a1947f423e7d35cf38be32582c5d4ffc'
END=14400
ROLES=('reference','case')


def plant(spec):
    n,capacity,target=ref._spec(spec)
    loss=ref.BRANCH+(ref.TRUNK*n**ref.HW if spec['layout']=='trunk' else 0.)
    area=capacity/4
    def rate(head):
        flow=ref._tap(head,target,loss)
        return ref._feed(head)-n*flow, flow
    return area,n,target,rate


def equilibrium(spec):
    area,n,target,rate=plant(spec)
    low,high=6.,10.
    check(rate(low)[0]>=0>=rate(high)[0],'No interior balance')
    for _ in range(70):
        mid=(low+high)/2
        if rate(mid)[0]>0:
            low=mid
        else:
            high=mid
    head=(low+high)/2
    gap,flow=rate(head)
    check(abs(gap)<1e-12,'Unclosed steady flow')
    unmet=max(0.,target-flow)*n*10000
    return dict(level_m=head-6.,residual_m3_s=gap,absolute_unmet_L_per_10s=unmet,
                persistent_shortage=unmet>=.1,level_in_band=.15<=head-6<=3.90)


def extend(spec,first,step):
    area,n,target,rate=plant(spec)
    volumes=first['storage_m3'].copy()
    check(len(volumes)==3601 and first['metrics']['level_screen_passed'],'Invalid first-hour state')
    supply=first['pump_m3_s'].copy()
    flow=first['delivery_m3_s']['CUSTOMER'].copy()
    v=volumes[-1]
    sub=int(1/step)
    def stage(amount):
        head=6+amount/area
        check(6.15<=head<=9.9,'Extended state outside level bounds')
        return rate(head)
    for second in range(3600,END):
        water=[]
        inlet=[]
        for k in range(sub):
            a=stage(v)
            b=stage(v+step*a[0]/2)
            c=stage(v+step*b[0]/2)
            d=stage(v+step*c[0])
            added=step/6*(a[0]+2*(b[0]+c[0])+d[0])
            given=step/6*(a[1]+2*(b[1]+c[1])+d[1])
            v+=added
            water.append(given)
            inlet.append(added+n*given)
        volumes.append(v)
        flow.append(math.fsum(water))
        supply.append(math.fsum(inlet))
    check(.15<=volumes[-1]/area<=3.90,'Invalid terminal depth')
    balance=math.fsum(supply)-n*math.fsum(flow)-(volumes[-1]-volumes[0])
    check(abs(balance)<1e-8,'Inconsistent integration')
    loss={t:1000*n*max(0.,10*target-math.fsum(flow[t:t+10])) for t in range(60,END,10)}
    return volumes,loss,dict(end_level_m=v/area,volume_sha256=identity(volumes),unmet_sha256=identity(loss),
                           mass_residual_m3=balance,unmet_l=math.fsum(loss.values()))


def recovery(loss,onset,end):
    clear=next((t for t in range(max(onset,1800),end-10,10)
                if loss[t]<.1 and loss[t+10]<.1),None)
    relapses=[] if clear is None else [t for t in range(clear+20,end,10) if loss[t]>=.1]
    return clear,relapses


def measure(spec,arms,rules,end):
    normal,standby=[arms[role][1] for role in ROLES]
    diff={k:standby[k]-normal[k] for k in range(60,end,10)}
    on=next(k for k,v in diff.items() if v>=.1)
    incremental,relapse=recovery(diff,on,end)
    absolute,again=recovery(standby,on,end)
    degraded=[[t,t+10] for t in diff if normal[t]>=.1]
    follow=range(incremental,incremental+300) if incremental is not None and incremental+300<=end else None
    clean=follow is not None and all(max(normal[t],standby[t])<.1 for t in follow[::10])
    state='complete_clean' if clean else 'not_observed' if follow is None else 'impaired'
    header=dict(abi='plantarena.passive.v1',port='instrument.reported',sample_period_s=1,
                semantic='stored_volume',unit='m3',scale=spec['capacity_m3'])
    values={k:v[0][:end] for k,v in arms.items()}
    monitors={}
    for key,rule in rules.items():
        positives={r:passive_readback._positive(rule['rules']['stored_volume'],stream,spec['capacity_m3'])
                   for r,stream in values.items()}
        trace={r:[[t,t,float(t in active)] for t in range(end)] for r,active in positives.items()}
        result=passive_readback.inspect(rule,header,values,trace,warmup=60,threshold=.5,grid=10,
                  events=[[360,incremental,on]],excluded=degraded)
        cases=result['arms'][1]
        monitors[key]=dict(eligible=result['eligible'],reasons=result['reasons'],timely=bool(cases['timely']),
            occupied_clean_s=sum(m['occupied'] for m in result['arms']),
            clean_s=sum(m['clean'] for m in result['arms']),
            alarm_after_recovery_300_s=sum(t in positives['case'] for t in follow) if clean else None,
            first_alarm_s=cases['starts'][0] if cases['starts'] else None)
    return dict(onset_s=on,incremental_clear_s=incremental,absolute_clear_s=absolute,
                baseline_impaired_s=10*len(degraded),first_baseline_impairment_s=degraded[0][0] if degraded else None,
                case_last_shortage_l=standby[end-10],reference_last_shortage_l=normal[end-10],
                extra_l=math.fsum(diff.values()),incremental_relapse_s=relapse,absolute_relapse_s=again,
                clearance_followup=state,monitors=monitors)


def run_pair(entry,raw,rules,step):
    spec=entry['spec']
    expected=next(z for z in raw['levels'] if z['step_s']==step)
    arms={}
    for k in ROLES:
        first=ref.solve(spec,k=='case',step)
        check(identity(first['storage_m3'])==expected['arms'][k]['storage_digest'] and
              identity(first['delivery_m3_s'])==expected['arms'][k]['delivery_digest'],'Prefix changed')
        arms[k]=extend(spec,first,step)
    early=measure(spec,arms,rules,3600)
    check(early['onset_s']==entry['onset_s'] and early['incremental_clear_s']==entry['recovery_s'],
          'Reference changed first-hour labels')
    for key,v in early['monitors'].items():
        check(all(entry['monitors'][key][label]==v[label] for label in ['eligible','timely']),
              'Reference changed primary decisions')
    full=measure(spec,arms,rules,END)
    return dict(step_s=step,initial=early,extended=full,arms={k:v[-1] for k,v in arms.items()})


def status(a):
    return [a[k] for k in ('onset_s','incremental_clear_s','absolute_clear_s','baseline_impaired_s',
            'incremental_relapse_s','absolute_relapse_s','clearance_followup')]+[
            [x['eligible'],x['timely'],x['alarm_after_recovery_300_s']] for x in a['monitors'].values()]


def run():
    config=POLICY.read_bytes().replace(b'\r\n',b'\n')
    check(hashlib.sha256(config).hexdigest()==POLICY_PIN,'New design required')
    policy=json.loads(config)
    check(policy['steps']==[1,.25] and policy['end_s']==END and policy['restore_observations_s']==300,
          'Unexpected comparison limits')
    initial=RECORD/'reference01.json'
    check(digest(initial)==ODE and digest(RECORD/'summary.json')==PRIMARY,'Unknown source')
    previous=read(initial)
    source=read(RECORD/'summary.json')
    check(hashlib.sha256(Path(ref.__file__).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==
          previous['reference_sha256'],'Reference changed')
    with zipfile.ZipFile(RECORD/'elevated01.zip') as z:
        body=z.read('plan.json')
        check(hashlib.sha256(body).hexdigest()==policy['primary_plan_sha256'] and
              hashlib.sha256(z.read('receipt.json')).hexdigest()==policy['primary_receipt_sha256'],'Wrong inputs')
        rules=json.loads(body)['rules']
    rows=[]
    for original,raw in zip(source['rows'][:24],previous['rows'],strict=True):
        match=original['id']
        check(match==raw['id'] and original['spec']==raw['spec'],'Unmatched source')
        try:
            steady=equilibrium(original['spec'])
            comparison=[run_pair(original,raw,rules,dt) for dt in policy['steps']]
            a,b=[r['extended'] for r in comparison]
            record=dict(id=match,spec=original['spec'],steady=steady,results=comparison,
                         outcomes_stable=status(a)==status(b),extra_l_step_difference=b['extra_l']-a['extra_l'])
        except (ValueError,IndexError,KeyError,ArithmeticError,StopIteration) as exc:
            record=dict(id=match,error=type(exc).__name__,reason=str(exc))
        rows.append(record)
        print(match,record.get('reason','observed'),flush=True)
    return dict(version='plantarena.gravity.extension.v1',policy_sha256=POLICY_PIN,source=ODE,rows=rows,
          all_completed=all('results' in r for r in rows),admitted=False,formal_rank=None,
          scope='Four-hour reference projections from the same model, not new native runs or field data. '
                'Original eligibility and recovery verdicts remain unchanged. Extra clean burden is supplementary.')


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--output',required=True,type=Path)
    path=cli.parse_args().output
    check(not path.exists(),'New output required')
    result=run()
    with path.open('x',encoding='utf-8',newline='\n') as f:
        json.dump(result,f,indent=2,allow_nan=False)
        f.write('\n')
    print(json.dumps(dict(sha256=digest(path),all_completed=result['all_completed'])))
    sys.exit(0 if result['all_completed'] else 3)
