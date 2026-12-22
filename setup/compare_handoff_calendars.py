"""Reconstruct two fixed production calendars on the registered development captures."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo import scheduled as study
from sim.profile_demo.study_fairness import check, digest, read, identity, inventory

EV=ROOT/'docs/evidence/plantarena-schedule-20261222'
PIN='f9c5f2b06c90c2b398e88a790e357c7d0eca1826fb3625fb21fae751d8ed7e42'
ARMS=('reference','case')


def collapse(rows):
    require_count=len(rows)
    good=[x for x in rows if x['status']=='verified']
    summary=dict(planned=require_count,verified=len(good),incomplete=require_count-len(good),
                 package_generations_per_arm=sum(x['jobs'] for x in good),
                 observed_primary_misses=sum(len(x['primary_new_misses']) for x in good),
                 propagation_pairs=sum(bool(x['propagated']) for x in good),
                 earlier_divergence_pairs=sum(bool(x['pre_target_differences']) for x in good),
                 per_cadence={})
    for key in ('4347','4500'):
        clocks=[x['schedules'][key] for x in good]
        summary['per_cadence'][key]=dict(
            new_misses=sum(len(x['new_misses']) for x in clocks),
            pairs_with_new_miss=sum(bool(x['new_misses']) for x in clocks),
            pairs_with_reference_miss=sum(bool(x['reference_misses']) for x in clocks),
            additional_missed_generations=sum(len(x['only_fixed']) for x in clocks),
            missing_by_plan_end=sum(x['extra_at_plan_end'] for x in clocks),
            unresolved_pairs=sum(x['end_packages']>0 for x in clocks))
    summary['changed_miss_set_pairs']=sum(
        x['schedules']['4347']['new_misses']!=x['schedules']['4500']['new_misses'] for x in good)
    return summary


def evaluate(job, pin, policy):
    folder=ROOT/job
    check(digest(folder/'manifest.json')==pin, 'Unexpected historical recording pin')
    source=read(folder/'manifest.json')
    check(source['status']=='complete' and source['stored_pair'] is True and
          inventory(folder,'manifest.json')==source['outputs'], 'Native inventory differs')
    cfg=read(folder/'case/campaign.json')
    native=cfg['handoff_study']
    seed=cfg['plant_seed']
    n=cfg['jobs']
    index=native['delay_generation']
    captures=[source['outputs'][k+'/native/server/part_trace.jsonl'] for k in ARMS]
    check(len(set(captures))==2, 'Same trajectory on both arms')
    row=dict(status='verified',source=job,source_manifest_sha256=pin,pair_trace_sha256=identity(captures),
             trace_sha256=captures,jobs=n,seed=seed,target=index,hold_s=native['hold_s'],schedules={})
    for cadence in policy['cadence_ticks']:
        request=dict(brief=f'Monitor robot handoff of {n} packages.',delay_generation=index,seed=seed,
                     hold_s=native['hold_s'],first_due_s=policy['first_due_tick']/60,cadence_s=cadence/60,
                     propagation_tolerance_s=policy['tolerance_ticks']/60)
        plan=study.plan(request)
        check(plan['status']=='ready','Workload request could not be resolved')
        profile=plan['study']['executable']['handoff']['base']['profile']
        for role in ARMS:
            stored=read(folder/(role+'/campaign.json'))
            settings=study.BASE.study.HandoffSettings.from_objects(profile['objects'])
            check(settings.campaign(role=='case')==stored,'Workload differs from the original campaign')
        witness=study.from_witness(folder,plan['study'],plan['calendar'])
        physical=study.calendar_review.inspect(folder,policy['first_due_tick'],cadence,policy['tolerance_ticks'])
        study.BASE.same(witness,physical,'Calendar arithmetic')
        a,z=physical['reference'],physical['case']
        service=[sum(r['observed_export_s']>r['observed_due_s'] for r in x['jobs']) for x in (a,z)]
        report=study.explain(physical,dict(reference=service[0],candidate=service[1],excess=service[1]-service[0]))
        change=[r['export_tick']-l['export_tick'] for l,r in zip(a['jobs'],z['jobs'],strict=True)]
        comparison=dict(primary_new_misses=report['primary_new_misses'],
                        propagated=report['propagated_generations'],export_shifts_ticks=change,
                        pre_target_differences=[i+1 for i,x in enumerate(change[:index-1]) if x],
                        output_gap_ticks=physical['output_deficit']['area_package_ticks'])
        if row['schedules']:
            check(all(row[k]==v for k,v in comparison.items()),'Calendar affected physical record')
        row.update(comparison)
        row['schedules'][str(cadence)]=dict(plan_id=plan['plan_id'],ledger_sha256=identity(physical),
            reference_misses=[r['generation'] for r in a['jobs'] if r['lateness_ticks']>0],
            new_misses=report['fixed_new_misses'],only_fixed=report['missed_only_under_fixed'],
            reference_area_ticks=a['deficit']['area_package_ticks'],case_area_ticks=z['deficit']['area_package_ticks'],
            end_packages=z['deficit']['end_packages'],extra_at_plan_end=physical['missing_at_last_due_delta'])
    return row


def run():
    check(digest(EV/'scope.json')==PIN,'Scope drift')
    scope=read(EV/'scope.json')
    study.BASE.same(study.sources(),scope['sources'],'Implementation')
    rows=[]
    for job,pin in zip(scope['ordinal_positions'],scope['source_manifests'],strict=True):
        try:
            row=evaluate(job,pin,scope)
        except Exception as exc:
            row=dict(status='incomplete',source=job,reason=repr(exc))
        rows.append(row)
        print(len(rows),job,row['status'],row.get('reason',''),flush=True)
    good=[r for r in rows if r['status']=='verified']
    counts=Counter(x for r in good for x in r['trace_sha256'])
    cohorts=defaultdict(list)
    for row in good:
        key=(row['jobs'],row['target'],row['hold_s'])
        cohorts[key].append(row)
    return dict(version='plantarena.calendar_panel.v1',scope=PIN,reader=digest(Path(__file__)),
                summary=collapse(rows),rows=rows,distinct_arm_traces=len(counts),
                repeated_arm_traces={k:v for k,v in counts.items() if v>1},
                distinct_pairs=len({x['pair_trace_sha256'] for x in good}),
                seeds=sorted(set(x['seed'] for x in good)),workloads=len(cohorts),
                cohorts=[dict(jobs=key[0],target=key[1],hold_s=key[2],seeds=[x['seed'] for x in values],
                              summary=collapse(values)) for key,values in sorted(cohorts.items())],
                new_physical_runs=0,detector_executions=0,
                scope_note='Repeated historical settings are retained. No independent topology samples or population inference.',
                formal_rank=None,admitted=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    check(not args.output.exists(),'Use a new audit path')
    report=run()
    with args.output.open('x',encoding='utf8',newline='\n') as out:
        json.dump(report,out,indent=2,allow_nan=False)
        out.write('\n')
    print(report['summary'],digest(args.output))
    if report['summary']['incomplete']:
        raise SystemExit(1)
