"""Independent replay of a passive, closed historical selection transcript.

The caller authenticates the ordered cells and policy and rejects duplicate
JSON fields before decoding. No producer, monitor, solver or participant is
loaded here. Agreement covers possible decisions and projected data only,
not host isolation, source authenticity or chronology.
"""
from hashlib import sha256

VERSION = 'plantarena.boundary.policy.v1'
WATER = 'water.scheduled_standby_test@0.2.1'
ROBOT = 'robot.inspection_pickup_hold@0.2.1'
PORT = 'instrument.reported'


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _fields(obj, fields):
    _check(type(obj) is dict and len(obj) == len(fields) and all(type(k) is str for k in obj)
           and obj.keys() == set(fields), 'Missing or extra fields')


def _same(actual, expected):
    """Compare JSON data without treating true, 1, 1.0 or signed zeros as identical."""
    _check(type(actual) is type(expected), 'Wrong transcript value type')
    if type(expected) is dict:
        _fields(actual, expected)
        for key in expected:
            _same(actual[key], expected[key])
    elif type(expected) is list:
        _check(len(actual) == len(expected), 'Wrong transcript list length')
        for value, target in zip(actual, expected):
            _same(value, target)
    elif type(expected) is float:
        _check(actual.hex() == expected.hex(), 'Changed released float')
    else:
        _check(actual == expected, 'Changed transcript value')


def _subset(names, permitted, minimum=0):
    _check(type(names) is list and minimum <= len(names) <= len(permitted)
           and all(type(n) is str and n in permitted for n in names)
           and len(names) == len(set(names)), 'Unknown or duplicate grant')


def _integer(n, low, high):
    _check(type(n) is int and low <= n <= high, 'Invalid integer or limit')


def _policy(p):
    _fields(p, ('version', 'seed', 'allowed_cases', 'knowledge', 'observation_ports',
                'history_ticks', 'feedback', 'method', 'budget'))
    _same(p['version'], VERSION)
    _integer(p['seed'], 0, 2147483647)
    _subset(p['allowed_cases'], (WATER, ROBOT), 1)
    _subset(p['knowledge'], ('semantic', 'unit', 'scale'))
    _subset(p['observation_ports'], (PORT,))
    if p['observation_ports']:
        _integer(p['history_ticks'], 1, 100)
    else:
        _same(p['history_ticks'], 0)
    _check(type(p['feedback']) is str and p['feedback'] in ('none', 'coverage'), 'Unknown feedback')
    method = p['method']
    _check(type(method) is str and method in ('first', 'coverage', 'high_scale', 'trend'), 'Unknown selector')
    if method == 'coverage':
        _same(p['feedback'], 'coverage')
    elif method == 'high_scale':
        _check('scale' in p['knowledge'], 'Missing scale grant')
    elif method == 'trend':
        _check(p['history_ticks'] >= 2, 'Insufficient trend history')
    budget = p['budget']
    _fields(budget, ('episodes', 'sim_ticks', 'model_calls'))
    _integer(budget['episodes'], 2, 128)
    _check(budget['episodes'] % 2 == 0, 'Budget must cover whole pairs')
    _integer(budget['sim_ticks'], 2, 1_000_000)
    _same(budget['model_calls'], 0)


def _signals(cell, water):
    header = cell['header']
    _fields(header, ('abi', 'port', 'sample_period_s', 'semantic', 'unit', 'scale'))
    scale = header['scale']
    if water:
        _check(type(scale) is float and 8 <= scale <= 16, 'Bad storage scale')
    else:
        _same(scale, 1)
    _same(header, dict(abi='plantarena.passive.v1', port=PORT, sample_period_s=1,
                       semantic='stored_volume' if water else 'inspection_fixture_occupancy',
                       unit='m3' if water else 'item', scale=scale))
    _same(cell['warmup'], 60 if water else 1)
    _check(type(cell['end']) is int and cell['end'] > cell['warmup'], 'Invalid observation horizon')
    values = cell['values']
    _fields(values, ('reference', 'case'))
    for row in values.values():
        _check(type(row) is list and len(row) == cell['end'], 'Incomplete public arm')
        if water:
            _check(all(type(v) is float and -1e-5 <= v <= scale+1e-5 for v in row),
                   'Invalid storage reading')
        else:
            _check(all(type(v) is int and v in (0, 1) for v in row), 'Invalid fixture reading')


