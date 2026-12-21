"""Summarize verified service ledgers and separate sensor, decision and accounting effects."""
import argparse
from pathlib import Path
from statistics import median

from .pilot_profile import load, put, sha
from .schedule_metrics import HZ, backlog, ceil_grid, require


def late(times, deadlines):
    return [t > d for t,d in zip(times, deadlines, strict=True)]


def rates_for_pair(row, rate):
    period,phase = rate['period'],rate['phase']
    arms=rate['arms']
    observed=[a['observed_output'] for a in arms]
    raw=row['raw_output']
    due=row['plans']['fixed']['due']
    planned=[due,due]
    results={'period_ticks':period,'phase_ticks':phase,'hz':HZ/period}
    for key in ('frozen','time_scaled'):
        matched=arms[1][key]['match']
        misses=row['plans']['fixed']['new_misses']
        results[key]=dict(hit=matched is not None,alarm_tick=matched,
            lead_s=(due[misses[0]-1]-matched)/HZ if matched is not None and misses else None,
            false_starts=sum(a[key]['false_starts'] for a in arms),
            clean_positive_ticks=sum(a[key]['clean_positive_ticks'] for a in arms),
            clean_ticks=sum(a[key]['clean_ticks'] for a in arms),
            starts_before_event=sum(t<row['window'][0] for t in arms[1][key]['starts']) if row['window'] else 0)
    for name,schedules in [('absolute',planned),('relative',row['relative_due'])]:
        outcomes=[]
        for i,deadlines in enumerate(schedules):
            truth=late(raw[i],deadlines)
            sampled=late(observed[i],deadlines)
            rounded=late([ceil_grid(t,period,phase) for t in raw[i]],
                         [ceil_grid(d,period,phase) for d in deadlines])
            outcomes.append({'native':sum(truth),'sampled':sum(sampled),'rounded':sum(rounded),
                'sampled_fp':sum(b and not a for a,b in zip(truth,sampled)),
                'sampled_fn':sum(a and not b for a,b in zip(truth,sampled)),
                'rounding_flips':sum(a!=b for a,b in zip(truth,rounded))})
        results[name]=outcomes
    results['coarse_output_gap_ticks']=backlog(*observed,row['end'])['area_package_ticks']
    results['case_sampled_tardiness_ticks']=sum(max(0,t-d) for t,d in zip(observed[1],due))
    results['absolute_error_ticks']=sum(abs(t-o) for i in range(2) for t,o in zip(raw[i],observed[i]))
    return results


def pair_metrics(tag,row):
    raw=row['raw_output']
    attempt=row['attempt']
    j=attempt['generation']-1
    fixed=row['plans']['fixed']
    reference,case=raw
    relative=row['relative_due']
    historical=[[ceil_grid(t,HZ)>ceil_grid(d,HZ) for t,d in zip(arm,deadline)]
                for arm,deadline in zip(raw,relative)]
    native=[late(arm,deadline) for arm,deadline in zip(raw,relative)]
    new_misses=fixed['new_misses']
    shifts=row['delta_ticks']
    downstream=shifts[j+1:]
    since_hold=row['output_gap_since_hold']
    details={'tag':tag,'seed':attempt['seed'],'jobs':attempt['jobs'],'index':j+1,'hold_s':attempt['hold_s'],
        'absolute_misses':new_misses,'downstream_misses':[k for k in new_misses if k>j+1],
        'historical_relative':[sum(v) for v in historical],'raw_relative':[sum(v) for v in native],
        'absolute':[sum(x>0 for x in fixed[k]) for k in ('ref_lateness','case_lateness')],
        'target_shift_s':shifts[j]/HZ,'target_tardiness_s':max(0,fixed['case_lateness'][j])/HZ,
        'target_due_s':fixed['due'][j]/HZ,'downstream_shifts_s':[s/HZ for s in downstream],
        'following':len(downstream),'propagated':len(row['downstream_delayed']),
        'downstream_positive_package_s':row['downstream_positive_ticks']/HZ,
        'pretarget_positive_package_s':sum(max(0,x) for x in shifts[:j])/HZ,
        'paired_gap_package_s':row['output_gap']['area_package_ticks']/HZ,
        'paired_since_hold_package_s':since_hold['area_package_ticks']/HZ if since_hold else None,
        'recovery_from_hold_s':(since_hold['last_clear_tick']-row['hold'][0])/HZ
        if since_hold and since_hold['last_clear_tick'] is not None else None,
        'paired_end_shortfall':row['output_gap']['end_packages'],
        'paired_peak_shortfall':row['output_gap']['peak_packages'],
        'last_finish_shift_s':(case[-1]-reference[-1])/HZ,
        'plan_end_shortfall':fixed['missing_at_plan_end'],
        'sensitivity_misses':row['plans']['sensitivity']['new_misses'],
        'case_tardiness_package_s':fixed['case_backlog']['area_package_ticks']/HZ,
        'additional_tardiness_package_s':(fixed['case_backlog']['area_package_ticks']-fixed['ref_backlog']['area_package_ticks'])/HZ,
        'sensitivity_tardiness_package_s':row['plans']['sensitivity']['case_backlog']['area_package_ticks']/HZ,
        'rates':[rates_for_pair(row,rate) for rate in row['rates']]}
    return details


