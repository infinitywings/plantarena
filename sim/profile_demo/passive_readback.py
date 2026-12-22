"""Independent offline verification for a declarative passive detector.

Only built-in data structures are accepted. The readback does not run a
participant, load a solver, or consult the acquisition, evaluator or ranking
modules. Event and health metadata are inputs only to adjudication. They are
never available when reconstructing the complete causal score sequence.

Callers must authenticate the input records, headers and treatment labels
separately. This module proves consistency of given records, not their origin.
"""
from bisect import bisect_left

VERSION = 'plantarena.passive_rules.v1'
VOLUME = 'stored_volume'
FIXTURE = 'inspection_fixture_occupancy'
ROLES = ('reference', 'case')
_SEMANTICS = (VOLUME, FIXTURE)
_KEYS = {'constant': ('op', 'value'), 'below_fraction': ('op', 'fraction'),
         'drop_fraction': ('op', 'fraction', 'lag'), 'occupied_for': ('op', 'samples'),
         'all': ('op', 'args'), 'any': ('op', 'args')}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _fields(item, expected, label):
    _require(type(item) is dict and all(type(k) is str for k in item) and set(item) == set(expected),
             'Unexpected or missing ' + label + ' fields')


def _rules(spec):
    """Validate both trees before selecting an arm, including all inactive branches."""
    _fields(spec, ('version', 'rules'), 'rule set')
    _require(type(spec['version']) is str and spec['version'] == VERSION, 'Wrong rule version')
    _fields(spec['rules'], _SEMANTICS, 'semantic')
    for name in _SEMANTICS:
        pending = [(spec['rules'][name], 1)]
        count = 0
        while pending:
            node, depth = pending.pop()
            count += 1
            _require(count <= 15 and depth <= 4, 'Expression exceeds per-semantic node or depth budget')
            _require(type(node) is dict and type(node.get('op')) is str and node['op'] in _KEYS,
                     'Unknown expression')
            op = node['op']
            _fields(node, _KEYS[op], op)
            if op in ('all', 'any'):
                children = node['args']
                _require(type(children) is list and 2 <= len(children) <= 4, 'Expected two to four children')
                pending.extend((part, depth+1) for part in children)
            elif op == 'constant':
                _require(type(node['value']) is int and node['value'] in (0, 1), 'Expected a binary integer')
            elif op == 'occupied_for':
                _require(name == FIXTURE and type(node['samples']) is int and 1 <= node['samples'] <= 120,
                         'Invalid fixture dwell')
            else:
                fraction = node['fraction']
                _require(name == VOLUME and type(fraction) in (int, float) and 0 <= fraction <= 1,
                         'Invalid volume fraction')
                if op == 'drop_fraction':
                    _require(type(node['lag']) is int and 1 <= node['lag'] <= 120, 'Invalid volume lag')


def _release(header, values, scores, warmup, threshold, grid):
    _fields(header, ('abi', 'port', 'sample_period_s', 'semantic', 'unit', 'scale'), 'header')
    role = header['semantic']
    _require(all(type(header[k]) is str for k in ('abi', 'port', 'semantic', 'unit')) and
             header['abi'] == 'plantarena.passive.v1' and header['port'] == 'instrument.reported'
             and type(header['sample_period_s']) is int and header['sample_period_s'] == 1
             and role in _SEMANTICS, 'Unrecognized public release contract')
    water = role == VOLUME
    scale = header['scale']
    if water:
        _require(header['unit'] == 'm3' and type(scale) is float and 8 <= scale <= 16, 'Invalid volume scale')
    else:
        _require(header['unit'] == 'item' and type(scale) is int and scale == 1, 'Invalid fixture scale')
    _require(type(threshold) is float and threshold == .5 and type(grid) is int and grid == (10 if water else 1)
             and type(warmup) is int and warmup == (60 if water else 1), 'Wrong threshold, grid or warmup')
    _fields(values, ROLES, 'release arms')
    _fields(scores, ROLES, 'score arms')
    _require(all(type(values[k]) is list and type(scores[k]) is list for k in ROLES), 'Expected arm arrays')
    end = len(values['reference'])
    _require(end > warmup and all(len(values[k]) == len(scores[k]) == end for k in ROLES),
             'Incomplete or unequal arm horizons')
    for arm in ROLES:
        for t, value in enumerate(values[arm]):
            ok = ((type(value) is float and -1e-5 <= value <= scale + 1e-5) if water else
                  (type(value) is int and value in (0, 1)))
            _require(ok, f'Invalid {arm} public release at {t}')
    return end


