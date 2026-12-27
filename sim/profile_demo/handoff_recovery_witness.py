"""Independent fixed-calendar witness for two finite, serial handoff traces.

Inputs are ordered, normalized jobs from a separately verified physical reader.
The stable export tick is the handoff. The caller verifies native pose, custody,
event provenance and the frozen calendar. This reader recomputes timing from
job records alone, without consulting prior scores or aggregated deficits.

One tick is 1/60 s. Intervals are half open. The hold ending, a return to
zero unmet deliveries and subsequent on-schedule work are separate observations.
"""
from __future__ import annotations

from bisect import bisect_right

HZ = 60


def _require(value, why):
    if not value:
        raise ValueError(why)


def _tick(value):
    return type(value) is int and value >= 0


def _second(tick):
    return (tick + HZ - 1) // HZ


def _ordered(arm, end):
    _require(type(arm) is dict and type(arm.get('jobs')) is list and arm['jobs'],
             'Expected a nonempty list of completed jobs')
    jobs = arm['jobs']
    materials, bodies = set(), set()
    last_export, last_due = 0, 0
    optional = {'observed_export_s', 'observed_due_s', 'lateness_ticks'}
    shape = None
    budget = None
    for n, row in enumerate(jobs, 1):
        _require(type(row) is dict and _tick(row.get('generation')) and row['generation'] == n,
                 'Missing or reordered generation')
        body, items = row.get('body'), row.get('items')
        _require(type(body) is str and body.strip() and body not in bodies and
                 type(items) is list and len(items) == 2 and
                 all(type(i) is str and i.strip() for i in items) and
                 items[0] != items[1] and materials.isdisjoint(items),
                 'Missing, duplicate or reused package or item')
        materials.update(items)
        bodies.add(body)
        born = row.get('birth_tick')
        exported = row.get('export_tick')
        due = row.get('fixed_due_tick')
        _require(all(_tick(t) for t in (born, exported, due)) and
                 last_export <= born < exported < end and last_due < due < end,
                 'Overlapping jobs, unordered deadlines or incomplete native horizon')
        last_export, last_due = exported, due
        present = optional.intersection(row)
        if shape is None:
            shape = present
        _require(shape == present, 'Incomplete recorded clock fields')
        if 'lateness_ticks' in row:
            _require(type(row['lateness_ticks']) is int and row['lateness_ticks'] == exported - due,
                     'Fixed lateness disagrees with native ticks')
        if 'observed_export_s' in row:
            observed = row['observed_export_s']
            _require(_tick(observed) and observed == _second(exported) and observed * HZ < end,
                     'Incorrect or censored export sample')
        if 'observed_due_s' in row:
            observed = row['observed_due_s']
            _require(_tick(observed) and _second(born) < observed and observed * HZ < end,
                     'Invalid or censored birth-relative deadline')
            current = observed - _second(born)
            _require(budget is None or current == budget, 'Birth-relative budget changed')
            budget = current
    return jobs, shape, budget


def _debt(required, delivered):
    """For serial matched lists each late job contributes one [due,export).

    At any instant the due and completed jobs are two prefixes of the same
    list. Summing the positive lengths counts package-ticks, including overlaps.
    Constant-depth segments and the union of busy periods are separate outputs.
    """
    spans = [(d, t) for d, t in zip(required, delivered, strict=True) if t > d]
    starts = [d for d, _ in spans]
    stops = [t for _, t in spans]
    edges = sorted(set(starts + stops))
    intervals, segments = [], []
    for a, b in zip(edges, edges[1:]):
        count = bisect_right(starts, a) - bisect_right(stops, a)
        if not count:
            continue
        if intervals and intervals[-1][1] == a:
            intervals[-1][1] = b
        else:
            intervals.append([a, b])
        if segments and segments[-1][1:] == [a, count]:
            segments[-1][1] = b
        else:
            segments.append([a, b, count])
    total = sum(t - d for d, t in spans)
    _require(total == sum((b - a) * n for a, b, n in segments), 'Unreconciled delivery debt')
    # Only fully observed deadlines and stable exports enter this calculation.
    return dict(area_package_ticks=total, peak_packages=max((s[2] for s in segments), default=0),
                end_packages=0, last_clear_tick=stops[-1] if stops else None,
                intervals=intervals, segments=segments)


