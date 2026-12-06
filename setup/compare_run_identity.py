"""Identity comparison of two native robot cycle runs (M1e-a revision 15 gate).

Declared in docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md, "Fifth continuation" (identity check and its exemptions).

  python setup/compare_run_identity.py <series A folder> <series B folder> --output <report.json>
      [--changed-source sim/materialflow/x.py ...] [--prefix]

Every file of attempt_1 and the series' motion-client trace is compared. A gzip file is compared on its decompressed
bytes, every other file on its bytes. Where the bytes differ, JSON and JSON-lines files are compared again after the
declared exemptions are removed:
  - wall-clock fields anywhere: exchange_ms, exchange_wall_s, mean_exchange_ms, max_exchange_ms, ack_wall_ms,
    ros2_ack_wall_ms;
  - ros2_control_startup.json: wall_s, app_updates_until_ready; runtime_identity.json and the PLC ready files: pid,
    started_utc, output; motion-client trace: wall_s, wall;
  - the series' own output folder, normalised to <SERIES> wherever a string names it;
  - the files revision 15 changes (--changed-source): their manifest source_sha256 entries and their copies under
    source/; profile_sections.json.
Text logs and stderr files are listed, not judged. Any other difference is a finding: the report names the file, the
first differing record and the differing key paths.

--precheck-exemptions applies exemption 5, declared from the repeatability pre-check (rev15_before against the first
240 s of smoke_v8) before any before/after comparison: the motion client's clock_s on its asynchronous `result` events
and the matching receipt frame and sim_s of ros2_requests.json results (record-only, never read by control); the
native-line owner's owner_wall_s and wall_duration_s (time.monotonic); native frame PNGs are listed with their pixel comparison and do not
carry the gate (the renderer is not reproducible run to run).

--exemption-6 (declared in the same doc, "Exemption 6 and the re-read", after the revision 15 results and before the
re-read of the stored segments) adds: dry_plc_summary.json ready.pid; process_started pid and group in the owner's
io_events.jsonl; loaded_modules.json modules as a multiset of lower-cased paths; *_prof.realdata listed when the sizes
match and the _prof.intdata count file is byte-equal; native_line/result.json wet_plc.trace_sha256_chain when it
equals the chain recomputed from that run's own wet_plc_trace.jsonl; native_recording.json per-frame PNG sha256;
packaging.png listed with its pixel comparison; the process id in robot.urdf's mesh folder name; robot_hardware.json
asset_layers as a multiset with anonymous layer addresses normalised.

--prefix compares B's per-frame streams with the first records of A's (A a longer run of the same code; the repeat-
ability pre-check): JSON-lines files on their first len(B) lines, native frame PNGs present in B, the other files
are listed only.
"""
import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path

GLOBAL_KEYS = {'exchange_ms', 'exchange_wall_s', 'mean_exchange_ms', 'max_exchange_ms', 'ack_wall_ms', 'ros2_ack_wall_ms'}
FILE_KEYS = {'ros2_control_startup.json': {'wall_s', 'app_updates_until_ready'},
             'runtime_identity.json': {'pid', 'started_utc', 'output'},
             'dry_plc_ready.json': {'pid', 'started_utc', 'output'},
             'dry_plc_runtime/ready.json': {'pid', 'started_utc', 'output'},
             'MOTION_CLIENT_TRACE': {'wall_s', 'wall'}}
TEXT_ONLY = ('.log', '.txt')
PRECHECK = {'on': False}
EX6 = {'on': False}


def precheck(rel, o):
    """Exemption 5 (pre-check): remove the asynchronous observation stamps named in the module docstring."""
    if not PRECHECK['on'] or not isinstance(o, dict):
        return o
    if rel == 'MOTION_CLIENT_TRACE' and o.get('event') == 'result':
        return {k: v for k, v in o.items() if k != 'clock_s'}
    if rel == 'native_line/owner/io_events.jsonl':
        drop = ('owner_wall_s', 'wall_duration_s') + (('pid', 'group') if EX6['on'] and o.get('event') == 'process_started' else ())
        return {k: v for k, v in o.items() if k not in drop}
    if rel == 'ros2_requests.json' and isinstance(o.get('results'), dict):
        return {**o, 'results': {t: {k: v for k, v in r.items() if k not in ('frame', 'sim_s')} for t, r in o['results'].items()}}
    return o


