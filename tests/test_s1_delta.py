import gzip
import json
import os

import pytest

from sim.materialflow.s1_delta import MARK, PARENTS, Writer, paths, records, restored


def build(path, n=4):
    writer = Writer(path)
    key = PARENTS[path.name]
    rows, history = [], []
    for i in range(n):
        if i % 3 == 0:
            history.append({'k': i, 'details': ['\t', -0.0, True, 'μ', None, 2.25e-9]})
        row = {'frame': i, key: {'order_history': history, 'stopped': False}}
        writer.write_row(row)
        assert row[key]['order_history'] is history
        rows.append((json.dumps(row, allow_nan=False) + os.linesep).encode('ascii'))
    writer.close()
    return rows


@pytest.mark.parametrize('name', PARENTS)
def test_long_exact_restore(tmp_path, name):
    path = tmp_path / name
    expected = build(path, 600)
    assert list(restored(path)) == expected
    assert list(records(path)) == [json.loads(x) for x in expected]
    assert len(gzip.decompress(paths(path)[0].read_bytes())) < sum(map(len, expected))/10
    with gzip.open(path, 'wb') as out:
        out.writelines(expected)
    with pytest.raises(ValueError):
        list(records(path))


@pytest.mark.parametrize('edit', ['omit', 'reorder', 'change', 'short', 'no_receipt', 'prefix', 'extra'])
def test_uncommitted_or_altered(tmp_path, edit):
    path = tmp_path / 'trace.jsonl.gz'
    build(path)
    data, side = paths(path)
    lines = gzip.decompress(data.read_bytes()).splitlines(keepends=True)
    if edit == 'omit':
        lines.pop()
    elif edit == 'reorder':
        lines.reverse()
    elif edit == 'change':
        lines[0] = lines[0].replace(b'false', b'true')
    elif edit == 'short':
        lines[-1] = lines[-1][:-1]
    elif edit == 'prefix':
        lines[1] = lines[1].replace(b'[1,\t1,', b'[1,\t0,')
    elif edit == 'extra':
        lines.append(lines[1])
    else:
        side.unlink()
    data.write_bytes(gzip.compress(b''.join(lines)))
    for decoder in (records, restored):
        with pytest.raises((ValueError, FileNotFoundError)):
            list(decoder(path))


def test_immutable_and_bad_rows(tmp_path):
    path = tmp_path / 'trace.jsonl.gz'
    w = Writer(path)
    order = {'n': 0}
    row = {'handling': {'order_history': [order]}}
    w.write_row(row)
    for bad in ({'tag': MARK}, {'charge': float('nan')}, {'handling': {'order_history': []}},
                {'handling': {'order_history': [order.copy()]}}):
        with pytest.raises(ValueError):
            w.write_row({**row, **bad})
        assert row['handling']['order_history'] == [order]
    order['n'] = 1
    with pytest.raises(ValueError):
        w.close()
    assert not paths(path)[1].exists()


def test_legacy(tmp_path):
    path = tmp_path / 'trace.jsonl.gz'
    path.write_bytes(gzip.compress(b'{"tick":1}\r\n'))
    assert list(records(path)) == [{'tick': 1}]
    (tmp_path / 'manifest.json').write_text('{"s1_speed_mode":"optimized"}')
    with pytest.raises(ValueError):
        list(records(path))
