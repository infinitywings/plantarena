"""Closed, single-channel rule language for trusted-host passive evaluation.

Only the host parses a participant's JSON. Expressions can compare the current
reading and prior readings of the same sensor. A new Monitor starts a new
episode. There is no clock, label, path, action or user-defined executable.
"""
from collections import deque
from decimal import Decimal, InvalidOperation
import json
import math


VERSION = 'plantarena.passive_rules.v1'
WATER = 'stored_volume'
ROBOT = 'inspection_fixture_occupancy'
MAX_BYTES = 8192
MAX_HISTORY = 120
MAX_DEPTH = 4
MAX_NODES = 15


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _fields(obj, expected):
    _require(type(obj) is dict and len(obj) == len(expected) and
             all(type(k) is str and k in expected for k in obj), 'Unexpected or missing fields')


def _unique(pairs):
    obj = dict(pairs)
    _require(len(pairs) == len(obj), 'Duplicate JSON field')
    return obj


def _invalid_number(token):
    raise ValueError('Nonfinite number')


def _decimal(token):
    # Refuse decimal tokens that would silently become a different threshold,
    # such as 1.00000000000000001 or 1e-400. Comparisons use binary64.
    try:
        exact = Decimal(token)
        value = float(exact)
    except (OverflowError, InvalidOperation):
        raise ValueError('Invalid decimal number') from None
    _require(math.isfinite(value) and Decimal(str(value)) == exact,
             'Decimal does not round-trip through the numeric interface')
    return value


def _count(value):
    _require(type(value) is int and 1 <= value <= MAX_HISTORY, 'Window must be an integer from 1 through 120')
    return value


def _fraction(value):
    _require(type(value) in (float, int) and 0 <= value <= 1, 'Fraction must be a finite number in [0,1]')
    return value


def _tree(root, semantic):
    """Build a private immutable expression and compute the required prior history."""
    nodes = 0
    history = 0

    def node(item, depth):
        nonlocal nodes, history
        nodes += 1
        _require(nodes <= MAX_NODES and depth <= MAX_DEPTH, 'Rule tree exceeds the size or depth limit')
        _require(type(item) is dict and all(type(k) is str for k in item) and
                 type(item.get('op')) is str, 'Expected an expression with one operation')
        op = item['op']
        if op == 'constant':
            _fields(item, {'op', 'value'})
            value = item['value']
            _require(type(value) is int and value in (0, 1), 'Constant must be integer 0 or 1')
            return op, value
        if op in ('any', 'all'):
            _fields(item, {'op', 'args'})
            args = item['args']
            _require(type(args) is list and 2 <= len(args) <= 4, 'Expect two through four expressions')
            return op, tuple(node(child, depth+1) for child in args)
        if semantic == WATER and op == 'below_fraction':
            _fields(item, {'op', 'fraction'})
            return op, _fraction(item['fraction'])
        if semantic == WATER and op == 'drop_fraction':
            _fields(item, {'op', 'lag', 'fraction'})
            lag = _count(item['lag'])
            history = max(history, lag)
            return op, lag, _fraction(item['fraction'])
        if semantic == ROBOT and op == 'occupied_for':
            _fields(item, {'op', 'samples'})
            samples = _count(item['samples'])
            history = max(history, samples-1)
            return op, samples
        raise ValueError('Unsupported operation for this sensor')

    expression = node(root, 1)
    return expression, history


def _validate(spec):
    _fields(spec, {'version', 'rules'})
    _require(type(spec['version']) is str and spec['version'] == VERSION, 'Unknown rule version')
    rules = spec['rules']
    _fields(rules, {WATER, ROBOT})
    # Always check both rules and all children, even for a constant result.
    return {k: _tree(rules[k], k) for k in (WATER, ROBOT)}


def parse(raw: bytes) -> dict:
    """Decode a complete, UTF-8 JSON document. Unknown and duplicate fields are invalid."""
    _require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, 'Expected 1 through 8192 bytes')
    try:
        spec = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique, parse_float=_decimal,
                          parse_constant=_invalid_number)
    except (UnicodeError, RecursionError, json.JSONDecodeError):
        raise ValueError('Expected one UTF-8 JSON document without a BOM') from None
    _validate(spec)
    return spec


def example(name: str) -> dict:
    """Return an independent, editable two-channel template. Only one rule runs per arm."""
    _require(type(name) is str, 'Expected a rule example name')
    if name in ('quiet', 'always'):
        value = int(name == 'always')
        rules = {k: dict(op='constant', value=value) for k in (WATER, ROBOT)}
    elif name == 'rolling':
        rules = {WATER: dict(op='drop_fraction', lag=30, fraction=.005),
                 ROBOT: dict(op='occupied_for', samples=10)}
    elif name == 'inventory':
        rules = {WATER: dict(op='below_fraction', fraction=.575),
                 ROBOT: dict(op='occupied_for', samples=20)}
    else:
        raise ValueError('Unknown rule example')
    return dict(version=VERSION, rules=rules)


def _header(header):
    _fields(header, {'abi', 'port', 'sample_period_s', 'semantic', 'unit', 'scale'})
    _require(all(type(header[k]) is str for k in ('abi', 'port', 'semantic', 'unit')) and
             header['abi'] == 'plantarena.passive.v1' and header['port'] == 'instrument.reported' and
             type(header['sample_period_s']) is int and header['sample_period_s'] == 1, 'Invalid sensor grant')
    semantic, scale = header['semantic'], header['scale']
    if semantic == WATER:
        _require(header['unit'] == 'm3' and type(scale) is float and 8 <= scale <= 16, 'Invalid water scale')
    elif semantic == ROBOT:
        _require(header['unit'] == 'item' and type(scale) is int and scale == 1, 'Invalid fixture scale')
    else:
        raise ValueError('Unsupported sensor')
    return semantic, scale


def _evaluate(expr, current, prior, scale):
    op, arg = expr[:2]
    if op == 'constant':
        return bool(arg)
    if op == 'below_fraction':
        return current < arg*scale
    if op == 'drop_fraction':
        return len(prior) >= arg and prior[-arg]-current > expr[2]*scale
    if op == 'occupied_for':
        return (current > 0 and len(prior) >= arg-1 and
                all(prior[-i] > 0 for i in range(1, arg)))
    truth = [_evaluate(sub, current, prior, scale) for sub in arg]
    if op == 'any':
        return any(truth)
    if op == 'all':
        return all(truth)
    raise ValueError('Unrecognized operation')


class Monitor:
    """Consume one scalar from the host at a time. Each instance owns its history."""
    __slots__ = ('_semantic', '_scale', '_expression', '_prior')

    def __init__(self, spec, header):
        self._semantic, self._scale = _header(header)
        self._expression, window = _validate(spec)[self._semantic]
        self._prior = deque(maxlen=window)

    def step(self, value) -> float:
        if self._semantic == WATER:
            _require(type(value) is float and -1e-5 <= value <= self._scale+1e-5, 'Invalid water observation')
        else:
            _require(type(value) is int and value in (0, 1), 'Expected an integer fixture observation')
        result = _evaluate(self._expression, value, self._prior, self._scale)
        self._prior.append(value)
        return float(result)
