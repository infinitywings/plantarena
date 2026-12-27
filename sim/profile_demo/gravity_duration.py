"""Duration-only extension of an immutable EPANET study, with passive scoring kept separate."""
import csv
import ctypes as ct
import hashlib
import json
import math
from pathlib import Path
import sys
from time import perf_counter_ns
from zipfile import ZipFile

from . import gravity_review as original
from .study_fairness import check, decode, digest, read

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'docs/evidence/plantarena-gravity-20261222'
DESIGN = ROOT / 'configs/design/elevated_native_duration_v1.json'
POLICY = '2e22bd0dacef6e11905eec7b1acec23e775aa628a4fd76f817166d5d17f7b8f2'
END = 14400
ROLES = ('reference', 'case')
MARK = b'DURATION             01:00:00'
NEW = b'DURATION             04:00:00'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def source(path):
    return sha(path.read_bytes().replace(b'\r\n', b'\n'))


def write(path, obj):
    with path.open('x', encoding='utf8', newline='\n') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write('\n')


def inventory(folder):
    check(not folder.is_symlink() and not folder.is_junction(), 'Indirect study')
    files = {}
    for p in folder.rglob('*'):
        check(not p.is_symlink() and not p.is_junction(), 'Indirect artifact')
        if p.is_file() and p != folder / 'receipt.json':
            files[p.relative_to(folder).as_posix()] = digest(p)
    return files


def design():
    check(source(DESIGN) == POLICY, 'Changed study design')
    policy = read(DESIGN)
    for name, key in [('elevated01.zip', 'primary_zip'), ('tail02.json', 'extended_model'),
                      ('guest-rule.json', 'guest_rule'), ('guest-summary.json', 'guest_summary')]:
        check(digest(DATA / name) == policy[key], 'Changed input '+name)
    with ZipFile(DATA / 'elevated01.zip') as archive:
        check(sha(archive.read('plan.json')) == policy['plan'] and
              sha(archive.read('receipt.json')) == policy['receipt'], 'Changed primary assignment')
        plan = decode(archive.read('plan.json'))
        summary = decode(archive.read('summary.json'))
    rules = dict(plan['rules'], guest=read(DATA/'guest-rule.json'))
    rows = summary['rows'][:plan['primary']]
    check(list(rules) == policy['roster'] and len(rows) == policy['cases'] == 24 and
          policy['roles'] == list(ROLES) and policy['seconds'] == END, 'Changed duration protocol')
    cases = {}
    for i, row in enumerate(rows):
        ix, j = plan['order'][i]
        accepted = plan['panels'][ix]['cells'][j]['spec']
        check(row['id'] == f'case_{i+1:03}' and row['spec'] == accepted and row['status'] == 'verified',
              'Changed primary model')
        cases[row['id']] = accepted
    return dict(policy=POLICY, cases=cases, engine=policy['engine'], rules=rules,
                seconds=END, implementation=source(Path(__file__)), admitted=False, formal_rank=None)


def original_bytes(archive, key, role, spec):
    data = {name: archive.read(f'{key}/{role}/{name}') for name in original.FILES}
    original.network(data['hydraulic.inp'], original.Layout(spec), role == 'case')
    check(data['hydraulic.inp'].count(MARK) == 1, 'Unexpected primary clock')
    return data


def toolkit(path):
    # This import is isolated from offline verification.
    from .checked_hydraulics import _Diagnostic

    class LongRun(_Diagnostic):
        def hydraulic(self, project, spec):
            g = original.Layout(spec)
            request = float(g.request)
            mode, low, high, expo = ct.c_int(), ct.c_double(), ct.c_double(), ct.c_double()
            self.call('getdemandmodel', project, *map(ct.byref, (mode, low, high, expo)))
            check(mode.value == 1 and low.value == 0 and math.isclose(high.value, 8.) and
                  expo.value == .5 and self.scalar('getoption', project, 1) == .0001,
                  'Changed pressure law')
            taps = {}
            for k in g.customers:
                ix = ct.c_int()
                self.call('getnodeindex', project, k.encode('ascii'), ct.byref(ix))
                check(ix.value > 0 and ix.value not in taps.values() and
                      abs(self.scalar('getnodevalue', project, ix, 1)-request) < 1e-11, 'Wrong demand')
                taps[k] = ix.value
            peak = 0.
            self.call('openH', project)
            try:
                self.call('initH', project, 1)
                with Path('observed.csv').open('x', encoding='ascii', newline='') as f:
                    out = csv.writer(f)
                    out.writerow(original.DIRECT.split(','))
                    for t in range(END+1):
                        clock, step = ct.c_long(), ct.c_long()
                        self.call('runH', project, ct.byref(clock))
                        check(clock.value == t, 'Wrong hydraulic clock')
                        count = self.scalar('getstatistic', project, 0)
                        check(count.is_integer() and count >= 1, 'Invalid iterations')
                        for k, i in taps.items():
                            p = self.scalar('getnodevalue', project, i, 11)
                            q = self.scalar('getnodevalue', project, i, 9)
                            expected = request * math.sqrt(min(1., max(0., p/8.)))
                            peak = max(peak, abs(expected-q))
                            out.writerow([t, k, p, q, expected, int(count)])
                        self.call('nextH', project, ct.byref(step))
                        check(step.value == int(t < END), 'Wrong hydraulic interval')
            finally:
                self.call('closeH', project)
            return peak
    return LongRun(path)


def acquire(folder):
    from . import checked_hydraulics as engine
    check(sys.version_info[:2] == (3, 12), 'Requires 3.12')
    plan = design()
    path = engine.engine_path()
    check(digest(path) == plan['engine'], 'Use the original reviewed diagnostic engine')
    folder = folder.resolve()
    folder.mkdir(exist_ok=False, parents=True)
    write(folder/'plan.json', plan)
    records = {}
    with ZipFile(DATA/'elevated01.zip') as archive, engine._LOCK:
        simulator = toolkit(path)
        for key, spec in plan['cases'].items():
            records[key] = pair = {}
            for role in ROLES:
                old = original_bytes(archive, key, role, spec)
                arm = folder/key/role
                arm.mkdir(parents=True)
                model = old['hydraulic.inp'].replace(MARK, NEW)
                (arm/'hydraulic.inp').write_bytes(model)
                start = perf_counter_ns()
                try:
                    peak = simulator.solve(arm, spec)
                    check(digest(arm/'hydraulic.inp') == sha(model), 'Changed input during execution')
                    record = dict(complete=True, direct_peak_lps=peak, engine=plan['engine'], api=20300)
                except (ValueError, ArithmeticError, OSError) as err:
                    record = dict(complete=False, error=type(err).__name__, reason=str(err)[:200])
                pair[role] = dict(record, elapsed_ns=perf_counter_ns()-start)
            write(folder/key/'acquisition.json', pair)
            print(key, [r.get('reason', 'recorded') for r in pair.values()], flush=True)
    check(design() == plan and engine.engine_path() == path, 'Inputs changed during acquisition')
    receipt = dict(policy=POLICY, plan=digest(folder/'plan.json'), files=inventory(folder),
                   complete=sum(all(r['complete'] for r in pair.values()) for pair in records.values()),
                   admitted=False, formal_rank=None)
    write(folder/'receipt.json', receipt)
    print(json.dumps(dict(receipt=digest(folder/'receipt.json'), complete=receipt['complete'])))
    return receipt['complete'] == len(records)
