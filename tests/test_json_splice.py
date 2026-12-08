"""M1e-a revision 17: the cached order-history splice writes exactly json.dumps(row, allow_nan=False)."""
import copy
import json
import math

import pytest

from sim.materialflow.json_splice import SENTINEL, CachedListJSON, SpliceStats, dumps_with_list


def full(row):
    return json.dumps(row, allow_nan=False)


def entry(i):
    return {'loading': {'item': f'B{i:03d}', 'mass': 1.0 / (i + 3), 'pose': [0.1 * i, -2.5e-7, 1e21]},
            'unloading': {'route': 'GOOD', 'note': 'ü→✓'}, 'unload_events': [{'tick': i, 'x': None, 'ok': True}],
            'inspection': None}


def row_with(history, frame=0):
    return {'frame': frame, 'sim_s': frame * 1 / 120, 'control': {'state': 'LOAD', 'order_history': history, 'z': 0.0}}


def test_growing_history_equals_full_dumps():
    cache, stats, hist = CachedListJSON(), SpliceStats(), []
    for frame in range(60):
        if frame % 3 == 0:
            hist.append(copy.deepcopy(entry(frame)))
        row = row_with(hist, frame)
        assert dumps_with_list(row, ('control', 'order_history'), cache, stats) == full(row)
        assert row['control']['order_history'] is hist  # restored
    assert stats.spliced == 60 and stats.fallback == 0 and cache.rebuilds == 1


def test_empty_and_single():
    for hist in ([], [entry(1)]):
        row = row_with(hist)
        assert dumps_with_list(row, ('control', 'order_history'), CachedListJSON()) == full(row)


def test_nested_path_like_trace_row():
    hist = [entry(i) for i in range(4)]
    row = {'tick': 7, 'handling': {'order_history': hist, 'state': 'X'}, 'items': {'B001': {'p': [1.5, 2.25]}}}
    assert dumps_with_list(row, ('handling', 'order_history'), CachedListJSON()) == full(row)


def test_list_replaced_rebuilds():
    cache = CachedListJSON()
    a = [entry(1), entry(2)]
    dumps_with_list(row_with(a), ('control', 'order_history'), cache)
    b = [entry(5)]
    row = row_with(b)
    assert dumps_with_list(row, ('control', 'order_history'), cache) == full(row)
    assert cache.rebuilds == 2


def test_shrink_and_entry_swap_rebuild():
    cache = CachedListJSON()
    hist = [entry(1), entry(2), entry(3)]
    dumps_with_list(row_with(hist), ('control', 'order_history'), cache)
    hist.pop()
    row = row_with(hist)
    assert dumps_with_list(row, ('control', 'order_history'), cache) == full(row)
    hist[0] = entry(9)  # same length, different object at an index
    row = row_with(hist)
    assert dumps_with_list(row, ('control', 'order_history'), cache) == full(row)
    assert cache.rebuilds == 3


def test_sentinel_collision_falls_back():
    stats = SpliceStats()
    row = row_with([entry(1)])
    row['other'] = SENTINEL
    assert dumps_with_list(row, ('control', 'order_history'), CachedListJSON(), stats) == full(row)
    assert stats.fallback == 1 and stats.spliced == 0


def test_missing_or_non_list_falls_back():
    stats = SpliceStats()
    row = {'frame': 1, 'control': {'state': 'IDLE'}}
    assert dumps_with_list(row, ('control', 'order_history'), CachedListJSON(), stats) == full(row)
    row = {'frame': 1, 'control': {'order_history': None}}
    assert dumps_with_list(row, ('control', 'order_history'), CachedListJSON(), stats) == full(row)
    assert stats.fallback == 2


def test_nan_still_raises():
    with pytest.raises(ValueError):
        dumps_with_list(row_with([{'x': math.nan}]), ('control', 'order_history'), CachedListJSON())
    row = row_with([entry(1)])
    row['sim_s'] = math.inf
    with pytest.raises(ValueError):
        dumps_with_list(row, ('control', 'order_history'), CachedListJSON())
    assert row['control']['order_history'][0]['loading']['item'] == 'B001'  # restored after the error