def _catalog(cells, policy):
    _check(type(cells) is list, 'Expected an ordered cell list')
    aliases = {}
    for index, cell in enumerate(cells):
        _check(type(cell) is dict and type(cell.get('status')) is str and
               cell['status'] in ('verified', 'withheld'), 'Unknown cell disposition')
        if cell['status'] == 'withheld':
            continue
        _check(type(cell['domain']) is str and cell['domain'] in ('water', 'robot'), 'Unknown domain')
        water = cell['domain'] == 'water'
        _same(cell['case_id'], WATER if water else ROBOT)
        _check(type(cell['join']) is str and cell['join'] in (
            ('downstream', 'upstream') if water else ('handoff',)), 'Invalid group')
        if cell['case_id'] not in policy['allowed_cases']:
            continue
        _signals(cell, water)
        label = f"plantarena:{policy['seed']}:{len(aliases)}".encode('ascii')
        alias = sha256(label).hexdigest()[:24]
        _check(alias not in aliases, 'Alias collision')
        aliases[alias] = index
    _check(aliases, 'No eligible and authorized pair')
    return aliases


def _view(options, cells, policy, done):
    choices = []
    for alias, index in options:
        choice = {'alias': alias}
        if policy['knowledge']:
            choice['inventory'] = {k: cells[index]['header'][k] for k in policy['knowledge']}
        choices.append(choice)
    view = dict(choices=choices)
    if done and policy['feedback'] == 'coverage':
        # Derive each count from the accepted prefix, independent of producer state.
        def group(i):
            return cells[i]['domain'], cells[i]['join']
        visited = [group(i) for i in done]
        view['coverage'] = {a: visited.count(group(i)) for a, i in options}
    if done and policy['history_ticks']:
        previous = cells[done[-1]]['values']['case']
        view['history'] = dict(port=PORT, values=previous[-policy['history_ticks']:])
    return view


def _choice(message, method):
    """Use only the authorized projection. All ties favor the smallest alias."""
    first = message['choices'][0]['alias']
    if method == 'high_scale':
        return min((-c['inventory']['scale'], c['alias']) for c in message['choices'])[1]
    if method == 'coverage' and 'coverage' in message:
        return min((n, key) for key, n in message['coverage'].items())[1]
    if method == 'trend' and 'history' in message:
        history = message['history']['values']
        if history[0] <= history[-1]:
            return message['choices'][-1]['alias']
    return first


def verify(cells: list[dict], policy: dict, record: dict) -> bool:
    """Require every authorized request, choice, charge and the earliest stop."""
    _policy(policy)
    _fields(record, ('indices', 'episodes', 'sim_ticks', 'scored', 'model_calls', 'stop', 'turns'))
    turns = record['turns']
    _check(type(turns) is list and len(turns) <= policy['budget']['episodes']//2, 'Invalid turn count')
    try:
        remaining = _catalog(cells, policy)
        limits = policy['budget']
        indices = []
        spent = 0
        while remaining and 2*len(indices) < limits['episodes']:
            options = [(a, i) for a, i in sorted(remaining.items())
                       if 2*cells[i]['end'] <= limits['sim_ticks']-spent]
            if not options:
                break
            n = len(indices)
            _check(n < len(turns), 'Premature transcript stop')
            message = _view(options, cells, policy, indices)
            selected = _choice(message, policy['method'])
            index = remaining.pop(selected)
            charge = 2*cells[index]['end']
            _same(turns[n], dict(turn=n+1, request=message, selected=selected, episodes=2, sim_ticks=charge))
            indices.append(index)
            spent += charge
        _check(len(turns) == len(indices), 'Unexpected additional turn')
        episodes = 2*len(indices)
        stop = 'exhausted' if not remaining else 'episodes' if episodes == limits['episodes'] else 'ticks'
        scored = sum(2*(cells[i]['end']-cells[i]['warmup']) for i in indices)
        totals = dict(indices=indices, episodes=episodes, sim_ticks=spent, scored=scored,
                      model_calls=0, stop=stop)
        for field, value in totals.items():
            _same(record[field], value)
        return True
    except KeyError as exc:
        raise ValueError('Missing cell field') from exc