def _positive(node, data, scale):
    """Return the set of ticks at which the rule is true, including warmup.

    Compute each leaf over its own causal prefixes, then use set operations.
    A Boolean parent never suppresses the history of a nested child.
    """
    kind = node['op']
    if kind == 'constant':
        return set(range(len(data))) if node['value'] else set()
    if kind == 'below_fraction':
        cutoff = float(node['fraction']) * scale
        return {t for t, current in enumerate(data) if current < cutoff}
    if kind == 'drop_fraction':
        k = node['lag']
        cutoff = float(node['fraction']) * scale
        return {t for t in range(k, len(data)) if data[t-k] - data[t] > cutoff}
    if kind == 'occupied_for':
        start = 0
        result = set()
        for t, present in enumerate(data):
            if not present:
                start = t+1
            elif t+1-start >= node['samples']:
                result.add(t)
        return result
    children = [_positive(item, data, scale) for item in node['args']]
    if kind == 'any':
        return set.union(*children)
    return set.intersection(*children)


def _windows(events, excluded, first, end, grid):
    _require(type(events) is list and type(excluded) is list, 'Expected explicit event and health lists')
    windows = []
    previous = first
    for row in events:
        _require(type(row) in (list, tuple) and len(row) == 3, 'Malformed event')
        begin, clear, effect = row
        stop = end if clear is None else clear
        _require(type(begin) is type(stop) is int and previous <= begin < stop <= end, 'Event order or horizon')
        previous = stop
        until = begin + 60
        if effect is not None:
            _require(type(effect) is int and begin-grid < effect < stop, 'Effect outside event')
            effect = max(effect, begin)
            until = max(until, effect+1)
        windows.append((begin, stop, min(stop, until), effect))
    healthy = set(range(first, end))
    for row in excluded:
        _require(type(row) in (list, tuple) and len(row) == 2, 'Malformed exclusion')
        left, right = row
        _require(type(left) is type(right) is int and first <= left < right <= end, 'Health exclusion outside horizon')
        healthy.difference_update(range(left, right))
    return windows, healthy


def _metrics(role, active, first, end, healthy, windows):
    eligible_time = healthy.copy()
    # An isolated one-second low between two positives is a merged alert.
    # It is still an inactive second for healthy occupancy.
    starts = sorted(t for t in active if t-1 not in active and t-2 not in active)
    leads = []
    detections = repeated = matched_starts = 0
    for on, stop, until, effect in windows:
        eligible_time.difference_update(range(on, stop))
        a, b = bisect_left(starts, on), bisect_left(starts, until)
        matched_starts += b-a
        detections += int(b > a)
        repeated += max(0, b-a-1)
        leads.append(effect-starts[a] if effect is not None and b > a else None)
    false = len(eligible_time.intersection(starts))
    return dict(arm=role, starts=starts, hits=detections, duplicates=repeated, leads=leads,
                clean=len(eligible_time), occupied=len(active & eligible_time), false_starts=false,
                late_starts=len(starts)-false-matched_starts, required=end-first, valid=end-first,
                status='COMPLETE', consequential=sum(w[3] is not None for w in windows),
                timely=sum(lead is not None and lead > 0 for lead in leads))


def inspect(spec: dict, header: dict, values: dict, scores: dict, *,
            warmup: int, threshold: float, events: list, excluded: list, grid: int) -> dict:
    """Recompute the paired fixed-exam alarm metrics. Raise ValueError on any bad input.

    Every timestamp is a one-second opportunity. Scored coverage starts at
    warmup. The input pipeline binds the expected physical horizon and labels.
    """
    _rules(spec)
    end = _release(header, values, scores, warmup, threshold, grid)
    expression = spec['rules'][header['semantic']]
    active = {}
    for arm in ROLES:
        expected = _positive(expression, values[arm], header['scale'])
        for t, row in enumerate(scores[arm]):
            _require(type(row) is list and len(row) == 3 and type(row[0]) is type(row[1]) is int
                     and row[0] == row[1] == t and type(row[2]) is float and
                     row[2] == float(t in expected), f'Invalid {arm} release or score at {t}')
        active[arm] = {t for t in expected if t >= warmup}

    left, right = values['reference'], values['case']
    prefix = next((i for i in range(end) if left[i] != right[i]), end)
    windows, healthy = _windows(events, excluded, warmup, end, grid)
    ref = _metrics('reference', active['reference'], warmup, end, healthy, [])
    case = _metrics('case', active['case'], warmup, end, healthy, windows)
    clean = ref['clean'] + case['clean']
    occupied = ref['occupied'] + case['occupied']
    false = ref['false_starts'] + case['false_starts']
    reasons = []
    # Invalid or missing coverage has already stopped the readback. Apply
    # both limits using exact integer inequalities, including boundary ties.
    if not clean:
        reasons.append('NO_CLEAN')
    else:
        if false*3600 > clean:
            reasons.append('FALSE_STARTS')
        if occupied*50 > clean:
            reasons.append('OCCUPANCY')
    if not case['consequential']:
        reasons.append('NO_EVENTS')
    return dict(arms=[ref, case], eligible=not reasons, reasons=reasons,
                identical_prefix_s=prefix, prefix_score_mismatch_s=[], formal_rank=None, admitted=False)