def _catch_up(jobs, target, stop, debt):
    """A first clearance may be followed by another miss. Keep every recurrence.

    The last clearance is supported only if at least one additional job starts
    at or after it and completes on time. Idle recording time cannot substitute
    for this opportunity. The claim covers only the remaining observed jobs.
    """
    result = dict(first_clear_tick=None, next_debt_tick=None, recurrence_ticks=[],
                  first_sustained_clear_tick=None, observed_following_jobs=0,
                  first_following_export_tick=None, status='no_hold')
    if stop is None:
        return result
    affected = [j for j in jobs[target-1:] if j['export_tick'] > j['fixed_due_tick']]
    if not affected:
        return dict(result, status='no_deficit')
    # Earlier work may have been late as well. Start following debt only when
    # the target or a later generation is overdue, even if its deadline passed
    # before the hold started. Export of that generation cannot precede stop.
    first_late_export = affected[0]['export_tick']
    episodes = [(a,b) for a,b in debt['intervals'] if b >= first_late_export]
    _require(episodes and episodes[0][1] >= stop, 'No observed post-hold clearance')
    recurrence = [a for a, _ in episodes[1:]]
    last = episodes[-1][1]
    following = [job for job in jobs if job['birth_tick'] >= last]
    _require(all(j['export_tick'] <= j['fixed_due_tick'] for j in following),
             'Late delivery after the last clearance')
    return dict(first_clear_tick=episodes[0][1],
                next_debt_tick=recurrence[0] if recurrence else None, recurrence_ticks=recurrence,
                first_sustained_clear_tick=last if following else None,
                observed_following_jobs=len(following),
                first_following_export_tick=following[0]['export_tick'] if following else None,
                status='observed_with_followup' if following else 'right_censored')


def inspect(reference, case, target, hold_begin_tick, hold_end_tick, end_tick):
    """Recompute backlog, shifts and opportunity for recovery from matched jobs.

    Supply both hold ticks or neither. The release shift is the difference in
    actor births. The processing shift covers birth to stable export, including
    any waiting, rather than only the time spent on the fixture. All differences
    are signed case minus reference. They do not establish causation.
    """
    _require(_tick(end_tick) and end_tick > 0, 'Expected a positive 60 Hz horizon')
    a, shape, budget = _ordered(reference, end_tick)
    b, other_shape, other_budget = _ordered(case, end_tick)
    _require(len(a) == len(b) and shape == other_shape and budget == other_budget,
             'Unmatched job counts, clocks or birth-relative budgets')
    _require(_tick(target) and 1 <= target <= len(a), 'Unknown target generation')
    start, stop = hold_begin_tick, hold_end_tick
    if start is not None or stop is not None:
        held = b[target-1]
        _require(_tick(start) and _tick(stop) and
                 held['birth_tick'] <= start < stop <= held['export_tick'],
                 'Incomplete hold, changed target or inconsistent actuation clock')
    shifts = []
    for r, c in zip(a, b, strict=True):
        _require(all(r[k] == c[k] for k in ('generation','body','items','fixed_due_tick')),
                 'Unpaired workpieces, materials or deadlines')
        birth = c['birth_tick'] - r['birth_tick']
        export = c['export_tick'] - r['export_tick']
        shifts.append(dict(generation=r['generation'], birth_shift_ticks=birth,
                           processing_shift_ticks=export-birth, export_shift_ticks=export))
    due = [j['fixed_due_tick'] for j in a]
    left, right = ([j['export_tick'] for j in jobs] for jobs in (a,b))
    ref = _debt(due, left)
    actual = _debt(due, right)
    loss = _debt(left, right)
    return dict(hz=HZ, end_tick=end_tick, target=target,
                hold_begin_tick=start, hold_end_tick=stop,
                reference=ref, case=actual, output_deficit=loss,
                target_shift=shifts[target-1], propagation=shifts[target:],
                catch_up=_catch_up(b, target, stop, actual),
                causal_effect_established=False, admitted=False, formal_rank=None)
