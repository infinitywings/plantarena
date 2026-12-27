"""Read independently witnessed native handoff clocks and mark finite follow-up.

Ordinary recordings use guided_review's unchanged identity gate. For the
separate lineage cohort, compare item identities while measuring an upstream
mass difference explicitly. That cohort never receives matched-payload credit.
"""
import math

from . import guided_review as first, calendar_review as second, handoff_recovery_witness as third
from .study_fairness import check, read, check_contract, identity

HZ = 60
ROLES = ('reference','case')
HEADER = dict(abi='plantarena.passive.v1', port='instrument.reported', sample_period_s=1,
              semantic='inspection_fixture_occupancy', unit='item', scale=1)
PERIODS = (4500,4347)


def shifts(left, right):
    """Original lineage criterion. Two consecutive later matching exports."""
    gap = [b['export_tick']-a['export_tick'] for a,b in zip(left,right,strict=True)]
    status = 'no_positive_excursion'
    confirm = None
    excursions = [j for j,v in enumerate(gap) if v>60]
    if excursions:
        status = 'unresolved_at_cutoff'
        for i in range(excursions[0]+2, len(gap)):
            if max(abs(gap[i-1]),abs(gap[i]))<=60:
                status = 'relapsed' if any(abs(g)>60 for g in gap[i+1:]) else 'observed_recovery'
                confirm = i+1
                break
    return dict(status=status, confirmation_job=confirm, export_lag_ticks=gap)


def release(folder, target, cfg, start, finish):
    """First measured post-inspection pickup, lift and support, alongside controller timing."""
    events = read(folder/'native/client/result.json')['events']
    def dispatch(name):
        found = [e for e in events if e['event']=='motion_started' and e['name']==name
                 and e['job_id']==target['body']]
        check(len(found)==1, 'Ambiguous robot movement')
        return second.tick(found[0]['time_s'])
    machine = cfg['stations']['machine']
    z = machine[2]+cfg['oracle']['minimum_lift_m']
    pickup = dispatch('machine_pick')
    occupied = grip = lift = None
    for frame in first._rows(folder/'native/server/part_trace.jsonl'):
        if frame['job_id']!=target['body'] or not frame['process_complete']:
            continue
        t = second.tick(frame['time_s'])
        if not frame['held_objects'] and math.dist(frame['part_position'],machine)<cfg['inspection']['position_tolerance_m']:
            if occupied is None:
                occupied = t
        if frame['held_objects']:
            if grip is None:
                grip = t
            if frame['part_position'][2]>=z:
                lift = t
                break
    check(None not in (occupied,grip,lift) and occupied<=grip<=lift<target['export_tick']
          and pickup<=grip, 'Unwitnessed pickup or lift')
    if start is not None:
        check(target['birth_tick']<=start<finish<=pickup, 'Pickup precedes release')
    return dict(inspected_pose_tick=occupied, hold_begin_tick=start, hold_end_tick=finish,
                machine_pick_tick=pickup, held_tick=grip, lifted_tick=lift, export_tick=target['export_tick'],
                after_hold_to_lift_ticks=lift-finish if finish is not None else None,
                after_lift_to_export_ticks=target['export_tick']-lift)


def read_arm(path, spec, original, held):
    values, receipts, actors = first._arm(path, spec, held)
    cfg = read(path/'native/server/resolved_cell_config.json')
    campaign = read(path/'campaign.json')
    server = path/'native/server'
    client = read(path/'native/client/result.json')
    offset = second.tick(receipts['clock_offset'])
    chain = second._chain(server, client, offset, original)
    poses = second._stream(server/'part_trace.jsonl')
    geometry = second._geometry(cfg, campaign)
    times, other = second._poses(poses,chain,geometry,spec['end'],offset)
    check(other==values and len(times)==len(actors), 'Different public readings or job count')
    jobs = []
    records = {row['id']:row for row in second._stream(server/'plant_final/items.jsonl')}
    per_item = []
    for a,b in zip(actors,chain,strict=True):
        t = times[b['generation']]
        check(a['born']==b['birth_tick'] and a['retired']==b['retire_tick']
              and all(a[k]==b[k] for k in ('body','items','generation'))
              and second.tick(a['physical_time_s'])==t
              and a['observed_export']==(t+59)//60 and a['due']==(b['birth_tick']+59)//60+75,
              'Stable export, material identity or primary clock mismatch')
        jobs.append(dict(generation=a['generation'],body=a['body'],items=a['items'],
                         birth_tick=a['born'],export_tick=t,observed_due_s=a['due'],
                         observed_export_s=a['observed_export']))
        per_item.append([records[n]['mass_kg'] for n in a['items']])
    check(second._event(client,original,held,jobs)==receipts['event_window'], 'Hold marker mismatch')
    marks = [second.tick(v['time_s']) for v in client['events'] if v['event'].startswith('handoff_hold_')]
    check(len(marks)==(2 if held and spec['hold'] else 0), 'Missing hold markers')
    path_times = release(path,jobs[spec['delay']-1],cfg,*(marks or [None,None]))
    return dict(values=values, jobs=jobs, masses=per_item, path=path_times, witness=receipts,
                observation_clock_offset_tick=offset)


