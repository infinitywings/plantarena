"""Export or replay all four receipt-pinned bench04 traces with the standard library.

Run with Python 3.11+ and -I -B. Both commands require the original build and
four --receipt NAME SHA256 pairs in protocol order. Review also requires
--archive PATH and an independent --archive-sha256. Choose fresh --output
basenames under outputs/plantarena_recovery_20261222/portable.
Only the adjacent audit_recovery_bench.py is loaded. Never extract archive
members, load submitted code, launch a solver or extrapolate a live prefix.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import math
from pathlib import Path
import re
import zipfile

try:
    import lzma
except ImportError:
    lzma = None

READER = '86017c0869aa3bb90bb6e1cb33d432f8f6d7a5ae5c966ba47ddcafc31d133ee7'
HISTORY = '58ba76f127f0b8ad631265d7e60d5dd015fca570bc6551fdd35ff66e17227b89'
COMPILE = '05892a29c83cb61534cc245d387c85ac169af22bbea1a4072ee59b18eea044b2'
ORDER = ('normal', 'refined', 'full', 'unheated')
HEAD = ('build.json', 'inputs.json', 'compile-exit.json', 'recovery_gate_v1.json',
        'recovery_control_v2.json', 'prior-failures.json')
ARM = ('receipt.json', 'plan.json', 'simulation-exit.json', 'simulation.log', 'trace.csv')
MEMBERS = HEAD + tuple(f'{name}/{file}' for name in ORDER for file in ARM)
JAC = 'recover_JacA.bin'
SUCCESS = (b'LOG_SUCCESS       | info    | The initialization finished successfully with 3 homotopy steps.\n'
           b'LOG_SUCCESS       | info    | The simulation finished successfully.\n')
SCOPE = ('Printed bench04 samples and cumulative meters only. Local export checks the compiler '
         'artifacts, Jacobians and retained failures. Portable replay verifies their pinned references '
         'and reads the four original traces. No solver, independent IF97 property check, '
         'between-sample bounds, empirical validation, downstream production or admission.')


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def reader():
    path = Path(__file__).resolve().with_name('audit_recovery_bench.py')
    require(not path.is_symlink() and digest(path.read_bytes().replace(b'\r\n', b'\n')) == READER,
            'Use the registered bench04 audit reader')
    spec = importlib.util.spec_from_file_location('bench04_audit', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


audit = reader()
POOL = audit.POOL
BASE = POOL/'bench04'
PORTABLE = POOL/'portable'


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def pinned(data, expected, name):
    require(digest(data) == expected, 'Digest mismatch '+name)
    value = json.loads(data, object_pairs_hook=audit.unique)
    json.dumps(value, allow_nan=False)
    return value


def pins(build, receipts):
    require(build == audit.V2 and tuple(name for name, _ in receipts) == ORDER,
            'Require the original bench04 build and normal, refined, full, unheated receipts in order')
    values = dict(receipts)
    require(all(re.fullmatch('[0-9a-f]{64}', h) for h in values.values())
            and len(set(values.values())) == 4, 'Expected four distinct external receipt hashes')
    return values


def cap(name):
    return 96*1024*1024 if name.endswith('/trace.csv') else 16384


def local_bytes(path, name):
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= cap(name),
            'Invalid source file '+name)
    return path.read_bytes()


def protocol(get, build):
    info = pinned(get('build.json'), build, 'build.json')
    inputs = pinned(get('inputs.json'), info['inputs'], 'inputs.json')
    exit_info = pinned(get('compile-exit.json'), COMPILE, 'compile-exit.json')
    gate = pinned(get('recovery_gate_v1.json'), audit.GATE, 'gate')
    control = pinned(get('recovery_control_v2.json'), audit.CONTROL, 'control')
    history = pinned(get('prior-failures.json'), HISTORY, 'retained failure references')
    require(info['equations'] > 0 and exit_info['status'] == 0
            and inputs['compiler'] == 'OpenModelica 1.27.1' and inputs['spec'] == audit.GATE
            and inputs['sources']['recovery_control_v2.json'] == audit.CONTROL
            and control['parent_gate'] == audit.GATE and control['simulation']['stop_s'] == 7200
            and gate['evaluation']['scan_s'] == .2 and gate['evaluation']['horizon_s'] == 7200
            and tuple(j['name'] for j in gate['runs']) == ORDER, 'Unexpected acquisition protocol')
    require(history['sha256'] == audit.FROZEN_FAILURES
            and history['bench03']['interrupted_sha256'] == audit.INTERRUPTION
            and history['bench03']['credit'] is False, 'Unexpected history')
    return info, gate, history


def originals(build, expected):
    """Require the complete native acquisition before releasing the portable subset."""
    require(not BASE.is_symlink(), 'Indirect bench folder')
    history = canonical(audit.prior_failures())
    info = audit.bind(BASE, build)
    get = lambda name: history if name == 'prior-failures.json' else local_bytes(BASE/name, name)
    _, gate, _ = protocol(get, build)
    for job in gate['runs']:
        name = job['name']
        folder = BASE/name
        require(not folder.is_symlink() and {p.name for p in folder.iterdir()} == set(ARM) | {JAC},
                'Unexpected arm inventory '+name)
        require(audit.sha(folder/'receipt.json') == expected[name]
                and audit.receipt(folder, job, build, info['jacobian'], True) == expected[name],
                'Original receipt mismatch '+name)
    return get


def arm_bytes(get, job, build, jacobian, receipt):
    name = job['name']
    files = {file: get(f'{name}/{file}') for file in ARM}
    hashes = pinned(files['receipt.json'], receipt, name+'/receipt.json')
    require(set(hashes) == set(ARM[1:]) | {JAC} and hashes[JAC] == jacobian
            and all(digest(files[k]) == hashes[k] for k in ARM[1:]), 'Invalid arm inventory '+name)
    plan = pinned(files['plan.json'], hashes['plan.json'], 'plan.json')
    expected = dict(job, build=build, control=audit.CONTROL, admitted=False, formal_rank=None)
    require(canonical(plan) == canonical(expected), 'Arm plan mismatch '+name)
    command = ['../recover', '-f=../recover_init.xml', '-s=dassl', '-noEventEmit', '-r=trace.csv',
               '-maxStepSize='+str(job['max_step_s'])]
    if job['overrides']:
        command.append('-override='+','.join(f'{k}={v}' for k, v in job['overrides'].items()))
    status = pinned(files['simulation-exit.json'], hashes['simulation-exit.json'], 'simulation-exit.json')
    require(set(status) == {'command', 'status', 'elapsed_s'} and status['command'] == command
            and type(status['status']) is int and status['status'] == 0
            and type(status['elapsed_s']) in (float, int) and 0 < status['elapsed_s'] <= 7200
            and files['simulation.log'] == SUCCESS, 'Unexpected command, duration or native log '+name)
    # Admit no free-text fields, alternate keys or path data in the arm payload.
    for field, obj in [('receipt.json', hashes), ('plan.json', plan), ('simulation-exit.json', status)]:
        require(files[field] == (json.dumps(obj, indent=2, allow_nan=False)+'\n').encode(),
                'Non-native arm JSON '+name+'/'+field)
    raw = files['trace.csv']
    first = raw.find(b'\n')
    require(0 < first < 4096 and digest(raw[:first]) == audit.V2_HEADER and
            not raw[first:].translate(None, b'0123456789eE.+-,\n'), 'Non-numeric trace or header '+name)
    return files, status['elapsed_s'], hashes['trace.csv']


class RawTrace:
    """Supply a read-only byte stream to the unchanged local audit.records reader."""
    def __init__(self, data):
        self.data = data

    def open(self, mode):
        require(mode == 'rb', 'Trace is read-only')
        return io.BytesIO(self.data)


def replay(get, build, receipts, emit=None):
    expected = pins(build, receipts)
    info, gate, history = protocol(get, build)
    if emit:
        for key in HEAD:
            emit(key, get(key))
    result = dict(**audit.SCOPE, source='bench04', scope=SCOPE, production_credit=False,
                  independent_properties_replayed=False, native_artifacts_included=False,
                  reader_lf_sha256=READER, build_sha256=build, receipt_sha256=expected,
                  gate_sha256=audit.GATE, control_sha256=audit.CONTROL, prior_failures=history,
                  order=ORDER, arms={}, failures={})
    seen = set()
    for job in gate['runs']:
        name = job['name']
        files, seconds, pin = arm_bytes(get, job, build, info['jacobian'], expected[name])
        require(pin not in seen, 'Repeated trace across arms')
        seen.add(pin)
        trial = result['arms'][name] = dict(receipt=expected[name], elapsed_s=seconds, trace={})
        frames = audit.records(RawTrace(files['trace.csv']), None, trial['trace'], v2=True)
        audit.arm_trace(frames, name, gate['gates'], True, True, trial)
        require(trial['trace']['sha256'] == pin and trial['trace']['unique_grid'] == 36001
                and trial['trace']['through_s'] == 7200 and trial['complete'], 'Incomplete arm '+name)
        if not trial['observed_checks_passed']:
            result['failures'][name] = [k for k, passed in trial['checks'].items() if not passed]
        if emit:
            for field in ARM:
                emit(name+'/'+field, files[field])
        del files, frames
    comparison = audit.refinement(result['arms']['normal'], result['arms']['refined'], gate['gates'])
    result['refinement'] = comparison
    if not comparison['passed']:
        result['failures']['refinement'] = 'Transition sequence, timing or return difference'
    result['bench_pass'] = not result['failures']
    return result


def pack(get, build, receipts):
    compression = zipfile.ZIP_LZMA if lzma is not None else zipfile.ZIP_DEFLATED
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', allowZip64=False) as archive:
        def emit(name, data):
            meta = zipfile.ZipInfo(name)
            meta.create_system = 3
            meta.external_attr = 0o100644 << 16
            archive.writestr(meta, data, compress_type=compression)
        result = replay(get, build, receipts, emit)
    return stream.getvalue(), result


def unpack(data, archive_pin, build, receipts):
    require(digest(data) == archive_pin, 'Archive digest mismatch')
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        require(tuple(archive.namelist()) == MEMBERS and not archive.comment,
                'Unexpected ZIP members, order, duplicate or comment')
        offset = 0
        method = archive.infolist()[0].compress_type
        require(method in (zipfile.ZIP_LZMA, zipfile.ZIP_DEFLATED), 'Unsupported compression')
        for info in archive.infolist():
            require(info.header_offset == offset and info.filename == info.orig_filename
                    and info.compress_type == method and 0 < info.file_size <= cap(info.filename)
                    and info.external_attr == 0o100644 << 16 and info.create_system == 3
                    and info.date_time == (1980, 1, 1, 0, 0, 0) and not info.comment and not info.extra
                    and info.flag_bits == (2 if method == zipfile.ZIP_LZMA else 0),
                    'Unregistered entry metadata '+info.filename)
            offset += 30 + len(info.filename) + info.compress_size
        require(offset == archive.start_dir, 'Unexpected ZIP payload')
        return replay(archive.read, build, receipts)


def export(destination, build, receipts):
    expected = pins(build, receipts)
    require(not destination.exists(), 'Use a fresh ZIP basename')
    get = originals(build, expected)
    data, result = pack(get, build, receipts)
    originals(build, expected)  # recheck retained files after the long read
    with destination.open('xb') as out:
        out.write(data)
    require(audit.sha(destination) == digest(data), 'Archive changed during export')
    return result


def review(archive, archive_pin, build, receipts):
    require(archive.is_file() and not archive.is_symlink()
            and 0 < archive.stat().st_size < 384*1024*1024, 'Invalid archive path or size')
    return unpack(archive.read_bytes(), archive_pin, build, receipts)


class Once(argparse.Action):
    def __call__(self, parser, args, value, option_string=None):
        if getattr(args, self.dest) is not None:
            parser.error('Duplicate '+option_string)
        setattr(args, self.dest, value)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('mode', choices=('export', 'review'))
    parser.add_argument('--build-sha256', required=True, action=Once)
    parser.add_argument('--receipt', action='append', nargs=2, required=True, metavar=('NAME', 'SHA256'))
    parser.add_argument('--archive', type=Path, action=Once)
    parser.add_argument('--archive-sha256', action=Once)
    parser.add_argument('--output', required=True, action=Once)
    args = parser.parse_args()
    writing = args.mode == 'export'
    if (args.archive is None) != writing or (args.archive_sha256 is None) != writing:
        parser.error('Only review requires --archive PATH and --archive-sha256 SHA256')
    suffix = 'zip' if writing else 'json'
    require(re.fullmatch(r'[a-zA-Z0-9_-]+[.]'+suffix, args.output)
            and not re.fullmatch(r'(?i)(?:con|prn|aux|nul|com[1-9]|lpt[1-9])[.].+', args.output),
            'Expected fresh portable basename ending in .'+suffix)
    pins(args.build_sha256, args.receipt)
    require(not PORTABLE.is_symlink(), 'Indirect output directory')
    PORTABLE.mkdir(exist_ok=True, parents=True)
    out = PORTABLE/args.output
    if writing:
        result = export(out, args.build_sha256, args.receipt)
    else:
        result = review(args.archive, args.archive_sha256, args.build_sha256, args.receipt)
        result['archive_sha256'] = args.archive_sha256
        with out.open('xb') as stream:
            stream.write((json.dumps(result, indent=2, allow_nan=False)+'\n').encode())
    print(json.dumps(dict(name=out.name, sha256=audit.sha(out), bytes=out.stat().st_size,
                          bench_pass=result['bench_pass'], failures=result['failures'],
                          independent_properties_replayed=False, production_credit=False)))
    if not result['bench_pass']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