def wet_chain(trace):
    h = hashlib.sha256()
    with open(trace, 'rb') as f:
        for line in f:
            h.update(line[:-1] if line.endswith(b'\n') else line)
    return h.hexdigest()


def exemption6(rel, o, path, notes):
    """Exemption 6 on one parsed JSON document (see the module docstring)."""
    if not EX6['on'] or not isinstance(o, dict):
        return o
    o = json.loads(json.dumps(o))
    if rel == 'dry_plc_summary.json' and isinstance(o.get('ready'), dict):
        o['ready'].pop('pid', None)
    elif rel == 'loaded_modules.json' and isinstance(o.get('modules'), list):
        o['modules'] = sorted(str(m).lower() for m in o['modules'])
    elif rel == 'native_line/result.json' and isinstance(o.get('wet_plc'), dict):
        recorded = o['wet_plc'].get('trace_sha256_chain'); recomputed = wet_chain(path.parent / 'wet_plc_trace.jsonl')
        notes.append({'run': path.parent.parent.parent.name, 'chain_recorded': recorded, 'chain_recomputed_matches': recorded == recomputed})
        if recorded == recomputed:
            o['wet_plc'].pop('trace_sha256_chain')
    elif rel == 'native_recording.json' and isinstance(o.get('frames'), list):
        o['frames'] = [{k: v for k, v in f.items() if k != 'sha256'} if isinstance(f, dict) else f for f in o['frames']]
    elif rel == 'robot_hardware.json' and isinstance(o.get('asset_layers'), list):
        o['asset_layers'] = sorted((json.loads(re.sub(r'anon:[0-9A-Fa-f]+:', 'anon:<ADDR>:', json.dumps(x))) for x in o['asset_layers']),
                                   key=lambda x: json.dumps(x, sort_keys=True))
    return o


def png_pixels(pa, pb):
    import numpy as np
    from PIL import Image
    x = np.asarray(Image.open(pa).convert('RGBA'), np.int16); y = np.asarray(Image.open(pb).convert('RGBA'), np.int16)
    if x.shape != y.shape:
        return {'shape_differs': True}
    d = np.abs(x - y).max(axis=2)
    return {'max_abs_diff': int(d.max()), 'changed_pixel_fraction': float((d > 0).mean()), 'changed_over_8_fraction': float((d > 8).mean())}


def strip(o, keys, series):
    if isinstance(o, dict):
        return {k: strip(v, keys, series) for k, v in o.items() if k not in keys}
    if isinstance(o, list):
        return [strip(v, keys, series) for v in o]
    if isinstance(o, str):
        for name in series:
            o = o.replace(name, '<SERIES>')
        return o
    return o


def diff_paths(a, b, path='', out=None, limit=20):
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if k not in a or k not in b:
                out.append(path + '.' + str(k) + (' (only in B)' if k not in a else ' (only in A)'))
            else:
                diff_paths(a[k], b[k], path + '.' + str(k), out, limit)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f'{path} (length {len(a)} vs {len(b)})')
        for i, (x, y) in enumerate(zip(a, b)):
            diff_paths(x, y, f'{path}[{i}]', out, limit)
    elif json.dumps(a) != json.dumps(b):
        out.append(f'{path}: {json.dumps(a)[:120]} vs {json.dumps(b)[:120]}')
    return out


def open_binary(p):
    return gzip.open(p, 'rb') if p.name.endswith('.gz') else open(p, 'rb')


def stream_sha(p):
    h = hashlib.sha256()
    with open_binary(p) as f:
        for chunk in iter(lambda: f.read(1 << 22), b''):
            h.update(chunk)
    return h.hexdigest()