def rate_summary(pairs,index):
    rates=[pair['rates'][index] for pair in pairs]
    summary={k:rates[0][k] for k in ('period_ticks','phase_ticks','hz')}
    for key in ('frozen','time_scaled'):
        vals=[r[key] for r in rates]
        clean=sum(v['clean_ticks'] for v in vals)
        starts=sum(v['false_starts'] for v in vals)
        leads=[v['lead_s'] for v in vals if v['lead_s'] is not None]
        summary[key]=dict(hits=sum(v['hit'] for v in vals),timely=sum(l>0 for l in leads),
            median_lead_s=median(leads) if leads else None,clean_seconds=clean/HZ,
            false_starts=starts,false_starts_per_hour=starts*3600*HZ/clean if clean else None,
            clean_fraction=sum(v['clean_positive_ticks'] for v in vals)/clean if clean else None)
    for endpoint in ('absolute','relative'):
        summary[endpoint]=[{key:sum(r[endpoint][i][key] for r in rates)
                            for key in rates[0][endpoint][i]} for i in range(2)]
    summary['mean_abs_release_error_s']=sum(r['absolute_error_ticks'] for r in rates)/(HZ*2*sum(p['jobs'] for p in pairs))
    summary['estimated_paired_gap_package_s']=sum(r['coarse_output_gap_ticks'] for r in rates)/HZ
    summary['estimated_tardiness_package_s']=sum(r['case_sampled_tardiness_ticks'] for r in rates)/HZ
    return summary


def summarize(folder):
    verification=load(folder/'verification.json')
    manifest=load(folder/'manifest.json')
    require(verification['passed'] and verification['manifest_sha256']==sha(folder/'manifest.json'),
            'Unverified or changed ledger')
    for name,digest in manifest['files'].items():
        require(sha(folder/name)==digest,'Modified ledger '+name)
    pairs=[pair_metrics(tag,load(folder/(tag+'.json'))) for tag in manifest['pairs']]
    aggregate={'pairs':len(pairs),'packages_per_arm':sum(p['jobs'] for p in pairs)}
    for k in ('historical_relative','raw_relative','absolute'):
        aggregate[k]=[sum(p[k][i] for p in pairs) for i in (0,1)]
    for k in ('absolute_misses','downstream_misses','sensitivity_misses'):
        aggregate[k]=sum(len(p[k]) for p in pairs)
    for k in ('following','propagated','plan_end_shortfall','paired_end_shortfall','paired_gap_package_s',
              'case_tardiness_package_s','additional_tardiness_package_s','sensitivity_tardiness_package_s',
              'downstream_positive_package_s','pretarget_positive_package_s'):
        aggregate[k]=sum(p[k] for p in pairs)
    aggregate['paired_peak_shortfall']=max(p['paired_peak_shortfall'] for p in pairs)
    aggregate['paired_since_hold_package_s']=sum(p['paired_since_hold_package_s'] or 0 for p in pairs)
    return {'source':manifest['archive'],'summary_code_sha256':sha(Path(__file__)),'totals':aggregate,'pairs':pairs,
            'sampling':[rate_summary(pairs,i) for i in range(len(pairs[0]['rates']))]}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path,help='Fresh output folder or an already verified ledger')
    parser.add_argument('--source',type=Path,help='Run scoring and the independent audit on this archive first')
    parser.add_argument('--policy',type=Path,help='Frozen handoff.schedule.v1 policy for this archive')
    args=parser.parse_args()
    if bool(args.source) != bool(args.policy):
        parser.error('Provide both --source and --policy, or supply an existing verified folder.')
    if args.source:
        from .schedule_metrics import run
        from .schedule_audit import verify
        source=args.source.resolve()
        run(source,args.policy,args.folder)
        put(args.folder/'verification.json',verify(source,args.folder,args.policy))
    data=summarize(args.folder)
    existing=args.folder/'summary.json'
    if existing.exists():
        require(load(existing)==data,'Previous summary differs. Use a fresh output directory.')
    else:
        put(existing,data)
    print(data['totals'])


if __name__=='__main__':
    main()
