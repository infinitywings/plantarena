"""Independently reconstruct robustness verdicts from archived service evidence and clocks."""
import argparse
from collections import defaultdict
from fractions import Fraction
import math
from pathlib import Path

from . import schedule_audit
from .pilot_audit import inspect_water
from .pilot_profile import load, put, sha


def check(test, message):
    if not test:
        raise ValueError(message)


def robot_witnesses(base, cohort, spec):
    directory = base / 'handoff_schedule_metrics_20261212/results' / cohort
    check(sha(directory/'manifest.json') == spec['manifest_sha256'][cohort], 'Robot archive identity')
    manifest = load(directory/'manifest.json')
    source = base / manifest['archive']
    # This second reader rebuilds original identities, delivery times and every score from raw poses.
    receipt = schedule_audit.verify(source, directory, directory/'policy.json')
    check(receipt['pairs']==spec['cohorts'][cohort], 'Invalid native roster')
    data = {tag:load(directory/(tag+'.json')) for tag in manifest['pairs']}
    return data,receipt


def robot_case(raw, settings, spec):
    cadence = settings['cadence_ticks']
    meter = settings['meter']
    missed = []
    for ordinal in range(len(raw['identities'])):
        deadlines = [row[ordinal] for row in raw['relative_due']]
        if cadence is not None:
            deadlines = [spec['first_due_ticks']+ordinal*cadence]*2
        times = [arm[ordinal] for arm in raw['raw_output']]
        if meter=='witness_1hz':
            observation = next(x for x in raw['rates'] if x['period']==60 and x['phase']==0)
            times = [a['observed_output'][ordinal] for a in observation['arms']]
        if meter=='ceil_1s':
            times = [math.ceil(t/60)*60 for t in times]
            deadlines = [math.ceil(d/60)*60 for d in deadlines]
        if times[0] <= deadlines[0] and times[1] > deadlines[1]:
            missed.append((ordinal+1,deadlines[1]))
    rate = next(x for x in raw['rates'] if 60/x['period']==settings['hz']
                and x['phase']/x['period']==settings['phase_fraction'])
    return missed,[arm['frozen'] for arm in rate['arms']]


def water_witnesses(base, spec):
    import wntr
    from wntr.epanet.io import BinFile
    root = base / 'handoff_profile_sweep_20261211/extended_regression'
    witnesses = {}
    snapshots = set()
    for name in spec['pairs']:
        pair = root/name
        objects = load(pair/'profile.json')['objects']
        # Read INP and binary fields, then check conservation and the original 10 s recovery rule.
        outcome,events,_,_ = inspect_water(pair,objects)
        original = load(pair/'evaluation.json')
        check(events==original['events'] and abs(outcome['excess']-original['outcome']['excess'])<1e-9,
              'Original EPANET outcome differs')
        warm, end = objects['scenario']['warmup_ticks'],objects['scenario']['end_tick']
        traces = []
        for arm in ('reference','case'):
            path = pair/arm
            model = wntr.network.WaterNetworkModel(str(path/'hydraulic.inp'))
            native = BinFile().read(str(path/'hydraulic.bin'), convergence_error=True)
            demand = model.get_node('CUSTOMER').base_demand
            cap = objects['testbed']['components'][3]['parameters']['capacity']['value']
            stock = (native.node['pressure']['BUFFER']*(cap/4)).tolist()[:end]
            delivered = native.node['demand']['CUSTOMER'].tolist()[:end]
            check(len(stock)==len(delivered)==end, 'Hydraulic evidence truncated')
            check(stock == load(path/'observations.json'), 'Binary inventory projection differs')
            traces.append((stock,delivered))
        signature=tuple(sha(pair/a/'hydraulic.bin') for a in ('reference','case'))
        check(signature not in snapshots, 'Duplicate hydraulic pair')
        snapshots.add(signature)
        if name=='normal':
            check(signature[0]==signature[1] and not events, 'Null arm is not matched')
        witnesses[name]=(warm,end,traces,demand,events[0][:2] if events else [])
    return witnesses


def water_case(evidence,settings):
    warm,end,traces,demand,window=evidence
    grid=settings['bin_s']
    budget=demand*(end-warm)*settings['budget_bp']/10000
    cumulative=[0.,0.]
    onset=None
    for stop in range(warm+grid,end+1,grid):
        for i,(_,delivery) in enumerate(traces):
            loss=sum(demand-v for v in delivery[stop-grid:stop])
            cumulative[i]+=max(0.,loss)
        if onset is None and cumulative[1]-cumulative[0]>budget:
            onset=stop
    period=round(1/settings['hz'])
    phase=round(period*settings['phase_fraction'])
    metrics=[]
    for i,(values,_) in enumerate(traces):
        scores=[]
        for t in range(phase,end,period):
            before=t-30*period
            score=max(0,values[before]-values[t])*1000/(60*period) if before>=0 else 0.
            scores.append((t,score))
        positive=set()
        for t,v in scores:
            if t>=warm and v>0.5:
                positive.update(range(t,min(t+period,end)))
        clean=set(range(next(t for t,_ in scores if t>=warm),end))
        if i and window:
            clean.difference_update(range(*window))
        starts=[t for t in sorted(positive) if t-1 not in positive and t-2 not in positive]
        metrics.append(dict(starts=starts,clean_ticks=len(clean),clean_positive_ticks=len(clean&positive),
                            false_starts=len(clean.intersection(starts))))
    return onset, (cumulative[1]-cumulative[0])*1000, budget*1000, metrics


