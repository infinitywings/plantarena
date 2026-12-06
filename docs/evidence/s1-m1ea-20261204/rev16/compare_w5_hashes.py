"""M1e-a revision 16 acceptance item 4: the recorded identities must not change.

For each named check, read <outputs>/<check>/summary.json, require passed, and require every declared row or chain
hash to equal the one W5's acceptance recorded in docs/evidence/s1-w5-20261204/<check>_summary.json.
Writes a JSON verdict and exits 0 only if every check passes.
"""
import argparse
import json
import sys
from pathlib import Path

CHECKS = ('r4p1_replay', 'r4p1_gap', 'r4p1_repeat', 'e2e_received', 'e2e_diverted', 'e2e_refused',
          'c2p1_replay', 'c2p1d_deny', 'c2p1d2_deny', 'c3p1_replay')
KEYS = ('plc_trace_sha256_of_rows', 'legacy_projection_sha256_of_rows', 'w1_projection_sha256_of_rows',
        'rows_sha256', 'w1_projection_rows_sha256', 'chain_sha256')


def hashes(d, path='', out=None):
    out = {} if out is None else out
    if isinstance(d, dict):
        for k, v in d.items():
            if k in KEYS and isinstance(v, str):
                out[path + k] = v
            hashes(v, path + k + '.', out)
    elif isinstance(d, list):
        for i, v in enumerate(d):
            hashes(v, f'{path}{i}.', out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('outputs', type=Path)
    ap.add_argument('--w5', type=Path, default=Path('docs/evidence/s1-w5-20261204'))
    ap.add_argument('--output', type=Path, required=True)
    a = ap.parse_args()
    rows, ok = {}, True
    for c in CHECKS:
        ref = hashes(json.loads((a.w5 / f'{c}_summary.json').read_text(encoding='utf-8')))
        p = a.outputs / c / 'summary.json'
        if not p.exists():
            rows[c] = {'passed': None, 'equal': False, 'missing': str(p)}
            ok = False
            continue
        s = json.loads(p.read_text(encoding='utf-8'))
        got = hashes(s)
        diff = {k: {'w5': ref.get(k), 'now': got.get(k)} for k in sorted(set(ref) | set(got)) if ref.get(k) != got.get(k)}
        equal = bool(ref) and not diff
        rows[c] = {'passed': s.get('passed'), 'equal': equal, 'hashes': got, 'differences': diff}
        ok = ok and s.get('passed') is True and equal
    a.output.write_text(json.dumps({'passed': ok, 'checks': rows}, indent=2), encoding='utf-8')
    print(json.dumps({c: [r['passed'], r['equal']] for c, r in rows.items()}))
    print('all passed and equal to W5:', ok)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
