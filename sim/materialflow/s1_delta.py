"""Lossless S1 order-history streams. Separate on-disk names prevent legacy misreads.

Each JSON line is [ordinal, prefix length, appended records, row with marker].
Only completed, deep-copied orders can be referenced. No controller uses these files.
The commit sidecar is required, even for an empty stream. Keep unfinished files.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path

PARENTS = {'trace.jsonl.gz': 'handling', 'handling_physics_witnesses.jsonl.gz': 'control'}
VERSION = 's1-history-v1'
MARK = '__s1_completed_orders_v1__'
TOKEN = json.dumps(MARK).encode('ascii')
SEP = b',\t'


def _check(ok, why):
    if not ok:
        raise ValueError('S1 history: ' + why)


def _json(value):
    return json.dumps(value, allow_nan=False).encode('ascii')


def paths(path):
    path = Path(path)
    data = path.with_name(path.name.replace('.jsonl.gz', '.delta.jsonl.gz'))
    return data, data.with_suffix('.sha256.json')


class Writer:
    def __init__(self, logical):
        path = Path(logical)
        self.name = path.name
        self.parent = PARENTS[path.name]
        self.data, self.meta = paths(path)
        _check(not path.exists() and not self.meta.exists(), 'conflicting witness')
        self.file = gzip.open(self.data, 'xb', compresslevel=1)
        self.count = 0
        self.entries = []
        self.saved = []
        self.digest = hashlib.sha256()

    def write_row(self, row):
        obj = row[self.parent]
        history = obj['order_history']
        n = len(self.entries)
        _check(isinstance(history, list) and len(history) >= n and
               all(history[i] is item for i, item in enumerate(self.entries)), 'changed prefix')
        tail = history[n:]
        fragments = [_json(item) for item in tail]
        _check(all(isinstance(item, dict) for item in tail), 'invalid order')
        obj['order_history'] = MARK
        try:
            raw = _json(row)
        finally:
            obj['order_history'] = history
        _check(raw.count(TOKEN) == 1, 'ambiguous marker')
        line = b'[' + SEP.join((str(self.count).encode(), str(n).encode(),
                                b'[' + b', '.join(fragments) + b']', raw)) + b']\n'
        self.file.write(line)
        self.digest.update(line)
        self.entries.extend(tail)
        self.saved.extend(fragments)
        self.count += 1

    def flush(self):
        self.file.flush()

    def close(self):
        self.file.close()
        _check(self.saved == [_json(item) for item in self.entries], 'completed order mutated')
        receipt = dict(format=VERSION, logical=self.name, rows=self.count, orders=len(self.entries),
                       sha256=self.digest.hexdigest(), newline=os.linesep)
        with self.meta.open('x', encoding='utf-8') as stream:
            json.dump(receipt, stream, indent=2)


def _parts(path):
    path = Path(path)
    data, side = paths(path)
    manifest = path.parent / 'manifest.json'
    declared = None
    if manifest.is_file():
        declared = json.loads(manifest.read_bytes()).get('s1_speed_mode')
    _check(not path.exists() and declared in (None, 'optimized'), 'ambiguous log version')
    info = json.loads(side.read_bytes())
    digest = hashlib.sha256()
    _check(info['newline'] in ('\n', '\r\n'), 'invalid line ending')
    count = total = 0
    with gzip.open(data, 'rb') as file:
        for line in file:
            digest.update(line)
            _check(line.startswith(b'[') and line.endswith(b']\n'), 'truncated row')
            i, prefix, tail, body = line[1:-2].split(SEP)
            _check(i == str(count).encode() and prefix == str(total).encode(), 'broken sequence')
            _check(body.count(TOKEN) == 1, 'missing or ambiguous marker')
            added = json.loads(tail) if tail != b'[]' else []
            _check(isinstance(added, list) and all(isinstance(x, dict) for x in added), 'invalid append')
            count += 1
            total += len(added)
            yield body, added
    _check(info == dict(format=VERSION, logical=path.name, rows=count, orders=total,
                        sha256=digest.hexdigest(), newline=info['newline']), 'invalid stream receipt')


def restored(path):
    """Yield original bytes with platform line endings. Exhaust to verify the receipt."""
    newline = json.loads(paths(path)[1].read_bytes())['newline'].encode('ascii')
    history = b'[]'
    for body, added in _parts(path):
        if added:
            history = history[:-1] + (b', ' if history != b'[]' else b'') + _json(added)[1:]
        yield body.replace(TOKEN, history, 1) + newline


def records(path):
    """Read-only consumers. Lists are per row, completed entries are shared immutable data."""
    path = Path(path)
    if path.name in PARENTS:
        data, side = paths(path)
        if data.exists() or side.exists() or not path.exists():
            history = []
            for body, added in _parts(path):
                history.extend(added)
                row = json.loads(body)
                parent = row[PARENTS[path.name]]
                _check(parent['order_history'] == MARK, 'wrong field')
                parent['order_history'] = history.copy()
                yield row
            return
        manifest = path.parent / 'manifest.json'
        if manifest.is_file():
            _check(json.loads(manifest.read_bytes()).get('s1_speed_mode') != 'optimized', 'missing delta')
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8') as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Verify or export a complete S1 delta using its logical path')
    parser.add_argument('path', type=Path)
    parser.add_argument('--export', type=Path)
    args = parser.parse_args()
    if args.export:
        if args.export.resolve().parent == args.path.resolve().parent:
            parser.error('export to a different directory')
        with gzip.open(args.export, 'xb', compresslevel=1) as stream:
            for line in restored(args.path):
                stream.write(line)
    else:
        print(sum(1 for _ in records(args.path)), 'verified rows')
