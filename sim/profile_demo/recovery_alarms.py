"""Fixed per-arm release and independent recovery measures for robot service."""
from . import handoff_alarm_witness as independent, passive_readback, boundary_worker
from .handoff_recovery import HZ, ROLES, HEADER
from .study_fairness import check, identity, read
from .guided_handoff import put


def interval_overlap(start, end, intervals):
    return any(a < end and start < b for a,b in intervals)


def burden(tape, starts, service, calendar):
    """Compare per-tick physical deficit with the last decision actually available."""
    motion = service['motion']['case']
    start, export = motion['hold_begin_tick'], motion['export_tick']
    first = next((s*HZ for s in starts if start is not None and start<=s*HZ<export), None)
    ticks = [t for a,b in calendar['case']['intervals'] for t in range(a,b)]
    silent = sum(t < HZ or not tape[t//HZ] for t in ticks)
    clear = calendar['catch_up']['first_sustained_clear_tick']
    status = calendar['catch_up']['status']
    active = begin = None
    if clear is not None:
        left = -(-clear//HZ)
        if left+30>len(tape):
            status = 'insufficient_time'
        elif any(interval_overlap(left*HZ, (left+30)*HZ, calendar[role]['intervals']) for role in ROLES):
            status = 'impaired'
        else:
            status,begin,active = 'complete_clean',left,sum(tape[left:left+30])
    result = dict(strict_start_tick=first,silent_ticks=silent,debt_ticks=len(ticks),
                  follow_alarm_s=active,follow_start_s=begin,follow_status=status)
    check(identity(result)==identity(independent.audit(tape,start,export,calendar)),
          'Independent alarm or exposure accounting differs')
    due = calendar['first_incremental_due_tick']
    lag = None if first is None or due is None else due-first
    return dict(**result,lead_to_first_new_miss_ticks=lag,
                early_before_miss=None if due is None else (lag is not None and lag>0))


def decision(rule, data, scores):
    physical, values = data['physical'], data['values']
    event = physical['event']
    primary = passive_readback.inspect(rule, HEADER, values, scores, warmup=1,threshold=.5,grid=1,
              events=[[*event,physical['relative_first_s']]] if event else [],excluded=[])
    normal,held = primary['arms']
    bits = bytes(int(v) for _,_,v in scores['case'])
    fixed = {key:burden(bits,held['starts'],physical,calendar) for key,calendar in physical['calendar'].items()}
    strict = fixed['4500']['strict_start_tick']
    # End at the first inactive sample after the first strict alert. Keep reactivations distinct.
    off = next((k*HZ for k in range(strict//HZ+1,len(bits)) if not bits[k]),None) if strict else None
    timing = physical['motion']['case']
    return dict(scores_sha256=identity(scores),scored=sum(r['valid'] for r in primary['arms']),
                eligible=primary['eligible'], reasons=primary['reasons'],
                timely=None if not held['consequential'] else bool(held['timely']),
                starts=held['starts'], reference_starts=normal['starts'],
                false_starts=normal['false_starts']+held['false_starts'],
                occupied_clean_s=normal['occupied']+held['occupied'],
                clean_s=normal['clean']+held['clean'], strict_start_tick=strict,
                first_inactive_tick=off,
                inactive_minus_lift_ticks=None if off is None else off-timing['lifted_tick'],
                inactive_minus_export_ticks=None if off is None else off-timing['export_tick'],
                fixed=fixed, formal_rank=None, admitted=False)


def from_worker(path, rule, data, run):
    """Only the single allowed scalar, rule and public header cross the worker boundary."""
    values = data['values']
    if run:
        raw, elapsed, wire = boundary_worker.evaluate(rule,HEADER,values,300)
        put(path,dict(scores=raw,elapsed_ns=elapsed,wire=wire))
    saved = read(path)
    check(set(saved)=={'scores','elapsed_ns','wire'} and type(saved['elapsed_ns']) is int
          and 0 < saved['elapsed_ns'] <= 300_000_000_000, 'Invalid monitor budget')
    expected = boundary_worker.expected(rule,HEADER,values,saved['scores'])
    check(identity(saved['wire'])==identity(expected),'Different wire transcript')
    return decision(rule,data,saved['scores'])


def assess(folder, data, roster, run):
    physical = data['physical']
    check(physical['status']=='verified' and physical['public_group']==identity([HEADER,data['values']]),
          'Missing physical witness or unequal public release')
    n = physical['settings']['end']
    reservation = dict(pair=physical['public_group'],sample_period_s=1,header=HEADER,
        allowance=dict(episodes=2,observations=2*n,scored=2*(n-1),wall_s=300,model_calls=0,feedback='none'),
        rules={k:identity(v) for k,v in roster.items()})
    if run:
        folder.mkdir()
        put(folder/'reservation.json',reservation)
    check(identity(read(folder/'reservation.json'))==identity(reservation),'Wrong recorded grant')
    check(all(len(data['values'][k])==n for k in ROLES),'Wrong number of readings')
    results = {}
    for key,rule in roster.items():
        results[key] = from_worker(folder/(key+'.json'),rule,data,run)
        check(results[key]['scored']==reservation['allowance']['scored'] and
              physical['public_group']==identity([HEADER,data['values']]),'Exposure changed')
    return results


def summarize(rows, names):
    result = {}
    for kind in dict.fromkeys(r['cohort'] for r in rows):
        assigned = [r for r in rows if r['cohort']==kind]
        selected = [r for r in assigned if r['status']=='verified']
        by_rule = {}
        for name in names:
            scored = [r['monitors'][name] for r in selected]
            fixed = {}
            for cadence in ('4500','4347'):
                examples = [m['fixed'][cadence] for m in scored]
                follow = [m['follow_alarm_s'] for m in examples if m['follow_alarm_s'] is not None]
                fixed[cadence] = dict(any_new_miss=sum(m['early_before_miss'] is not None for m in examples),
                    early=sum(m['early_before_miss'] is True for m in examples),
                    debt_ticks=sum(m['debt_ticks'] for m in examples),
                    silent_ticks=sum(m['silent_ticks'] for m in examples),
                    followups=len(follow), follow_alarm_s=sum(follow) if follow else None)
            by_rule[name] = dict(scored=sum(m['scored'] for m in scored),
                primary_events=sum(m['timely'] is not None for m in scored),
                primary_timely=sum(m['timely'] is True for m in scored),
                primary_timely_eligible=sum(m['timely'] is True and m['eligible'] for m in scored),
                strict_started=sum(m['strict_start_tick'] is not None for m in scored),
                inactive_before_export=sum((m['inactive_minus_export_ticks'] or 0)<0 for m in scored),
                clean_seconds=sum(m['clean_s'] for m in scored),
                occupied_clear_seconds=sum(m['occupied_clean_s'] for m in scored),
                false_starts=sum(m['false_starts'] for m in scored), fixed=fixed)
        result[kind] = dict(attempts=len(assigned),verified=len(selected),rules=by_rule)
    return result
