"""M1e-a revision 17 acceptance 2: byte identity of the cached order-history splice on a stored run's rows.

Reads a run's handling witness and trace streams (read-only). For the checked rows (every Nth row, plus the first row
after every change of the order-history length) it requires:
  * json.dumps(row, allow_nan=False) equals the stored line, and
  * the revision-17 splice, fed from one persistent append-only list in stream order, equals the stored line.
Every history length must occur among the checked rows of each stream, with zero fallbacks.

Usage: python setup/verify_history_splice.py RUN_ATTEMPT_FOLDER --out OUT.json [--orders 20]
"""
import argparse
import gzip
import json
from pathlib import Path
import statistics
import sys
import time
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.materialflow.json_splice import CachedListJSON, SpliceStats, dumps_with_list  # noqa: E402

STREAMS = {
    'handling_physics_witnesses.jsonl.gz': {'path': ('control', 'order_history'), 'stride': 500},
    'trace.jsonl.gz': {'path': ('handling', 'order_history'), 'stride': 25},
}


def get(row, path):
    for key in path:
        row = row[key]
    return row


def check_stream(file: Path, path, stride, orders, timing_from_s):
    cache, stats, hist = CachedListJSON(), SpliceStats(), []
    rows = checked = 0
    full_equal = splice_equal = 0
    differences, prefix_changes, lengths_checked = [], [], set()
    last_len, last_sim = None, None
    t_full, t_splice = [], []
    t0 = time.monotonic()
    with gzip.open(file, 'rt', encoding='utf-8') as stream:
        for line in stream:
            text = line[:-1] if line.endswith('\n') else line
            row = json.loads(text)
            stored = get(row, path)
            n = len(stored)
            changed = n != last_len
            if rows % stride == 0 or changed:
                checked += 1
                lengths_checked.add(n)
                # Feed the persistent list in stream order, as the driver's CellControl.history grows.
                if n < len(hist) or stored[:len(hist)] != hist:
                    prefix_changes.append({'row': rows, 'stored_len': n, 'held_len': len(hist)})
                    hist = list(stored)
                else:
                    hist.extend(stored[len(hist):])
                f = json.dumps(row, allow_nan=False)
                full_equal += f == text
                parent = get(row, path[:-1])
                parent[path[-1]] = hist
                s = dumps_with_list(row, path, cache, stats)
                splice_equal += s == text
                if f != text or s != text:
                    if len(differences) < 20:
                        differences.append({'row': rows, 'sim_s': row.get('sim_s'), 'history_len': n,
                                            'full_equal': f == text, 'splice_equal': s == text})
                sim_s = row.get('sim_s')
                if sim_s is not None and sim_s >= timing_from_s:
                    a = time.perf_counter(); zlib.compress(json.dumps(row, allow_nan=False).encode(), 1)
                    b = time.perf_counter(); zlib.compress(dumps_with_list(row, path, cache).encode(), 1)
                    c = time.perf_counter(); t_full.append(b - a); t_splice.append(c - b)
            last_len = n
            last_sim = row.get('sim_s', last_sim)
            rows += 1
    expected = set(range(orders + 1))
    out = {
        'file': file.name, 'path': list(path), 'stride': stride, 'rows': rows, 'checked_rows': checked,
        'full_dumps_equal': full_equal, 'splice_equal': splice_equal,
        'history_splice_rows': stats.spliced, 'history_splice_fallbacks': stats.fallback,
        'cache_rebuilds': cache.rebuilds, 'prefix_changes': prefix_changes,
        'history_lengths_checked': sorted(lengths_checked),
        'missing_history_lengths': sorted(expected - lengths_checked),
        'first_differences': differences, 'last_sim_s': last_sim, 'read_wall_s': round(time.monotonic() - t0, 1),
        'timing_window_from_s': timing_from_s, 'timing_rows': len(t_full),
        'mean_full_dumps_zlib1_ms': round(statistics.fmean(t_full) * 1e3, 3) if t_full else None,
        'mean_splice_dumps_zlib1_ms': round(statistics.fmean(t_splice) * 1e3, 3) if t_splice else None,
    }
    # One rebuild for the first list; prefix changes would add more and also fail the check.
    out['passed'] = bool(full_equal == checked and splice_equal == checked and stats.fallback == 0
                         and not prefix_changes and not out['missing_history_lengths'])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('folder', type=Path)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--orders', type=int, default=20)
    ap.add_argument('--timing-window-s', type=float, default=250.0)
    ap.add_argument('--final-sim-s', type=float, default=3302.55,
                    help="the stored run's last simulated second; timing uses the last --timing-window-s before it")
    a = ap.parse_args()
    timing_from = a.final_sim_s - a.timing_window_s
    results = {name: check_stream(a.folder / name, spec['path'], spec['stride'], a.orders, timing_from)
               for name, spec in STREAMS.items()}
    report = {'schema': 'plantarena.m1ea.rev17_history_splice_identity.v1', 'folder': a.folder.name,
              'streams': results, 'passed': all(r['passed'] for r in results.values())}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk not in ('first_differences', 'prefix_changes')}
                      for k, v in results.items()}, indent=1))
    print('PASSED' if report['passed'] else 'FAILED')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
