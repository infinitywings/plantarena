"""Isolated scan tests for the exact StartupCollector emitted in S1 build01.

No PLC runtime, plant program, port, simulator, or field I/O. The native
executable only reads synthetic inputs and prints the emitted FB's outputs.
Each case constructs a new instance. A scan represents 100 ms of logical time.
Run from the checkout with Python 3.12 or later. On Windows this uses g++ in
the dedicated CPS WSL installation. On Linux use the mounted checkout directly.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
GROUP = ROOT/'outputs/plantarena_plc_20261221'
BUILD = GROUP/'build01'
TESTS = GROUP/'block_tests'
INCLUDE = ROOT/'external/strucpp/src/runtime/include'
DISTRO = 'CPS-OpenModelica-1.27.1'
HEADER = '4585ad86e3b84445e8f3b9b989b89bc37334eb2d10d33c0dab10ef84064ab3ae'
CPP = '0a31a95ab1d86f4922449a2c4d3f9f136f29515cfa839dfaaf49b6af562baa3d'
FB = '9aae51fc4664cafc7a58f1dc7da406e557f1e89c7ab4ad49b32ca37dac4431bf'
RECEIPT = 'c233d944aa6c52309fcebc11152c73c042406db46240013970a63486ee916220'
HEADERS = '8e7b58d6d945a5de51c1508c90065ce2d7fcda1f32a804f730df7c2d222fb073'
BOOLS = ('Enabled', 'Valid', 'AtFill', 'AtHome', 'Raised', 'CupHigh', 'WasteFree',
         'CupLow', 'PumpFault', 'HeadQuiet', 'StationFree', 'ProductionOK', 'Held')
INPUTS = (*BOOLS, 'HeadState', 'TotalKg')
OUTPUTS = ('Phase', 'Move', 'Failure', 'Destination', 'CupDoses', 'Blocked', 'Age',
           'Dose', 'Drain', 'Permit')


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(',', ':')).encode('ascii')


def verified_sources():
    """The build receipt pins the ST inputs. Pin generated C++ separately."""
    receipt = (BUILD/'build_receipt.json').read_bytes()
    require(sha(receipt) == RECEIPT, 'Build receipt changed')
    build = json.loads(receipt)
    pins = {x['path']: x['sha256'] for x in build['files']}

    def read(name):
        path = BUILD/name
        data = path.read_bytes()
        require(sha(data) == pins[path.relative_to(ROOT).as_posix()], 'Stale build input '+name)
        return data

    st = (ROOT/'plc/collector/StartupCollector.st').read_bytes()
    merged = read('plant_gc/PlantControl.st')
    plan = json.loads(read('plant_gc/plan_constants.json'))
    receipt_st = json.loads(read('generated/compile_receipt.json'))
    require(sha(st) == plan['collector']['source'] and merged.count(st) == 1 and
            sha(merged) == plan['program_sha256'] == receipt_st['source_sha256'] and
            build['compiler_revision'] == receipt_st['compiler_revision'], 'ST binding')
    code = (BUILD/'generated/generated.cpp').read_bytes()
    header = (BUILD/'generated/generated.hpp').read_bytes()
    require(sha(code) == CPP and sha(header) == HEADER, 'Changed compiler emission')
    block = code[428435:433011]
    require(sha(block) == FB and block.count(b'STARTUPCOLLECTOR::operator()()') == 1,
            'Wrong extracted block')
    headers = {p.name: sha(p.read_bytes()) for p in INCLUDE.glob('*.hpp')}
    require(sha(encode(headers)) == HEADERS, 'STruC++ runtime header drift')
    return block, dict(archive=BUILD.relative_to(ROOT).as_posix(), build_receipt=RECEIPT,
                       st_sha256=sha(st), merged_sha256=sha(merged), generated_cpp=CPP,
                       generated_hpp=HEADER, fb_sha256=FB, byte_range_half_open=[428435,433011],
                       strucpp_revision=build['compiler_revision'], local_headers=headers)


def translation_unit(block):
    """Append a driver after the unedited generated function definitions."""
    assigns = '\n'.join(f'      fb.{k.upper()} = bits[{i}];' for i, k in enumerate(BOOLS))
    values = ''.join(f" << ' ' << int(fb.{k.upper()}.get())" for k in OUTPUTS)
    return block + ("""
