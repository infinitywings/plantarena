"""Make the evidence tables and figure from independently audited runs only."""
import argparse
import csv
import json
import os
from pathlib import Path
from .pilot_profile import load, sha, put
from .lineage_audit import run as recheck

def check(ok,msg):
    if not ok:raise ValueError(msg)


def dump_csv(path,rows):
    with path.open('x',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def seconds(v):
    return round(v/60,6) if v is not None else None


def assemble(root,output,folders):
    output.mkdir(parents=True,exist_ok=False)
    per_job=[]
    comparisons=[]
    propagation=[]
    readings=[]
    source={}
    total=0
    for folder,analysis in folders:
        group=root/folder
        ledger=group/analysis
        verified=load(ledger/'verified.json')
        for rel,expected in verified['inputs'].items():
            check(sha(group/rel)==expected,rel)
        for rel,expected in verified['outputs'].items():
            check(sha(ledger/rel)==expected,rel)
        for rel,expected in verified['code'].items():
            check(sha(Path(__file__).parent/rel)==expected,rel)
        check(sha(group/'profile.json')==verified['profile'] and sha(root/'protocol.json')==verified['protocol'] and
              sha(root/'inspection_dwell.py')==verified['detector'],'Input policy or instrument changed')
        check(sha(ledger/'pilot/manifest.json')==verified['pilot'],'Pilot identity')
        check(load(ledger/'audit.json')==json.loads(json.dumps(recheck(group,ledger))),'Recheck differs')
        source[folder]={'directory':analysis,'verified_sha256':sha(ledger/'verified.json')}
        result=load(ledger/'lineage.json')
        report=load(ledger/'pilot/evaluation.json')
        arms={arm:load(ledger/(arm+'.json')) for arm in ['reference',*result]}
        ref=arms['reference']
        for name,arm in arms.items():
            raw=load(ledger/'audit.json')['arms'][name]
            total+=len(arm['jobs'])
            readings.append(dict(group=folder,arm=name,seed=arm['seed'],jobs=len(arm['jobs']),
                end_s=seconds(arm['end']),origin_s=seconds(arm['epoch']),active_cip_samples=arm['active_cip_samples'],
                live_plant_samples=arm['live_plant_samples'],alarm_starts_s=' '.join(str(seconds(s)) for s in arm['monitor']['starts']),
                false_starts=arm['monitor']['false_starts'],clean_s=seconds(arm['monitor']['clean_ticks']),
                clean_positive_s=seconds(arm['monitor']['clean_positive_ticks']),mass_residual_kg=raw['residual'][0],
                tracer_residual_kg=raw['residual'][1],energy_residual_J=raw['residual'][2],
                original_items=raw['verified_items'],good_kg=sum(q['good_kg'] for q in arm['jobs'])))
            for job in arm['jobs']:
                due=4500+(job['generation']-1)*4347
                for m in job['members']:
                    per_job.append(dict(group=folder,arm=name,job=job['job'],generation=job['generation'],item=m['item'],
                        line=m['line'],recipe=m['recipe'],kg=m['kg'],fraction=m['share'],conforming=m['good'],
                        historical_order_s=seconds(m['line_due']),admission_s=seconds(m['enqueued']),claim_s=seconds(job['born']),
                        physical_output_s=seconds(job['output']),commit_s=seconds(job['acknowledged']),
                        client_s=seconds(job['client_observed']),due_s=seconds(due),tardy_s=seconds(max(0,job['output']-due)),
                        batch_lineage_kg=json.dumps(m['lineage_kg'],sort_keys=True)))
        for name,v in result.items():
            arm=arms[name]
            st=v['first_group_stages']['difference']
            wanted=v['first_group_generation']-1
            f=arm['jobs'][wanted]
            r=ref['jobs'][wanted]
            cip0={q['identity']:q['at'] for q in ref['exploratory'] if q['event']=='cip_started'}
            cip1={q['identity']:q['at'] for q in arm['exploratory'] if q['event']=='cip_started'}
            common=sorted(cip0.keys() & cip1.keys(),key=cip0.get)
            row=dict(group=folder,seed=arm['seed'],jobs=len(arm['jobs']),contrast=name,
                first_new_job=f['job'],first_new_items=' '.join(v['first_group']),observed_generation=wanted+1,
                active_hold_s=seconds(arm['hold'][0]) if arm['hold'] else None,
                initial_full_extension_s=seconds(st['slot_available']),
                queue_full_window_change_s=seconds(v['queue_full_ticks_since_hold'][1]-v['queue_full_ticks_since_hold'][0]),
                member1_lag_s=seconds(v['first_group_enqueue_shifts'][0]),member2_lag_s=seconds(v['first_group_enqueue_shifts'][1]),
                queue_wait_change_s=seconds(st['queue_wait']),physical_handling_change_s=seconds(st['handling']),
                ref_output_s=seconds(r['output']),output_s=seconds(f['output']),output_lag_s=seconds(v['first_group_output_shift']),
                new_group_commit_lag_s=seconds(v['first_group_ack_shift']),last_output_lag_s=seconds(v['jobs'][-1]['output_shift']),
                fixed_new_misses=len(v['incremental_misses']),pilot_excess_misses=report['outcome']['excess'] if name=='case' else None,
                alarm_s=seconds(v['alarm_tick']),warning_s=seconds(v['alarm_lead_to_first_miss']),
                clean_pass=v['clean_pass'],false_starts=v['false_starts'],cumulative_gap_package_s=seconds(v['gap']['area_package_ticks']),
                peak_gap=v['gap']['peak_packages'],scenario_backlog_package_s=seconds(v['candidate_backlog']['area_package_ticks']),
                deadline_good_ref=v['good_counts_at_plan'][0],deadline_good_other=v['good_counts_at_plan'][1],
                cutoff_good_ref=v['good_counts_at_cutoff'][0],cutoff_good_other=v['good_counts_at_cutoff'][1],
                timing_status=v['recovery']['status'],first_recovery_confirmation=v['recovery']['confirmation_job'],
                first_matching_cip=common[0] if common else None,first_matched_cip_shift_s=seconds(cip1[common[0]]-cip0[common[0]]) if common else None)
            comparisons.append(row)
            for j,detail in enumerate(v['jobs']):
                propagation.append(dict(group=folder,contrast=name,generation=j+1,job=detail['job'],members=' '.join(detail['members']),
                    deadline_s=seconds(detail['due']),ref_s=seconds(ref['jobs'][j]['output']),candidate_s=seconds(arm['jobs'][j]['output']),
                    release_lag_s=seconds(detail['output_shift']),claim_lag_s=seconds(detail['claim_shift']),
                    acknowledgement_lag_s=seconds(detail['ack_shift']),member1_admission_lag_s=seconds(detail['enqueued_shift'][0]),
                    member2_admission_lag_s=seconds(detail['enqueued_shift'][1]),new_miss=detail['incremental'],
                    member_mass_change_kg=detail['mass_change_kg']))
    dump_csv(output/'comparisons.csv',comparisons)
    dump_csv(output/'members.csv',per_job)
    dump_csv(output/'arms.csv',readings)
    dump_csv(output/'jobs.csv',propagation)
    summary=dict(arms=len(readings),jobs=total,item_appearances=len(per_job),
                 clean_s=sum(r['clean_s'] for r in readings),false_starts=sum(r['false_starts'] for r in readings),
                 positive_clean_s=sum(r['clean_positive_s'] for r in readings),
                 max_absolute_residual={k:max(abs(v[k]) for v in readings) for k in ['mass_residual_kg','tracer_residual_kg','energy_residual_J']},
                 results=comparisons,sources=source)
    put(output/'summary.json',summary)
    return summary,propagation


def chart(output,summary,propagation):
    os.environ.setdefault('MPLCONFIGDIR',str(output/'.plot_cache'))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    ink='#102e42'
    muted='#475e72'
    red='#b94520'
    teal='#00746d'
    blue='#3a659c'
    plt.rcParams.update({'font.family':'DejaVu Sans','text.color':ink,'axes.labelcolor':muted,
                         'xtick.color':muted,'ytick.color':muted,'font.size':10,'axes.spines.top':False,
                         'axes.spines.right':False,'axes.spines.left':False,'axes.spines.bottom':False})
    fig=plt.figure(figsize=(13.2,7.1),facecolor='white')
    fig.text(.057,.933,'PLANTARENA    /    DELIVERY STUDY                                      CIPPlant   +   Isaac Sim   +   ROS2',
             color=teal,size=10,weight='bold')
    fig.text(.057,.862,'How far does a 13-second pickup delay travel?',weight='bold',size=23)
    fig.text(.057,.813,'All time differences use the matched normal run. Each robot job carries two items from a 12-slot FIFO queue.',size=12,color=muted)
    left=fig.add_axes([.07,.26,.41,.414])
    right=fig.add_axes([.581,.26,.371,.414])
    fig.text(.057,.723,'A   |   Stable delivery across successive jobs',weight='bold',size=13)
    fig.text(.561,.723,'B   |   First new pair, from queue to delivery',weight='bold',size=13)
    palette={201:teal,202:blue,203:'#7a5098'}
    for row in summary['results']:
        path=[v for v in propagation if v['group']==row['group'] and v['contrast']==row['contrast']]
        xs=[p['generation'] for p in path]
        ys=[p['release_lag_s'] for p in path]
        c=palette[row['seed']]
        if row['contrast']=='repeat':
            left.plot(xs,ys,color=c,lw=1.2,linestyle=':',alpha=.86)
        elif row['jobs']>8:
            left.plot(xs,ys,color=red,marker='D',ms=4,lw=1.9,label='201 extended')
        else:
            left.plot(xs,ys,color=c,marker='o',ms=3.6,lw=1.55,label=str(row['seed']))
    left.axvspan(7.75,8.25,color='#e7ebf3',zorder=-3)
    left.axhspan(-1,1,color='#edf6f3',zorder=-4)
    left.set_xlabel('Robot job in the live window',labelpad=9)
    left.set_ylabel('Output lag (s)',labelpad=5)
    left.set_xticks(range(1,max(q['generation'] for q in propagation)+1))
    left.yaxis.set_major_locator(MaxNLocator(6))
    left.legend(frameon=False,loc='center left',ncol=2,fontsize=9.5)
    main=[r for r in summary['results'] if r['contrast']=='case' and r['jobs']==8]
    labels=['Queue free','Both items in','Stable output','Confirmed']
    for i,(key,color) in enumerate([('initial_full_extension_s',blue),('member2_lag_s',teal),
                                   ('output_lag_s',red),('new_group_commit_lag_s',ink)]):
        points=[r[key] for r in main]
        for j,r in enumerate(main):
            y=3-i+(j-(len(main)-1)/2)*.17
            right.plot([0,r[key]],[y,y],color=color,lw=2,alpha=.4)
            right.scatter(r[key],y,color=color,s=22)
        right.text(max(points)+.38,3-i,f'{min(points):.2f}–{max(points):.2f}',va='center',size=10,weight='bold')
    right.set_xlim(0,max(r['output_lag_s'] for r in main)+5.6)
    right.set_yticks([3,2,1,0],labels)
    right.set_xlabel('Observed shift in the eight-job pairs (s)',labelpad=9)
    for a,axis in [(left,'y'),(right,'x')]:
        a.grid(axis=axis,color='#dfe6eb',linewidth=.7)
        a.tick_params(length=0,pad=5)
        a.set_axisbelow(True)
    fig.text(.057,.148,'Solid lines show delay cases. Dotted lines show normal repeats.',color=muted,size=10)
    fig.text(.057,.11,'Job 8 carries the first new pair. Shading marks ±1 s and job 8.',color=muted,size=10)
    fig.text(.561,.148,'Dots represent paired runs. Text gives the observed range.',color=muted,size=10)
    fig.text(.561,.11,'The two endpoints separate stable support from confirmation.',color=muted,size=10)
    fig.text(.057,.035,'The unit of comparison is a matched campaign. Repeated jobs and the longer seed 201 run do not add independent seeds.',size=9.6,color=muted)
    fig.savefig(output/'propagation.png',dpi=155)
    plt.close(fig)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('root',type=Path)
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--groups',nargs='*',help='For an interim release, supply group names')
    cfg=ap.parse_args()
    plan=load(cfg.root/'protocol.json')
    names=[f"s{v['seed']}_n{v['n']}" for v in plan['runs']]
    groups=[(n,'analysis') for n in (cfg.groups or names)]
    results,series=assemble(cfg.root,cfg.output,groups)
    chart(cfg.output,results,series)
    print('Reported arms',results['arms'],'jobs',results['jobs'])
