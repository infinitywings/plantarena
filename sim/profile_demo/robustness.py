"""Offline, paired policy sensitivity for the frozen robot and water pilots."""
import argparse
import csv
import hashlib
import math
from itertools import combinations, product
from pathlib import Path
from types import ModuleType

from .pilot_profile import load, put, sha
from .schedule_metrics import alarms, ceil_grid, require, verify_archive


ROBOT = 'handoff_schedule_metrics_20261212'
WATER = 'handoff_profile_sweep_20261211/extended_regression'
DETECTOR_ROOT = 'novice_claude_20261211/trials/round4'
WATER_DIGEST = '6d251f86cf1ca80e4c4985a6b0a93eec686ff381ba55a33fbdb753a94093ebd5'
ARMS = ('reference', 'case')


def load_water_detector(base):
    source = (base / DETECTOR_ROOT / 'my_detector.py').read_bytes()
    require(hashlib.sha256(source).hexdigest() == WATER_DIGEST, 'Unexpected water detector')
    module = ModuleType('water_drain')
    exec(compile(source, 'frozen_water.py', 'exec'), module.__dict__)
    return module


def detector_scores(detector, volumes, capacity, period, phase):
    """Release only inventory and the public clock, never an outcome or future frame."""
    header = {'abi': 'plantarena.passive.v1', 'port': 'instrument.reported', 'unit': 'm3',
              'semantic': 'stored_volume', 'sample_period_s': period, 'scale': capacity}
    state = detector.initialize(header)
    times = range(phase, len(volumes), period)
    scores = []
    for seq, t in enumerate(times, 1):
        frame = {'seq': seq, 'time_s': t, 'values': {'instrument.reported': volumes[t]}}
        value = detector.score(frame, state)
        require(type(value) in (float, int) and math.isfinite(value), 'Invalid water score')
        scores.append(value)
    return times, scores


def check_inputs(base, protocol):
    require(protocol['version'] == 'plantarena.robustness.v1', 'Unsupported protocol version')
    require(protocol['mode'] == 'offline_diagnostic', 'Offline diagnostics only')
    robot, water = protocol['robot'], protocol['water']
    require(set(robot['cohorts']) == {'primary','extension'}, 'Both robot cohorts required')
    require(bool(robot['meters']) and len(robot['meters'])==len(set(robot['meters'])) and
            set(robot['meters']) <= {'native','ceil_1s','witness_1hz'},'Invalid meter list')
    require(type(robot['first_due_ticks']) is int and robot['first_due_ticks']>0,'Invalid first due')
    require(all(n<=10000 for n in water['budget_basis_points']),'Invalid water service budget')
    require(water['pairs'] == ['water','wide','normal'], 'Missing or repeated water arm')
    for spec,key in ((robot,'period_phase_ticks'),(water,'period_phase_seconds')):
        clocks = spec[key]
        require(clocks and len({tuple(x) for x in clocks})==len(clocks) and
                all(type(step) is int and type(phase) is int and 0 <= phase < step for step,phase in clocks),
                'Invalid or duplicate clock')
    for levels in (robot['cadence_ticks'],water['bin_seconds'],water['budget_basis_points']):
        require(levels and len(set(levels))==len(levels) and all(type(n) is int and n>0 for n in levels),
                'Invalid or duplicate policy level')
    require(0 <= protocol['limits']['positive_clean_fraction'] <= 1 and
            protocol['limits']['starts_per_clean_hour'] >= 0, 'Invalid clean alarm budget')
    require(protocol['water']['detector'] == WATER_DIGEST, 'Water detector binding changed')
    for name, digest in protocol['water']['archives'].items():
        require(sha(base / name) == digest, 'Source index changed')
    archive = load(base/'novice_claude_20261211/archive_index.json')
    for relative in ('my_detector.py','pair/reference/scores.json','pair/case/scores.json'):
        require(sha(base/DETECTOR_ROOT/relative)==archive['trials/round4/'+relative], 'Round-four evidence changed')
    water_index = load((base / WATER).parent / 'archive_sha256.json')
    fingerprints = set()
    for name in protocol['water']['pairs']:
        folder = base / WATER / name
        manifest = load(folder/'manifest.json')
        require(sha(folder/'manifest.json') == water_index[f'extended_regression/{name}/manifest.json']
                and manifest['status'] == 'complete', 'Incomplete water capture')
        for file, digest in manifest['outputs'].items():
            require(sha(folder/file) == digest, f'Changed water evidence {name}/{file}')
        fingerprint = tuple(sha(folder / arm / 'hydraulic.bin') for arm in ARMS)
        require(fingerprint not in fingerprints, 'Repeated hydraulic pair')
        fingerprints.add(fingerprint)
    for name, count in protocol['robot']['cohorts'].items():
        directory = base / ROBOT / 'results' / name
        digest = sha(directory/'manifest.json')
        require(digest == protocol['robot']['manifest_sha256'][name], 'Unpinned robot ledger')
        manifest = load(directory/'manifest.json')
        policy = load(directory/'policy.json')
        require(policy['detector_sha256'] == protocol['robot']['detector'], 'Robot detector mismatch')
        require(verify_archive(base/manifest['archive'], policy) == manifest['pairs']
                and len(manifest['pairs']) == count, 'Missing native pairs')
        for file, file_digest in manifest['files'].items():
            require(sha(directory/file) == file_digest, f'Changed robot evidence {file}')
    require(protocol['water']['threshold'] == protocol['robot']['threshold'] == 0.5, 'Threshold changed')