def compare_file(rel, pa, pb, keys, series, changed, prefix):
    rec = {'file': rel}
    if rel.endswith(TEXT_ONLY) or 'stderr' in rel:
        rec['kind'] = 'text_listed_not_judged'
        rec['equal_bytes'] = pa.read_bytes() == pb.read_bytes()
        return rec
    jsonl = rel.endswith('.jsonl') or rel.endswith('.jsonl.gz') or rel == 'MOTION_CLIENT_TRACE'
    if prefix:
        if jsonl:
            return judge_lines(rec, pa, pb, keys, series, prefix=True)
        if rel.startswith('native_frames/') and rel.endswith('.png'):
            rec['verdict'] = 'equal' if pa.read_bytes() == pb.read_bytes() else 'DIFFERENT'
            if rec['verdict'] == 'DIFFERENT':
                rec['pixels'] = png_pixels(pa, pb)
            return rec
        rec['verdict'] = 'listed_whole_file_not_comparable_in_prefix_mode'
        rec['equal_bytes'] = stream_sha(pa) == stream_sha(pb)
        return rec
    rec['sha256'] = [stream_sha(pa), stream_sha(pb)]
    if rec['sha256'][0] == rec['sha256'][1]:
        rec['verdict'] = 'equal'; return rec
    if EX6['on'] and rel == 'packaging.png':
        rec['verdict'] = 'listed_not_reproducible_renderer'; rec['pixels'] = png_pixels(pa, pb); return rec
    if EX6['on'] and rel.endswith('_prof.realdata'):
        ia, ib = pa.with_name(pa.name[:-len('realdata')] + 'intdata'), pb.with_name(pb.name[:-len('realdata')] + 'intdata')
        same = pa.stat().st_size == pb.stat().st_size and ia.exists() and ib.exists() and stream_sha(ia) == stream_sha(ib)
        rec['verdict'] = 'listed_profiler_wall_timings' if same else 'DIFFERENT'; rec['sizes_and_intdata_equal'] = same; return rec
    if EX6['on'] and rel == 'robot.urdf':
        ta, tb = (re.sub(rb'ros2_control_urdf_\d+_', b'ros2_control_urdf_<PID>_', p.read_bytes()) for p in (pa, pb))
        rec['verdict'] = 'equal_after_declared_exemptions' if ta == tb else 'DIFFERENT'; return rec
    if PRECHECK['on'] and rel.startswith('native_frames/') and rel.endswith('.png'):
        rec['verdict'] = 'listed_not_reproducible_renderer'; rec['pixels'] = png_pixels(pa, pb); return rec
    if jsonl:
        return judge_lines(rec, pa, pb, keys, series)
    if rel.endswith('.json'):
        da, db = open_binary(pa).read(), open_binary(pb).read()
        try:
            a, b = json.loads(da.decode('utf-8-sig')), json.loads(db.decode('utf-8-sig'))
        except ValueError:
            rec['verdict'] = 'DIFFERENT'; return rec
        if rel == 'manifest.json':
            for m in (a, b):
                for c in changed:
                    m.get('source_sha256', {}).pop(c, None)
        notes = []
        a, b = strip(exemption6(rel, precheck(rel, a), pa, notes), keys, series), strip(exemption6(rel, precheck(rel, b), pb, notes), keys, series)
        if notes:
            rec['exemption_6'] = notes
        if a == b:
            rec['verdict'] = 'equal_after_declared_exemptions'
        else:
            rec['verdict'] = 'DIFFERENT'; rec['differences'] = diff_paths(a, b)
        return rec
    rec['verdict'] = 'DIFFERENT'
    return rec