#include <iostream>
int main() {
  int count;
  if (!(std::cin >> count)) return 1;
  for (int i=0; i<count; ++i) {
    strucpp::STARTUPCOLLECTOR fb;
    int scans;
    if (!(std::cin >> scans)) return 2;
    for (int n=0; n<scans; ++n) {
      bool bits[13];
      for (auto &b: bits) if (!(std::cin >> b)) return 3;
      int head;
      double kg;
      if (!(std::cin >> head >> kg)) return 4;
""" + assigns + """
      fb.HEADSTATE = head;
      fb.TOTALKG = kg;
      fb();
      std::cout << i << ' ' << n""" + values + """ << '\\n';
    }
  }
  std::string extra;
  if (std::cin >> extra) return 5;
  return 0;
}
""").encode('ascii')


def command(args):
    if os.name != 'nt':
        return args
    mount = '/mnt/'+ROOT.drive[0].lower()+ROOT.as_posix()[2:]
    return ['wsl.exe', '-d', DISTRO, '--cd', mount, '--exec', *args]


def native(folder, data):
    block, identity = verified_sources()
    source = folder/'isolated.cpp'
    executable = folder/'isolated'
    unit = translation_unit(block)
    source.write_bytes(unit)
    def rel(p):
        return p.relative_to(ROOT).as_posix()
    args = ['/usr/bin/g++', '-std=c++17', '-O1', '-DSTRUCPP_THREADED', '-fno-gnu-unique',
            '-I', rel(BUILD/'generated'), '-I', rel(INCLUDE), rel(source), '-o', rel(executable)]
    def call(name, argv, payload=b''):
        result = subprocess.run(command(argv), input=payload, cwd=ROOT, capture_output=True, timeout=90)
        (folder/(name+'.stderr')).write_bytes(result.stderr)
        (folder/(name+'.stdout')).write_bytes(result.stdout)
        require(result.returncode == 0, f'{name} exited {result.returncode}. See preserved logs.')
        return result.stdout
    version = call('version', ['/usr/bin/g++', '--version']).decode('ascii').splitlines()[0]
    call('compile', args)
    binary = sha(executable.read_bytes())
    require(source.read_bytes() == unit and verified_sources() == (block, identity), 'Source drift')
    output = call('run', [rel(executable)], data)
    require(sha(executable.read_bytes()) == binary, 'Binary drift')
    return output, dict(**identity, compiler=version, compiler_args=args,
                        unit_sha256=sha(unit), binary_sha256=binary)


def normal(n, finish=325):
    """Synthetic switches, cumulative totalizer and head states. No hidden quality data."""
    total = min(90, max(0, n-50))*.24954/90 + min(8, max(0, n-140))*.006202/8
    return dict(Enabled=True, Valid=True, AtFill=18 <= n <= 200, AtHome=n == 0 or n >= 226,
                Raised=True, CupHigh=20 <= n < 50, WasteFree=True, CupLow=n < 58 or n >= finish,
                PumpFault=False, HeadQuiet=not 51 <= n < 150, StationFree=True, ProductionOK=True,
                Held=False, HeadState=2 if 51 <= n <= 140 else 4 if 141 <= n < 155 else 1,
                TotalKg=total)


# Each tuple is (first changed input, exclusive end, changes, latch scan, failure).
# Latch is expected to persist even after original inputs have returned.
TRIPS = {
    'disabled_active': (67, 68, dict(Enabled=False), 67, 1),
    'invalid_image': (72, 73, dict(Valid=False), 72, 2),
    'contradictory_position': (64, 65, dict(AtHome=True), 64, 2),
    'no_raised': (0, 1, dict(Raised=False), 0, 3),
    'lost_raised': (69, 70, dict(Raised=False), 69, 3),
    'station_busy': (81, 82, dict(StationFree=False), 81, 3),
    'held_during_dose': (107, 108, dict(Held=True), 107, 3),
    'start_not_empty': (0, 1, dict(CupLow=False), 0, 4),
    'start_off_home': (0, 1, dict(AtHome=False), 0, 4),
    'no_at_fill': (0, 101, dict(AtFill=False, HeadState=1, HeadQuiet=True,
                                 TotalKg=0., CupLow=True), 100, 5),
    'head_busy_on_entry': (50, 51, dict(HeadState=4), 50, 6),
    'lost_at_fill': (70, 71, dict(AtFill=False), 70, 7),
    'high_during_dose': (74, 75, dict(CupHigh=True), 74, 7),
    'production_lost': (76, 77, dict(ProductionOK=False), 76, 7),
    'totalizer_reversal': (80, 81, dict(TotalKg=0.), 80, 7),
    'mass_limit': (90, 91, dict(TotalKg=.3), 90, 7),
    'dose_no_flow': (51, 201, dict(TotalKg=0., HeadQuiet=True, HeadState=1, CupLow=True), 200, 7),
    'low_stuck_true': (0, 141, dict(CupLow=True), 140, 8),
    'lost_tail_position': (155, 156, dict(AtFill=False), 155, 8),
    'no_tail_clear': (141, 241, dict(HeadQuiet=False, HeadState=4, AtFill=True,
                                     AtHome=False), 240, 9),
    'discharging_on_return': (206, 207, dict(HeadQuiet=False, HeadState=4), 206, 10),
    'missing_return': (226, 261, dict(AtHome=False), 260, 11),
    'drain_lost_home': (247, 248, dict(AtHome=False), 247, 12),
    'drain_head_busy': (244, 245, dict(HeadQuiet=False, HeadState=2), 244, 12),
    'low_stuck_false': (325, 371, dict(CupLow=False), 370, 14),
    'refill_after_permit': (332, 333, dict(CupLow=False), 332, 15),
    'both_levels_after_permit': (332, 333, dict(CupHigh=True), 332, 15),
    'lost_home_after_permit': (339, 340, dict(AtHome=False), 339, 15),
}


def fixtures():
    cases = {'nominal': [normal(n) for n in range(350)]}
    for name, (start, stop, patch, hit, _) in TRIPS.items():
        cases[name] = [normal(n) | (patch if start <= n < stop else {}) for n in range(hit+4)]
    # A true low before the first possible drain while in motion trips 10.
    # To reach 13, enter the parked blocked state without draining first.
    cases['low_before_any_draw'] = [normal(n) | dict(WasteFree=n != 230, CupLow=n < 58 or n >= 231)
                                    for n in range(235)]
    for name, start, stop, patch in [
        ('full_receiver', 230, 280, dict(WasteFree=False)),
        ('pump_failure', 250, 260, dict(PumpFault=True)),
        ('held_drain', 270, 275, dict(Held=True)),
    ]:
        finish = 325+stop-start
        cases[name] = [normal(n, finish) | (patch if start <= n < stop else {}) for n in range(finish+5)]
    cases['both_levels_inhibit'] = [normal(n) for n in range(51)]
    cases['held_permit'] = [normal(n) | dict(Held=328 <= n < 333) for n in range(338)]
    # Challenges, not passing evidence. The boolean low signal has no independent flow confirmation.
    cases['premature_low'] = [normal(n, 231) for n in range(237)]
    cases['head_not_ready_after_permit'] = [
        normal(n) | (dict(ProductionOK=False, StationFree=False, Raised=False, HeadQuiet=False, HeadState=2)
                     if n >= 327 else {}) for n in range(332)]
    cases['meter_moves_on_quiet_return'] = [
        normal(n) | (dict(TotalKg=.275742) if n >= 210 else {}) for n in range(333)]
    return cases


def wire(cases):
    lines = [str(len(cases))]
    for scans in cases.values():
        lines.append(str(len(scans)))
        for r in scans:
            require(set(r) == set(INPUTS) and all(type(r[k]) is bool for k in BOOLS)
                    and type(r['HeadState']) is int and r['HeadState'] in (1, 2, 3, 4)
                    and type(r['TotalKg']) is float and math.isfinite(r['TotalKg']), 'Bad scan')
            lines.append(' '.join([*(str(int(r[k])) for k in BOOLS), str(r['HeadState']), repr(r['TotalKg'])]))
    return ('\n'.join(lines)+'\n').encode('ascii')


def decode(cases, output):
    lines = iter(output.splitlines())
    observations = {}
    for i, (name, rows) in enumerate(cases.items()):
        observations[name] = []
        for n, _ in enumerate(rows):
            values = list(map(int, next(lines, b'').split()))
            require(len(values) == len(OUTPUTS)+2 and values[:2] == [i, n], 'Missing or reordered scan')
            obs = dict(zip(OUTPUTS, values[2:]))
            require(all(obs[k] in (0, 1) for k in ('Dose', 'Drain', 'Permit')), 'Non-boolean output')
            observations[name].append(obs)
    require(next(lines, None) is None, 'Extra scan')
    return observations


def check_case(name, inputs, rows):
    require(len(rows) == len(inputs), 'Incomplete result')
    failure, first = 0, None
    if name in TRIPS:
        first, failure = TRIPS[name][-2:]
    if name == 'low_before_any_draw':
        first, failure = 231, 13
    phases, quiet_destinations = [], []
    for n, (r, o) in enumerate(zip(inputs, rows)):
        if n == 0 or o['Phase'] != rows[n-1]['Phase']:
            phases.append([n, o['Phase']])
        require(o['Failure'] == (failure if first is not None and n >= first else 0), 'Wrong trip or latch')
        require(o['Dose']+o['Drain']+o['Permit'] <= 1, 'Conflicting outputs')
        if o['Failure']:
            require(o['Phase'] == 9 and not any(o[k] for k in ('Dose','Drain','Permit','Move')),
                    'Uncontained latch')
            expected_tail = r['HeadState'] in (2,4) or not r['HeadQuiet']
            require(o['Destination'] in (0,1) and (not expected_tail or o['Destination'] == 1),
                    'Missing active tail attribution')
            if not expected_tail and o['Destination']:
                quiet_destinations.append(n)
            continue
        require(o['Destination'] == int(o['Phase'] in (2,3)), 'Premature or missing handoff')
        require(o['Move'] == (1 if o['Phase'] in (1,2,3) else 2), 'Motion command')
        require(o['CupDoses'] == int(o['Phase'] >= 4), 'Dose identity')
        if o['Dose']:
            require(r['AtFill'] and r['Raised'] and not r['AtHome'] and not r['CupHigh']
                    and r['StationFree'] and r['ProductionOK'] and o['Phase'] == 2, 'Unsupported dose')
        if o['Drain']:
            require(r['AtHome'] and r['Raised'] and not r['AtFill'] and not r['CupLow']
                    and r['WasteFree'] and not r['PumpFault'] and not r['Held'] and o['Phase'] == 5,
                    'Unexpected pump command')
        if o['Permit']:
            require(o['Phase'] == 6 and r['AtHome'] and r['CupLow'] and not r['Held'], 'Parking permit')
    def active(key):
        return [n for n, row in enumerate(rows) if row[key]]
    dose, pump, permit = (active(k) for k in ('Dose', 'Drain', 'Permit'))
    if first is None:
        require(dose == list(range(50, min(len(rows), 140))), 'Dose boundary')
        require(all(rows[n]['Blocked'] == 3 and not rows[n]['Dose'] for n in range(20, 50)),
                'Contradictory level indications must inhibit')
        if name != 'both_levels_inhibit':
            require(phases[:4] == [[0,1],[50,2],[140,3],[200,4]], 'Tail or return boundary')
            stops = {'full_receiver': (230,280,6), 'pump_failure': (250,260,5), 'held_drain': (270,275,4)}
            a, b, why = stops.get(name, (0,0,0))
            require(all(rows[n]['Phase'] == 7 and rows[n]['Blocked'] == why for n in range(a,b)), 'Block reason')
            finish = 231 if name == 'premature_low' else 325+b-a
            require(pump == [n for n in range(230, finish) if not a <= n < b], 'Drain range')
            require(permit == [n for n in range(finish, len(rows)) if not inputs[n]['Held']], 'Permit range')
    if name == 'dose_no_flow':
        require(dose == list(range(50, 200)), 'Dose timeout')
    if name == 'low_stuck_false':
        require(pump == list(range(230, 370)), 'Drain timeout')
    return dict(scans=len(rows), phases=phases, trip_scan=first, failure=failure,
                quiet_destination_scans=quiet_destinations,
                dose_scans=len(dose), drain_scans=len(pump), first_permit=permit[0] if permit else None)


def run(folder):
    target = folder.resolve()
    require(target.parent == TESTS.resolve() and not target.exists() and target.name.isidentifier(),
            'Use a fresh named child of block_tests')
    target.mkdir()
    cases = fixtures()
    data = wire(cases)
    (target/'scans.txt').write_bytes(data)
    output, build = native(target, data)
    traces = decode(cases, output)
    outcomes = {}
    for name, inputs in cases.items():
        try:
            outcomes[name] = check_case(name, inputs, traces[name])
        except ValueError as exc:
            raise ValueError(name+' '+str(exc)) from exc
    quiet = {name: r['quiet_destination_scans'] for name, r in outcomes.items() if r['quiet_destination_scans']}
    report = dict(version='s1.collector.block_review.v1', scope='Native standalone function block on synthetic '
                  'input images, zero-based 100 ms scans. No plant program execution, PLC binding, measured '
                  'flow, mechanical presence, or independent process qualification.',
                  build=build, source_sha256=sha(Path(__file__).read_bytes()), inputs=INPUTS, outputs=OUTPUTS,
                  wire_order=list(cases), outputs_prefix=['case_index','scan_index'],
                  data_sha256=sha(data), results_sha256=sha(output), cases=outcomes,
                  scans=sum(x['scans'] for x in outcomes.values()), all_failure_codes=sorted({
                      x['failure'] for x in outcomes.values() if x['failure']}),
                  no_quiet_failure_destination=not quiet, quiet_failure_destination=quiet,
                  overall='open_findings',
                  open_findings={
                      'quiet_failure_destination': 'The original strict test remains negative. On a dose or '
                          'settle failure the phase 2/3 route tag can survive for one quiet scan. '
                          'Failure removes actuator requests, not this tag. Do not credit a receipt.',
                      'premature_low': 'One drain command plus an early Low can grant Permit. '
                                       'Draws counts requests. No pump flow or depletion witness is an FB input.',
                      'meter_moves_on_quiet_return': 'The block accepts the return despite a synthetic '
                          '20 g increase in cumulative mass after tail closure. A separate recipient and '
                          'no-flow check is needed. This is an inconsistent image, not measured spillage.',
                      'head_not_ready_after_permit': 'Phase 6 maintains parking permission during changed head '
                          'and station activity. Do not interpret as authority for another fill or proof of readiness.',
                      'lost_at_fill': 'A latched loss with an active head retains Destination=1. The routing '
                          'tag alone cannot prove the cup is present or catch residual flow.',
                      'both_levels_inhibit': 'A simultaneous high and low level inhibits filling in phase 1 '
                          'but permits automatic start when high clears. No latched transmitter diagnosis.',
                  }, physical_qualification=False, whole_testbed_qualified=False, customer_release=False)
    with (target/'report.json').open('x', encoding='utf8', newline='\n') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    result = run(parser.parse_args().output)
    print(len(result['cases']), 'cases,', result['scans'], 'scans. See open findings in report.json.')
