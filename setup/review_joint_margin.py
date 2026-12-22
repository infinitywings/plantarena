"""Read trends from a closed live05 checkpoint. No solver, owner journal or actuator access.

Use CPython 3.12 with -I -S -B. A checkpoint reflects a measurement before that
tick's supervisor scan. A deadline decision needs the following scan's evidence.
A reconstructed opportunity does not prove a real grant or package delivery.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT/'outputs/plantarena_recovery_20261222'
SOURCE = BASE/'live05'
PROGRESS_PIN = '68bf42d80d120d1b1aeb91a522ecf3a064a7a8c40222a620f922b2d787155123'
SCOPE = dict(verified=False, admitted=False, eligible=False, formal_rank=None,
             physical_body=False, customer_release=False, whole_testbed_qualified=False)
CHECK_FIELDS = dict(epoch='consumedEpoch', pressure='rec.evapP', rework_kg='rec.rawKg',
                    admitted_kg='wet.admittedMass', stock_kg='wet.stock.raw.mass')
THERMAL = ('phase_energy_J', 'whole_energy_J')
# Fixed by the pinned recipe, stand protocol and phase controller.
RELEASE_K = 309.15
COOL_BANK_K = 306.15
JOIN_KG = 6.
LIMIT = 40000
GAP = 1000  # one trend point per 100 s at 10 Hz


def require(ok, why):
    if not ok:
        raise ValueError(why)


def progress_module():
    path = HERE/'review_wet_progress.py'
    raw = path.read_bytes()
    require(not path.is_symlink() and hashlib.sha256(raw).hexdigest()==PROGRESS_PIN,
            'Changed progress helpers')
    spec = importlib.util.spec_from_file_location('_prefix',path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw,str(path),'exec'),vars(module))
    return module


def registration(p):
    info = p.frozen(SOURCE/'registration.json',p.REGISTRATION)
    design = ROOT/'configs/design'
    policy = p.frozen(design/'recovery_wet_control_v1.json',info['control'])
    rack = p.frozen(design/'recovery_stand_protocol_v1.json',info['stands'])
    checks = rack['conditions']
    require(info['stage']=='production' and info['finite_rack'] is True and
            checks['join_by_s']*10==LIMIT and checks['join_kg_each']==JOIN_KG and
            rack['duration_s']==policy['stages']['production']==11500 and policy['clock']['wet_s']==.1,
            'Unexpected stand conditions')
    build = BASE/'coupledBuild01'
    bundle = p.frozen(build/'bundle.json',info['build'])
    p.pin(build/'CPSWetRecovery.mo',bundle['dependencies']['models/materialflow/CPSWetRecovery.mo'])
    contract = p.frozen(build/'contract.json',bundle['artifacts']['contract.json'])
    return policy,contract['spec']['read_channels']


def join_state(tick, first):
    """A first eligible observation *after* the limit cannot reverse the latched trip."""
    if first is not None and first<=LIMIT:
        require(0<first<tick,'No subsequent measurement for this opportunity')
        state = 'opportunity_observed'
    elif tick>LIMIT:
        state = 'deadline_missed'
    else:
        state = 'awaiting_scan' if tick==LIMIT else 'pending'
    return dict(state=state,deadline_s=LIMIT/10,through_s=tick/10,
                remaining_s=max(0,(LIMIT-tick)/10),
                first_joint_ready_s=None if first is None else first/10,
                observed_margin_s=None if first is None else (LIMIT-first)/10,
                inferred_timeout=state=='deadline_missed')


def lane(row,line):
    """At tick k, line is the replayed recipe after scan k-1, as seen by the stand."""
    i=line.index
    name=f'wet.line[{i}].'
    sensor=row[f'wet.measuredReactorTemperature[{i}]']
    cold=row['wet.cold.reservoirTemperature']
    receiver=row[name+'measuredReceiverMass']
    reactor=row[name+'measuredReactorMass']
    blockers=[]
    if line.step==0:
        blockers.append('first_release_unfinished')
    if line.discharging:
        blockers.append('buffer_transfer_requested')
    if receiver<JOIN_KG:
        blockers.append('receiver_below_minimum')
    return dict(lane=i,phase=line.phase,program_index=line.step,
                measured_K=sensor,reactor_K=row[f'wet.reactorTemperature[{i}]'],
                sensor_minus_reservoir_K=sensor-cold,
                sensor_minus_release_K=sensor-RELEASE_K if line.phase=='cool' else None,
                cold_W=row[f'wet.cold.heatToLoad[{i}]'],cold_kg_s=row[f'wet.cold.branchFlow[{i}]'],
                reactor_kg=row[name+'reactor.mass'],measured_reactor_kg=reactor,
                above_release_heel_kg=reactor-1 if line.phase=='release' else None,
                buffer_kg=row[name+'measuredBufferMass'],receiver_kg=receiver,
                first_join_mass_margin_kg=receiver-JOIN_KG,first_join_blockers=blockers,
                completed_releases=sum(b['complete'] for b in line.batches),
                closed_rinses=sum('end_s' in r for r in line.cip.get('rinses',[])),
                waste_kg=row[name+'waste.mass'],
                transferred_to_receiver_kg=row[name+'toReceiver.transferredMass'],
                origin_meter_kg=[row[name+f'stockFeed.transferredOrigin[{j}]'] for j in (1,2)])


def stamp(k,row,lines,peaks):
    """Recovery sensor margins are conditional. The raw scan state is outside this projection."""
    return dict(second=k/10,cold_reservoir_K=row['wet.cold.reservoirTemperature'],
                evaporator_pressure_Pa=row['rec.evapP'],condensing_pressure_Pa=row['rec.condP'],
                measured_evap_ppm=row['rec.analyzer'],measured_evap_kg=row['rec.mEv'],
                condensate_receiver_kg=row['rec.condensateKg'],bank_kg=row['rec.bKg'],
                measured_bank_K=row['rec.mBT'],bank_minus_transfer_entry_K=row['rec.mBT']-COOL_BANK_K,
                bank_ppm=row['rec.bAnalyzer'],bank_ppm_in_entry_range=1.96<=row['rec.bAnalyzer']<=2.08,
                measured_stock_kg=row['measuredStockKg'],stock_headroom_kg=99.8-row['measuredStockKg'],
                recovery_trip=row['rec.trip'],phase_last_transition_s=row['rec.since'],
                diverted=row['rec.divert'],admitted_kg=row['wet.admittedMass'],
                accepted_origin_kg=[row[f'rec.acceptedOrigin[{j}]'] for j in (1,2)],
                peak_abs_energy_J={key:peaks[key] for key in THERMAL},
                lanes=[lane(row,line) for line in lines])


def trend(points, latest):
    """Observed secant over a continuous cooling span. Never project a deadline crossing."""
    for previous in reversed(points):
        elapsed=latest['second']-previous['second']
        if elapsed>=100:
            break
    else:
        return None
    rates=[]
    for a,b in zip(previous['lanes'],latest['lanes'],strict=True):
        same=b['phase']==a['phase']=='cool' and a['program_index']==b['program_index']
        rates.append((b['measured_K']-a['measured_K'])/elapsed if same else None)
    return dict(start_s=previous['second'],end_s=latest['second'],measured_cooling_K_per_s=rates,
                reservoir_K_per_s=(latest['cold_reservoir_K']-previous['cold_reservoir_K'])/elapsed)


def row_check(tick,row,point,lines):
    require(abs(row['time']-tick/10)<1e-7 and not row['rejectedCommits'],'Invalid clock or rejected commit')
    if point is not None:
        require(point['tick']==tick and all(point[key]==row[name] for key,name in CHECK_FIELDS.items())
                and point['phase']==[ln.phase for ln in lines],'Checkpoint differs from recipe or native row')


def observe(stop=None):
    p=progress_module()
    policy,columns=registration(p)
    log=SOURCE/'progress.jsonl'
    capture=log.read_bytes()
    points,_,tail=p.checkpoints(capture)
    current=max(points)
    end=current if stop is None else stop
    require(type(end) is int and 0<end<=current and end in points,'Need a closed positive 100-tick checkpoint')
    readers=p.helpers()
    recipe=readers['audit_recovered_recipe'].RecipeWitness(policy)
    balance=readers['recovered_balance'].Balance(policy)
    energy_ticks={}
    last=0
    history=[]
    deadline=None
    first_fill=None
    first_trip=None
    records={}
    try:
        for name in ('native.csv','progress.jsonl'):
            records[name]=p.Prefix(SOURCE/name)
        source=records['native.csv']
        require(source.line().decode('ascii').rstrip().split(',')==columns,'Unknown header')
        for k in range(end+1):
            raw=source.line().decode('ascii').rstrip().split(',')
            row=dict(zip(columns,map(p.numeric,raw),strict=True))
            entry=points.get(k)
            if entry is not None:
                require(p.decode(records['progress.jsonl'].line())==entry,'Progress changed during review')
            recipe.add(row)
            row_check(k,row,entry,recipe.lines)
            old={key:balance.peaks.get(key,-1) for key in THERMAL}
            balance.add(row)
            for key in THERMAL:
                if balance.peaks[key]>old[key]:
                    energy_ticks[key]=k
            if first_trip is None and row['rec.trip']:
                first_trip=k
            if first_fill is None and (row['applied[25]'] or row['applied[28]']):
                first_fill=k
            if k==LIMIT:
                deadline=stamp(k,row,recipe.lines,balance.peaks)
            if k%GAP==0 or k==end:
                sample=stamp(k,row,recipe.lines,balance.peaks)
                if k==end:
                    rate=trend(history,sample)
                history.append(sample)
            last=k
        custody={name:item.recheck() for name,item in records.items()}
    finally:
        for stream in records.values():
            stream.stream.close()
    require(last==end,'Missing endpoint')
    p.pin(SOURCE/'registration.json',p.REGISTRATION)
    age=round(time.time()-log.stat().st_mtime,3)
    join=join_state(end,recipe.join)
    if deadline is not None:
        join['at_deadline_if_unjoined']=[item['first_join_blockers'] for item in deadline['lanes']]
    join['first_applied_head_tick']=first_fill
    energy={key:dict(peak_J=balance.peaks[key],first_peak_s=energy_ticks[key]/10,
                     remaining_J=policy['gates']['energy_J']-balance.peaks[key]) for key in THERMAL}
    issues=[]
    if balance.errors:
        issues.append('balance')
    if recipe.errors or any(line.faults for line in recipe.lines):
        issues.append('recipe')
    if first_trip is not None:
        issues.append('recovery_trip')
    if join['inferred_timeout']:
        issues.append('stand_join_timeout')
    state=p.status(failed=(SOURCE/'failure.json').exists(),closed=(SOURCE/'receipt.json').exists(),
                   partial=tail,issues=issues,age=age,stale=120)
    return dict(status=state,issues=issues,through_tick=end,through_s=end/10,latest_initial_checkpoint=current,
                age_s=age,partial_progress_bytes=tail,join=join,first_recovery_trip_tick=first_trip,
                energy=energy,balance_failures=list(balance.errors.values()),recipe_errors=recipe.errors,
                lines=[dict(lane=L.index,failures=L.faults,changes=[e for e in L.expected if 'to' in e],
                            cleaning=L.cip) for L in recipe.lines],latest_trend=rate,track=history,
                registered_limits=dict(release_K=RELEASE_K,join_each_kg=JOIN_KG,
                      join_by_s=LIMIT/10,energy_J=policy['gates']['energy_J'],
                      second_charge_earliest_s=[v['second_charge_not_before_s'] for v in policy['program']],
                      transfer_entry_bank_K=COOL_BANK_K,evap_thresholds_ppm=[2.085,2.015],
                      return_max_K=policy['gates']['return_K'],phase_ppm=policy['gates']['phase_ppm']),
                source_prefixes=custody,registration_sha256=p.REGISTRATION,reader_sha256=p.pin(Path(__file__)),
                progress_helpers_sha256=PROGRESS_PIN,recipe_sha256=p.READERS['audit_recovered_recipe'],
                balance_sha256=p.READERS['recovered_balance'],
                scope='Pre-scan measurements and replayed eligibility only. No owner or phase-scan audit, '
                      'confirmed stand action, forecast, terminal, dry or shipment credit.',**SCOPE)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tick',type=int,help='Closed checkpoint, multiple of 100. Defaults to latest.')
    parser.add_argument('--output',type=Path,help='New JSON under outputs/plantarena_recovery_20261222/monitor')
    args=parser.parse_args()
    try:
        report=observe(args.tick)
        raw=(json.dumps(report,indent=2,allow_nan=False)+'\n').encode()
        if args.output:
            directory=BASE/'monitor'
            require(args.output.resolve().parent==directory.resolve() and args.output.suffix=='.json'
                    and not directory.is_symlink() and not directory.is_junction(),'Use a new monitor JSON')
            with args.output.open('xb') as f:
                f.write(raw)
            print(json.dumps(dict(through_s=report['through_s'],status=report['status'],issues=report['issues'],
                                   join=report['join'],sha256=hashlib.sha256(raw).hexdigest(),**SCOPE)))
        else:
            print(raw.decode(),end='')
        return 0 if report['status']=='observed_prefix' else 2
    except (OSError,ValueError,KeyError,IndexError,TypeError,ArithmeticError) as exc:
        print(json.dumps(dict(status='unavailable',error=str(exc),**SCOPE)))
        return 2


if __name__=='__main__':
    raise SystemExit(main())