def event_metrics(tag, clock, window, onset, scale):
    """All case alarms, including those on null effects, count toward observed behavior."""
    normal, case = clock
    upper = min(window[1], max(window[0] + 60*scale, (onset+1) if onset is not None else 0)) if window else 0
    matched = next((v for v in case['starts'] if window and window[0] <= v < upper), None)
    return dict(tag=tag, effect=onset is not None, onset_tick=onset, matched_tick=matched,
                starts_by_arm=[normal['starts'],case['starts']],
                timely=None if onset is None else matched is not None and matched < onset,
                lead_s=(onset-matched)/scale if onset is not None and matched is not None else None,
                clean_ticks=normal['clean_ticks']+case['clean_ticks'],
                positive_ticks=normal['clean_positive_ticks']+case['clean_positive_ticks'],
                false_starts=normal['false_starts']+case['false_starts'])


def policy_result(settings, cases, limits, scale):
    clean = sum(c['clean_ticks'] for c in cases)
    require(clean > 0, 'No clean exposure')
    positive = sum(c['positive_ticks'] for c in cases)
    false = sum(c['false_starts'] for c in cases)
    consequential = [c['tag'] for c in cases if c['effect']]
    timely = [c['tag'] for c in cases if c['timely']]
    clean_pass = (false*3600*scale <= limits['starts_per_clean_hour']*clean
                  and positive <= limits['positive_clean_fraction']*clean)
    covered = len(timely) == len(consequential) if consequential else None
    return dict(settings=settings, cases=cases, affected=consequential, timely=timely,
                clean_s=clean/scale, false_starts=false, clean_fraction=positive/clean,
                false_per_hour=false*3600*scale/clean, clean_pass=clean_pass,
                coverage=len(timely)/len(consequential) if consequential else None,
                full_coverage=covered, qualified=clean_pass and covered if consequential else None)


def clock_settings(period, phase, scale):
    return dict(hz=scale/period, phase_fraction=phase/period)


def robot_effect(ledger, first, cadence, meter):
    due = ledger['relative_due'] if cadence is None else [
        [first + cadence*i for i in range(len(ledger['identities']))]] * 2
    times = ledger['raw_output']
    if meter == 'witness_1hz':
        grid = next(r for r in ledger['rates'] if r['period'] == 60 and r['phase'] == 0)
        times = [arm['observed_output'] for arm in grid['arms']]
    if meter == 'ceil_1s':
        times = [[ceil_grid(t,60) for t in arm] for arm in times]
        due = [[ceil_grid(t,60) for t in arm] for arm in due]
    require(meter in ('native','ceil_1s','witness_1hz'), 'Unknown robot meter')
    require(all(ledger['warmup']<=t<ledger['end'] for group in due for t in group),
            'Calendar extends beyond the witnessed horizon')
    changed = [i for i,(r,c) in enumerate(zip(*times,strict=True)) if r <= due[0][i] and c > due[1][i]]
    return (due[1][changed[0]] if changed else None), [i+1 for i in changed]


