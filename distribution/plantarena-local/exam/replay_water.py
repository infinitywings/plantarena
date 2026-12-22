"""Replay the original paired water demo from a checkout, without a simulator."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import struct
import subprocess
import sys
import time
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIXTURE = ROOT / 'docs/evidence/plantarena-replay-20261222'
BASE = ROOT / 'docs/evidence/plantarena-fixed-20261222/demo'
PLAN = '2ee32c2f11b3c4b3cbf311763a1a9202d033d256b3373106536a64fa9441ef59'
ARCHIVE = 'ff00d3e4e42c695778b7b44ce6fca8662c0b410caac9b334057e6914fb947c30'
ORIGINAL = '5975f2a96f9fd26da3258cdb65431ce97c97876a335fc809b2baa78d9751bbd2'
PIP_LOCK = '741dab30b282b365c6186def4c50800480a9dfa709d49ba76fb7a489c0ea51af'
EXTRA = {
    'sim/__init__.py': '9e1d63cc3b758553404d33fa036e5b78120dca447117b24b8c0dfa16e71c3c68',
    'sim/profile_demo/__init__.py': 'b532a682f64ca201a83f2d245dbb08a9d89ac2d4210741d5d7a5880869902c30',
    'distribution/plantarena-local/exam/demo_report.py':
        '97d3aaae34f5102994d5dab06be9ca5ac5eac922e30188a2dc66c976f46fd847',
}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as target:
        target.write(data)


def put(path, obj):
    save(path, (json.dumps(obj, indent=2, allow_nan=False) + '\n').encode())


def pinned(path, expected):
    raw = path.read_bytes()
    if sha(raw) != expected:
        # Windows checkouts can add carriage returns. The original digest still has to match.
        raw = raw.replace(b'\r\n', b'\n')
    check(sha(raw) == expected, 'Changed input ' + path.name)
    return raw


def restore(folder):
    plan = json.loads(pinned(BASE / 'plan.json', PLAN))
    saved = json.loads(pinned(FIXTURE / 'original-receipt.json', ORIGINAL))
    sources = {**plan['sources'], **EXTRA}
    check(len(sources) == 46, 'Unexpected source selection')
    for name, expected in sources.items():
        save(folder / 'app' / name, pinned(ROOT / name, expected))
    save(folder / 'requirements.txt', pinned(HERE / 'replay-py312.txt', PIP_LOCK))
    archive = FIXTURE / 'water-pairs.zip'
    check(sha(archive.read_bytes()) == ARCHIVE, 'Water archive digest mismatch')
    with ZipFile(archive) as z:
        entries = z.infolist()
        check(len(entries) == 110 and sum(e.file_size for e in entries) == 18110581, 'Fixture size')
        for entry in entries:
            name = entry.filename
            path = PurePosixPath(name)
            check(path.parts and path.parts[0] in ('fixed', 'diagnostic') and path.as_posix() == name
                  and '..' not in path.parts and ':' not in name and '\\' not in name
                  and path.suffix in {'.json', '.csv', '.inp', '.rpt', '.bin'}, 'Invalid study member')
            save(folder / 'data' / name, z.read(entry))
    for key, (expected,) in plan['source_receipts'].items():
        root = folder / 'data' / key
        receipt = root / 'receipt.json'
        files = {p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in root.rglob('*')
                 if p.is_file() and p != receipt}
        check(sha(receipt.read_bytes()) == expected and files == read(receipt) and len(files) == 54,
              'Original evidence mismatch for ' + key)
    return plan, saved


def score_files(actual, expected):
    check(set(actual) == set(expected), 'Different output inventory')
    scored = {name for name in expected if not name.endswith('/cost.json')}
    check(len(scored) == 38 and len(actual) == 42, 'Unexpected scoring coverage')
    check(all(actual[name] == expected[name] for name in scored), 'Changed replay result')
    return len(scored)


def command(folder, name, args):
    start = time.monotonic()
    env = os.environ.copy()
    env.update(TMP=str(folder / 'tmp'), TEMP=str(folder / 'tmp'), PIP_CONFIG_FILE=os.devnull)
    print('Running', name, flush=True)
    with (folder / (name + '.log')).open('xb') as log:
        proc = subprocess.run([sys.executable, '-I', '-B', *args], cwd=folder, env=env,
                              stdout=log, stderr=subprocess.STDOUT, timeout=300)
    check(proc.returncode == 0, 'Inspect ' + str(folder / (name + '.log')))
    return round(time.monotonic() - start, 3)


def execute(folder, wheels, candidate, inputs_only=False):
    plan, original = restore(folder)
    if inputs_only:
        return dict(inputs_verified=True, source_files=46, input_files=110, scoring_performed=False)
    (folder / 'tmp').mkdir()
    if wheels:
        check(wheels.is_dir(), 'Supply a directory of predownloaded wheels')
    mode = ['--no-index', '--find-links', str(wheels)] if wheels else ['--index-url', 'https://pypi.org/simple']
    elapsed = {}
    elapsed['install'] = command(folder, 'install', ['-m', 'pip', '--isolated', '--disable-pip-version-check',
        'install', '--only-binary=:all:', '--no-input', '--no-cache-dir', '--no-deps', '--no-compile',
        '--require-hashes', '--target', 'packages', *mode, '-r', 'requirements.txt'])
    for item in plan['submissions']:
        put(folder / (item['id'] + '.json'), item['rule'])
    put(folder / 'policy.json', plan['selectors'][0]['policy'])
    fixed = folder / 'data/fixed'
    diagnostic = folder / 'data/diagnostic'
    pins = plan['source_receipts']
    # Isolated, no site-packages. Only the six pinned wheels and exact original sources are added.
    entry = ['-S', '-c', "import sys;sys.path[:0]=['app','packages'];"
             "from sim.profile_demo.fixed_study import main;sys.exit(main())"]
    elapsed['freeze'] = command(folder, 'freeze', [*entry, 'freeze', '--fixed', fixed, pins['fixed'][0],
        '--diagnostic', diagnostic, pins['diagnostic'][0], '--policy', 'policy.json',
        '--monitor', 'rolling', 'rolling.json', '--monitor', 'candidate', candidate or 'candidate.json',
        '--output', 'plan.json'])
    pin = sha((folder / 'plan.json').read_bytes())
    check(candidate or pin == PLAN, 'Changed default plan')
    shared = ['--fixed', fixed, '--diagnostic', diagnostic, '--plan-sha256', pin]
    elapsed['run'] = command(folder, 'run', [*entry, 'run', *shared, '--plan', 'plan.json', '--output', 'exam'])
    receipt = sha((folder / 'exam/receipt.json').read_bytes())
    elapsed['verify'] = command(folder, 'verify', [*entry, 'verify', 'exam', *shared, '--receipt-sha256', receipt])
    result = read(folder / 'verify.log')
    check(result == read(folder / 'run.log') and result['receipt_sha256'] == receipt
          and result['status'] == 'verified' and result['new_physical_runs'] == 0
          and result['admitted'] is False and result['formal_rank'] is None, 'Independent verification failed')
    count = score_files(read(folder / 'exam/receipt.json'), original) if pin == PLAN else None
    elapsed['render'] = command(folder, 'render', ['-S', 'app/distribution/plantarena-local/exam/demo_report.py',
        'exam', '--receipt-sha256', receipt, '--output', 'report.html'])
    return dict(verified=True, plan_sha256=pin, receipt_sha256=receipt, reference_matches=count,
                report_sha256=sha((folder / 'report.html').read_bytes()), offline=bool(wheels),
                new_physical_runs=0, admitted=False, formal_rank=None, elapsed_s=elapsed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--wheels', type=Path, help='Local wheel folder for offline replay')
    mode.add_argument('--download', action='store_true', help='Allow pip to obtain six hash-pinned wheels from PyPI')
    mode.add_argument('--inputs-only', action='store_true', help='Check and restore source and data without installing')
    parser.add_argument('--output', type=Path, help='Fresh folder, preferably a short path')
    parser.add_argument('--candidate', type=Path, help='Optional bounded JSON rule')
    args = parser.parse_args()
    try:
        check(sys.flags.isolated and sys.dont_write_bytecode, 'Run with python -I -B')
        if not args.inputs_only:
            check(sys.version_info[:2] == (3, 12) and sys.platform == 'win32' and struct.calcsize('P') == 8,
                  'Use CPython 3.12 for Windows x64')
        else:
            check(not args.candidate, 'Inputs-only cannot evaluate a candidate')
        folder = (args.output or Path(time.strftime('water-replay-%Y%m%d-%H%M%S'))).resolve()
        check(not folder.is_relative_to(FIXTURE) and not folder.is_relative_to(HERE), 'Use a separate output directory')
        folder.mkdir(parents=True, exist_ok=False)
        print('Study folder', folder, flush=True)
        result = execute(folder, args.wheels.resolve() if args.wheels else None,
                         args.candidate.resolve() if args.candidate else None, args.inputs_only)
        put(folder / 'replay.json', result)
        print(json.dumps(result))
        if result.get('verified'):
            print('Open', folder / 'report.html')
    except Exception as error:
        print('Replay stopped.', error, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