def verify_cell(row,data,protocol,robot):
    scale=60 if robot else 1
    settings=row['settings']
    check([x['tag'] for x in row['cases']]==list(data), 'Missing or reordered pair in policy')
    effected, warned = [], []
    clean=positive=false=0
    for tag,case in zip(data,row['cases'],strict=True):
        if robot:
            missed,metrics=robot_case(data[tag],settings,protocol['robot'])
            check(case['new_misses']==[n for n,_ in missed], 'Incremental package IDs')
            onset=missed[0][1] if missed else None
            window=data[tag]['window']
        else:
            onset,litres,budget,metrics=water_case(data[tag],settings)
            check(abs(litres-case['excess_l'])<1e-8 and abs(budget-case['budget_l'])<1e-8,
                  'Water accounting mismatch')
            window=data[tag][-1]
        starts=metrics[1]['starts']
        check(case['starts_by_arm']==[arm['starts'] for arm in metrics], 'Alarm starts changed across policies')
        matches=[t for t in starts if window and window[0]<=t<window[1] and
                 (t<window[0]+60*scale or (onset is not None and t<=onset))]
        alarm=matches[0] if matches else None
        advance=None if onset is None or alarm is None else (onset-alarm)/scale
        timely=None if onset is None else advance is not None and advance>0
        check(case['effect']==(onset is not None) and case['onset_tick']==onset and
              case['matched_tick']==alarm and case['lead_s']==advance and case['timely']==timely,
              f'Effect or warning mismatch on {tag}')
        if onset is not None:
            effected.append(tag)
            if timely:
                warned.append(tag)
        for key,field in [('clean_ticks','clean_ticks'),('positive_ticks','clean_positive_ticks'),
                          ('false_starts','false_starts')]:
            check(case[key]==sum(m[field] for m in metrics), 'Unreconciled exposure')
        clean+=case['clean_ticks']
        positive+=case['positive_ticks']
        false+=case['false_starts']
    check(clean>0 and row['clean_s']==clean/scale and row['false_starts']==false and
          row['clean_fraction']==positive/clean and row['false_per_hour']==false*scale*3600/clean, 'Clean denominator')
    limits=protocol['limits']
    passed=(Fraction(false*scale*3600,clean)<=Fraction(str(limits['starts_per_clean_hour'])) and
            Fraction(positive,clean)<=Fraction(str(limits['positive_clean_fraction'])))
    full=bool(len(effected)==len(warned)) if effected else None
    qualified=passed and full if effected else None
    check(row['affected']==effected and row['timely']==warned and
          row['coverage']==(len(warned)/len(effected) if effected else None) and row['clean_pass']==passed
          and row['full_coverage']==full and row['qualified']==qualified,'Qualification mismatch')


def verify_edges(cells,summary):
    """Enumerate neighboring settings by grouping on all other coordinates."""
    candidates=defaultdict(list)
    for field in cells[0]['settings']:
        fibers=defaultdict(list)
        for i,c in enumerate(cells):
            fibers[tuple((k,v) for k,v in c['settings'].items() if k!=field)].append(i)
        for group in fibers.values():
            for i in group:
                for j in group:
                    if i>=j:
                        continue
                    a,b=cells[i],cells[j]
                    x,y=a['settings'][field],b['settings'][field]
                    check(x!=y,'Duplicate setting')
                    kind='calendar_vs_birth' if field=='cadence_ticks' and None in (x,y) else field
                    gap=1 if isinstance(x,str) or None in (x,y) else abs(x-y)
                    changed=[r['tag'] for r,s in zip(a['cases'],b['cases']) if r['effect']!=s['effect']]
                    warned=[r['tag'] for r,s in zip(a['cases'],b['cases']) if r['effect'] and s['effect']
                            and r['timely']!=s['timely']]
                    flips={'effect':bool(changed),'timely_same_affected_pair':bool(warned)}
                    for key in ('clean_pass','full_coverage','qualified'):
                        flips[key]=None not in (a[key],b[key]) and a[key]!=b[key]
                    for key,flip in flips.items():
                        if flip:
                            candidates[kind+'/'+key].append((gap,i,j,changed,sorted(warned)))
    check({k:len(v) for k,v in candidates.items()}==summary['edge_counts'],'Edge counts')
    check(set(candidates)==set(summary['witnesses']),'Missing witness')
    for key,edges in candidates.items():
        x=summary['witnesses'][key]
        best=min(edges)
        check((x['distance'],x['left'],x['right'],x['affected_change'],x['warning_change'])==best,
              'Nonminimal witness for '+key)
        check(x['setting_a']==cells[best[1]]['settings'] and x['setting_b']==cells[best[2]]['settings'],
              'Wrong witness coordinates')