def robot_grid(folder, cfg, limits):
    data = {tag:load(folder/(tag+'.json')) for tag in load(folder/'manifest.json')['pairs']}
    first = cfg['first_due_ticks']
    decisions = []
    plans = list(cfg['cadence_ticks'])
    low, high = min(plans),max(plans)
    if cfg['use_relative_control']:
        plans.append(None)
    for cadence,meter in product(plans, cfg['meters']):
        outcomes = {tag:robot_effect(v,first,cadence,meter) for tag,v in data.items()}
        for period,phase in cfg['period_phase_ticks']:
            settings = dict(cadence_ticks=cadence, meter=meter, **clock_settings(period,phase,60))
            cases = []
            for tag,ledger in data.items():
                rate = next(r for r in ledger['rates'] if (r['period'],r['phase'])==(period,phase))
                arms = [r['frozen'] for r in rate['arms']]
                onset, misses = outcomes[tag]
                metrics = event_metrics(tag, arms, ledger['window'], onset, 60)
                metrics['new_misses'] = misses
                cases.append(metrics)
            decisions.append(policy_result(settings,cases,limits,60))
    # A deadline tie is on time. For serial package i, its change point is
    # the first integer cadence c with first + (i-1)*c >= release.
    ranges = []
    for cadence in range(low,high+1):
        by_pair = {tag:robot_effect(d,first,cadence,'native')[1] for tag,d in data.items()}
        if not ranges or ranges[-1]['late_by_pair'] != by_pair:
            ranges.append(dict(start_tick=cadence,stop_tick=cadence,late_by_pair=by_pair))
        ranges[-1]['stop_tick'] = cadence
    return decisions,ranges


def water_data(folder, detector, cfg):
    o = load(folder/'profile.json')['objects']
    capacity = o['testbed']['components'][3]['parameters']['capacity']['value']
    demand = o['testbed']['components'][4]['parameters']['demand']['value']
    warm, end = o['scenario']['warmup_ticks'], o['scenario']['end_tick']
    outcomes = load(folder/'evaluation.json')
    window = outcomes['events'][0][:2] if outcomes['events'] else []
    flows, clocks, inventory = [], {}, []
    for arm in ARMS:
        with (folder/arm/'boundary.csv').open(encoding='utf8') as fp:
            rows = list(csv.DictReader(fp))
        require([int(x['t_s']) for x in rows] == list(range(end)), 'Missing hydraulic observations')
        require(all(float(x['demand_m3_s'])==demand for x in rows),'Unbound demand')
        values = [float(x['tank_m3']) for x in rows]
        require(values == load(folder/arm/'observations.json'),'Unmatched hydraulic signal')
        inventory.append(values)
        flows.append([float(x['delivered_m3_s']) for x in rows])
    for step,phase in cfg['period_phase_seconds']:
        clocks[step,phase] = []
        for i,values in enumerate(inventory):
            times, scores = detector_scores(detector,values,capacity,step,phase)
            if folder.name=='water' and step==1 and phase==0:
                old = folder.parents[2]/DETECTOR_ROOT/'pair'/ARMS[i]
                require([[t,t,v] for t,v in zip(times,scores)]==load(old/'scores.json'),
                        'Original water detector replay differs')
            bounds = window if i else []
            clocks[step,phase].append(alarms(times,scores,step,warm,end,bounds,1,end))
    return flows,clocks,window,demand,warm,end


def water_effect(data, grid, basis_points):
    flows,_,_,demand,warm,end = data
    require(grid>0 and (end-warm)%grid==0,'Water grid does not partition the horizon')
    budget = demand*(end-warm)*basis_points/10000
    onset = None
    excess = 0.0
    for t in range(warm,end,grid):
        ref,case = [max(0.,demand*grid-math.fsum(x[t:t+grid])) for x in flows]
        excess += case-ref
        if onset is None and excess>budget:
            onset = t+grid
    return onset,excess,budget


def water_grid(base,cfg,limits):
    detector = load_water_detector(base)
    data = {tag:water_data(base/WATER/tag,detector,cfg) for tag in cfg['pairs']}
    cells = []
    for budget,grid in product(cfg['budget_basis_points'],cfg['bin_seconds']):
        outcomes = {tag:water_effect(item,grid,budget) for tag,item in data.items()}
        for p,phase in cfg['period_phase_seconds']:
            settings = dict(budget_bp=budget,bin_s=grid,**clock_settings(p,phase,1))
            cases = []
            for tag,(_,clocks,window,_,_,_) in data.items():
                onset,volume,cap = outcomes[tag]
                row = event_metrics(tag,clocks[p,phase],window,onset,1)
                row.update(excess_l=volume*1000, budget_l=cap*1000)
                cases.append(row)
            cells.append(policy_result(settings,cases,limits,1))
    return cells