def judge_lines(rec, pa, pb, keys, series, prefix=False):
    rel = rec['file']
    """Line by line; in prefix mode A (the longer run) is read only as far as B goes."""
    n = 0; stripped = 0
    with open_binary(pa) as fa, open_binary(pb) as fb:
        while True:
            y = fb.readline(); x = fa.readline()
            if not y:
                if x and not prefix:
                    rec['verdict'] = 'DIFFERENT'; rec['extra_lines_in'] = 'A'; rec['lines'] = n; return rec
                break
            if not x:
                rec['verdict'] = 'DIFFERENT'; rec['extra_lines_in'] = 'B'; rec['lines'] = n; return rec
            if x != y:
                try:
                    a, b = strip(precheck(rel, json.loads(x)), keys, series), strip(precheck(rel, json.loads(y)), keys, series)
                except ValueError:
                    rec['verdict'] = 'DIFFERENT'; rec['first_differing_line'] = n; return rec
                if a != b:
                    rec['verdict'] = 'DIFFERENT'; rec['first_differing_line'] = n; rec['differences'] = diff_paths(a, b)
                    return rec
                stripped += 1
            n += 1
    rec['lines'] = n; rec['lines_equal_only_after_declared_exemptions'] = stripped
    rec['verdict'] = ('equal_prefix' if prefix else 'equal') if not stripped else 'equal_after_declared_exemptions'
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('a'); ap.add_argument('b'); ap.add_argument('--output', required=True)
    ap.add_argument('--changed-source', action='append', default=[])
    ap.add_argument('--prefix', action='store_true')
    ap.add_argument('--precheck-exemptions', action='store_true')
    ap.add_argument('--exemption-6', action='store_true')
    args = ap.parse_args()
    PRECHECK['on'] = args.precheck_exemptions; EX6['on'] = args.exemption_6
    A, B = Path(args.a), Path(args.b)
    series = sorted({A.name, B.name}, key=len, reverse=True)
    roots = {'attempt': (A / 'attempt_1', B / 'attempt_1')}
    files = {}
    for side, root in enumerate(roots['attempt']):
        for p in root.rglob('*'):
            if p.is_file():
                files.setdefault(p.relative_to(root).as_posix(), [None, None])[side] = p
    trace = 'attempt_1_motion_client_trace.jsonl'
    files['MOTION_CLIENT_TRACE'] = [A / trace if (A / trace).exists() else None, B / trace if (B / trace).exists() else None]
    changed = [c.replace('\\', '/') for c in args.changed_source]
    report = {'a': A.name, 'b': B.name, 'mode': 'prefix' if args.prefix else 'whole', 'changed_sources': changed,
              'precheck_exemptions': args.precheck_exemptions, 'exemption_6': args.exemption_6, 'files': []}
    for rel in sorted(files):
        pa, pb = files[rel]
        if rel.startswith('source/') and rel[len('source/'):] in changed or rel.startswith('profile_sections.'):
            report['files'].append({'file': rel, 'verdict': 'exempt_declared', 'present': [pa is not None, pb is not None]}); continue
        if pa is None or pb is None:
            if args.prefix and pb is not None and pa is None:
                report['files'].append({'file': rel, 'verdict': 'DIFFERENT', 'missing_in': 'A'}); continue
            if args.prefix and pa is not None:
                report['files'].append({'file': rel, 'verdict': 'listed_only_in_longer_run'}); continue
            report['files'].append({'file': rel, 'verdict': 'DIFFERENT', 'missing_in': 'A' if pa is None else 'B'}); continue
        keys = GLOBAL_KEYS | FILE_KEYS.get(rel, set())
        report['files'].append(compare_file(rel, pa, pb, keys, series, changed, args.prefix))
    verdicts = {}
    for r in report['files']:
        v = r.get('verdict', r.get('kind')); verdicts[v] = verdicts.get(v, 0) + 1
    report['verdict_counts'] = verdicts
    report['different'] = [r['file'] for r in report['files'] if r.get('verdict') == 'DIFFERENT']
    report['identical'] = not report['different']
    Path(args.output).write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(json.dumps({'verdict_counts': verdicts, 'different': report['different'][:40], 'identical': report['identical']}, indent=1))


if __name__ == '__main__':
    main()