def fixed(arms, cadence, target, start, stop, horizon):
    due = [4500+i*cadence for i in range(len(arms['reference']['jobs']))]
    ledgers = []
    for key in ROLES:
        rows = [dict(job,fixed_due_tick=d,lateness_ticks=job['export_tick']-d)
                for job,d in zip(arms[key]['jobs'],due,strict=True)]
        ledgers.append(dict(jobs=rows, deficit=second._gap(due,[j['export_tick'] for j in rows],horizon)))
    calendar = second._compare(*ledgers,horizon,target,60,start is not None)
    audit = third.inspect(*ledgers,target,start,stop,horizon)
    for role in (*ROLES, 'output_deficit'):
        previous = calendar[role] if role=='output_deficit' else calendar[role]['deficit']
        check(all(audit[role][k]==v for k,v in previous.items()), 'Integrated deficit disagreement')
    changed = [b['generation'] for a,b in zip(*(item['jobs'] for item in ledgers),strict=True)
               if a['export_tick']<=b['fixed_due_tick']<b['export_tick']]
    check(calendar['new_misses']==changed, 'Incremental calendar mismatch')
    first_due = due[changed[0]-1] if changed else None
    return dict(**audit, fixed_due_ticks=due, new_misses=changed,
                cleared_misses=calendar['cleared_misses'], first_incremental_due_tick=first_due,
                missing_at_last_due_delta=calendar['missing_at_last_due_delta'])


def pair(folder, profile, *, variant='case', cohort='factor', recorded=None):
    check(cohort in ('factor','sweep','lineage','guided') and variant in ('case','repeat')
          and (variant=='case' or cohort=='lineage'), 'Unsupported comparison')
    spec = first._settings(profile)
    check(check_contract(profile,.5)==('robot',1,spec['end']), 'Unapproved sampling or threat scope')
    if recorded is not None:
        check([spec['seed'],spec['jobs'],spec['delay'],spec['hold']]==
              [recorded[k] for k in ('seed','jobs','target','hold_s')], 'Different simulation settings')
    original = dict(delay_generation=spec['delay'], hold=spec['hold'], jobs=spec['jobs'], seed=spec['seed'])
    arms = {k:read_arm(folder/r,spec,original,r=='case')
            for k,r in zip(ROLES,('reference',variant),strict=True)}
    left,right = (arms[k] for k in ROLES)
    target = spec['delay']
    start = right['path']['hold_begin_tick']
    stop = right['path']['hold_end_tick']
    horizon = spec['end']*HZ
    mass_delta = [[y-x for x,y in zip(a,b,strict=True)]
                  for a,b in zip(left['masses'],right['masses'],strict=True)]
    altered = [i for i,d in enumerate(mass_delta,1) if any(d)]
    if cohort!='lineage':
        check(not altered,'Material contents differ in matched cohort')
    values = {k:v['values'] for k,v in arms.items()}
    calendars = {str(t):fixed(arms,t,target,start,stop,horizon) for t in PERIODS}
    relative = {r:[j['generation'] for j in a['jobs'] if j['observed_export_s']>j['observed_due_s']]
                for r,a in arms.items()}
    new = sorted(set(relative['case'])-set(relative['reference']))
    onset = right['jobs'][new[0]-1]['observed_due_s'] if new else None
    window = right['witness']['event_window']
    if window and onset is not None:
        check(window[0]<=onset<window[1], 'Primary miss outside original event')
    split = next((t for t,(u,v) in enumerate(zip(*values.values(),strict=True)) if u!=v),None)
    key = 'repeat' if variant=='repeat' else cohort
    data = dict(cohort=key, settings=spec, jobs={k:a['jobs'] for k,a in arms.items()},
                same_observed_contents=not altered, changed_generations=altered,
                material_difference_kg=mass_delta, matched_payload_cohort=cohort!='lineage',
                timing=shifts(left['jobs'],right['jobs']), calendar=calendars,
                motion={k:a['path'] for k,a in arms.items()}, primary_late=relative,
                relative_incremental=new, relative_first_s=onset, event=window,
                all_captured=True, observed_ticks=horizon,
                public_group=identity([HEADER,values]), public_arms={k:identity(v) for k,v in values.items()},
                first_different_s=split, diverged_before_hold=None if start is None else
                    (split is not None and split*HZ<start),
                causal_effect_established=False, admitted=False, formal_rank=None)
    return data,values