def changed_cases(a,b,field):
    return [x['tag'] for x,y in zip(a['cases'],b['cases'],strict=True) if x[field]!=y[field]]


def contrasts(cells):
    """Select minimum tested coordinate distance; never compare policies with two changes."""
    best = {}
    counts = {}
    for i,j in combinations(range(len(cells)),2):
        left,right=cells[i],cells[j]
        a,b=left['settings'],right['settings']
        axes=[k for k in a if a[k]!=b[k]]
        if len(axes)!=1:
            continue
        axis=axes[0]
        if axis=='cadence_ticks' and None in (a[axis],b[axis]):
            kind='calendar_vs_birth'
        else:
            kind=axis
        distance=abs(a[axis]-b[axis]) if all(isinstance(v,(int,float)) for v in (a[axis],b[axis])) else 1
        shared=set(left['affected']) & set(right['affected'])
        effects=changed_cases(left,right,'effect')
        warnings=sorted(shared & (set(left['timely']) ^ set(right['timely'])))
        checks={'effect':effects,'timely_same_affected_pair':warnings,
                'clean_pass':left['clean_pass']!=right['clean_pass'],
                'full_coverage':None not in (left['full_coverage'],right['full_coverage'])
                                and left['full_coverage']!=right['full_coverage'],
                'qualified':None not in (left['qualified'],right['qualified'])
                            and left['qualified']!=right['qualified']}
        for name,different in checks.items():
            if not different:
                continue
            key=f'{kind}/{name}'
            counts[key]=counts.get(key,0)+1
            if key not in best or distance<best[key]['distance']:
                best[key]=dict(left=i,right=j,distance=distance,affected_change=effects,
                               warning_change=warnings,setting_a=a,setting_b=b)
    return {'edge_counts':counts,'witnesses':best}


def summarize(cells):
    eligible=[c for c in cells if c['coverage'] is not None]
    ids=[x['tag'] for x in cells[0]['cases']]
    pairs={}
    for tag in ids:
        examples=[x for c in cells for x in c['cases'] if x['tag']==tag]
        affected=[x for x in examples if x['effect']]
        pairs[tag]=dict(cells=len(examples),affected=len(affected),timely=sum(x['timely'] for x in affected),
                        effect_stable=len(affected) in (0,len(examples)),
                        warning_stable=len({x['timely'] for x in affected})==1 if affected else None)
    rates=[c['coverage'] for c in eligible]
    return dict(cells=len(cells),with_effect=len(eligible),no_effect=len(cells)-len(eligible),
                always_affected=sorted(k for k,v in pairs.items() if v['affected']==len(cells)),
                ever_affected=sorted(k for k,v in pairs.items() if v['affected']),
                full_coverage=sum(c['full_coverage'] for c in eligible),
                passes_clean=sum(c['clean_pass'] for c in cells),qualified=sum(c['qualified'] for c in eligible),
                worst_best_coverage=[min(rates),max(rates)] if rates else None,
                pairs=pairs,**contrasts(cells))


def run(base,protocol_file,out):
    out.mkdir(parents=True,exist_ok=False)
    try:
        cfg=load(protocol_file)
        check_inputs(base,cfg)
        put(out/'protocol.json',cfg)
        summaries={}
        for cohort in cfg['robot']['cohorts']:
            cells,intervals=robot_grid(base/ROBOT/'results'/cohort,cfg['robot'],cfg['limits'])
            put(out/(cohort+'.json'),cells)
            put(out/(cohort+'_cadences.json'),intervals)
            summaries[cohort]=summarize(cells)
        water=water_grid(base,cfg['water'],cfg['limits'])
        put(out/'water.json',water)
        summaries['water']=summarize(water)
        put(out/'summary.json',summaries)
        put(out/'manifest.json',dict(mode=cfg['mode'],protocol_sha256=sha(protocol_file),
            reader_sha256=sha(Path(__file__)),files={p.name:sha(p) for p in sorted(out.glob('*.json'))}))
        print({k:(v['cells'],v['with_effect'],v['qualified']) for k,v in summaries.items()})
    except Exception as exc:
        put(out/'inconclusive.json',dict(error=str(exc)))
        raise


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',type=Path,default=Path('outputs/profile_demo'))
    parser.add_argument('--protocol',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    run(args.base.resolve(),args.protocol,args.output)