def verify_summary(cells,summary):
    rosters=[set(c['affected']) for c in cells]
    check(sorted(set.intersection(*rosters))==summary['always_affected']
          and sorted(set.union(*rosters))==summary['ever_affected'], 'Impact intersection/union')
    counts={'cells':len(cells),'with_effect':sum(bool(c['affected']) for c in cells),
            'no_effect':sum(not c['affected'] for c in cells),
            'full_coverage':sum(c['full_coverage'] is True for c in cells),
            'passes_clean':sum(c['clean_pass'] for c in cells),
            'qualified':sum(c['qualified'] is True for c in cells)}
    check(all(summary[k]==v for k,v in counts.items()),'Summary counts')
    valid=[c['coverage'] for c in cells if c['coverage'] is not None]
    check(summary['worst_best_coverage']==([min(valid),max(valid)] if valid else None),'Coverage range')
    for i,first in enumerate(cells[0]['cases']):
        effects=[c['cases'][i] for c in cells if c['cases'][i]['effect']]
        warned=sum(x['timely'] for x in effects)
        check(summary['pairs'][first['tag']]==dict(cells=len(cells),affected=len(effects),timely=warned,
              effect_stable=len(effects) in (0,len(cells)),
              warning_stable=warned in (0,len(effects)) if effects else None),'Pair stability')
    verify_edges(cells,summary)


def verify_calendar(data, intervals, spec):
    reached = min(spec['cadence_ticks'])
    for segment in intervals:
        check(segment['start_tick']==reached and segment['stop_tick']>=reached,'Cadence interval gap')
        for step in range(reached,segment['stop_tick']+1):
            for tag,row in data.items():
                ref,case=row['raw_output']
                missed=[]
                for i,(a,b) in enumerate(zip(ref,case)):
                    first=spec['first_due_ticks']
                    if i==0:
                        failed=a<=first<b
                    else:
                        failed=math.ceil((a-first)/i)<=step<math.ceil((b-first)/i)
                    if failed:
                        missed.append(i+1)
                check(segment['late_by_pair'][tag]==missed,'Calendar switch point')
        reached=segment['stop_tick']+1
    check(reached==max(spec['cadence_ticks'])+1,'Incomplete calendar span')


def verify(base,folder,protocol_file):
    policy=load(protocol_file)
    manifest=load(folder/'manifest.json')
    check(sha(protocol_file)==manifest['protocol_sha256'] and policy==load(folder/'protocol.json'),'Protocol identity')
    check(sha(Path(__file__).with_name('robustness.py'))==manifest['reader_sha256'],'Reader identity')
    for name,digest in policy['water']['archives'].items():
        check(sha(base/name)==digest,'Changed source audit index')
    detector=base/'novice_claude_20261211/trials/round4/my_detector.py'
    check(sha(detector)==policy['water']['detector'],'Water detector identity')
    for file,digest in manifest['files'].items():
        check(sha(folder/file)==digest,'Output hash mismatch')
    summaries=load(folder/'summary.json')
    receipt={}
    for name in [*policy['robot']['cohorts'],'water']:
        robot=name!='water'
        spec=policy['robot' if robot else 'water']
        if robot:
            data,raw=robot_witnesses(base,name,spec)
            verify_calendar(data,load(folder/(name+'_cadences.json')),spec)
            options=[(cadence,meter,60/p,a/p) for cadence in spec['cadence_ticks']+([None] if spec['use_relative_control'] else [])
                     for meter in spec['meters'] for p,a in spec['period_phase_ticks']]
        else:
            data=water_witnesses(base,spec)
            raw={'binary_arms':2*len(data)}
            options=[(budget,grid,1/p,a/p) for budget in spec['budget_basis_points'] for grid in spec['bin_seconds']
                     for p,a in spec['period_phase_seconds']]
        cells=load(folder/(name+'.json'))
        check(len(set(options))==len(options) and options,'Empty or duplicate setting')
        coordinates=('cadence_ticks','meter','hz','phase_fraction') if robot else ('budget_bp','bin_s','hz','phase_fraction')
        check([tuple(c['settings'][k] for k in coordinates) for c in cells]==options,'Grid coverage differs')
        for row in cells:
            verify_cell(row,data,policy,robot)
        verify_summary(cells,summaries[name])
        receipt[name]=dict(verified_cells=len(cells),verified_pairs=len(data),checks=raw)
    return dict(passed=True,cohorts=receipt,audit_sha256=sha(Path(__file__)),manifest_sha256=sha(folder/'manifest.json'))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',type=Path,default=Path('outputs/profile_demo'))
    parser.add_argument('--protocol',type=Path,required=True)
    parser.add_argument('folder',type=Path)
    params=parser.parse_args()
    receipt=verify(params.base.resolve(),params.folder,params.protocol)
    put(params.folder/'audit.json',receipt)
    print(receipt)
