"""Native offline comparison of the isolated StartupCollector V2 compiled block.

Only the generated collector methods and a stdin/stdout harness are compiled.
The inputs are synthetic process images at 100 ms, not a wet process simulator.
Use a new named child of outputs/plantarena_plc_20261221/block_v2.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from setup import check_collector_block as prior

ROOT = prior.ROOT
BUILD = prior.GROUP/'build02'
TESTS = prior.GROUP/'block_v2'
LEGACY = prior.TESTS/'trial02'
V1_INPUTS = '5047ee5fcbe7364f040b51c0efc0ed49cad735ff4c65a3e9f8d82c8f0c04e0e6'
V1_OUTPUTS = '3cab2bf9d27ffd16973e7c0eda49c86494c773beb2d5d8f3c12522515e89775d'
V1_REPORT = '9768e41b570ac15a1391d2c853aa8f5d035d2b0b8ad5d181853ac77ffcbf7260'
RECEIPT = 'd6bbb9d63158fa3e33dff32f25e72cbb53f4249722d5143ef696fc3166fe7895'
CPP = 'dcff1e6ac52a4d9e7d2e796ef13e1d834be17d996652a883557cff7f8325c9eb'
HEADER = '6ae1e68c6b28c850f09bd5cce820e68de62154acd0e8662b777d2f74b8b9cc92'
BLOCK = 'e46372c41b65a1eb5d85ff1f3effecc0395a0f2bbd2301728b90c453f267fdc9'
MEASUREMENTS = ('CupG', 'DrawG')
sha, require = prior.sha, prior.require


def verified_sources():
    receipt = (BUILD/'build_receipt.json').read_bytes()
    require(sha(receipt) == RECEIPT, 'Build02 receipt')
    build = json.loads(receipt)
    inventory = {x['path']:x['sha256'] for x in build['files']}
    def pinned(name):
        p = BUILD/name
        data = p.read_bytes()
        require(sha(data) == inventory[p.relative_to(ROOT).as_posix()], 'Changed '+name)
        return data
    st = (ROOT/'plc/collector/StartupCollectorV2.st').read_bytes()
    merged = pinned('plant_gc/PlantControl.st')
    plan = json.loads(pinned('plant_gc/plan_constants.json'))
    compiler = json.loads(pinned('generated/compile_receipt.json'))
    require(merged.count(st) == 1 and plan['collector']['version'] == 2 and
            sha(st) == plan['collector']['source'] and
            sha(merged) == plan['program_sha256'] == compiler['source_sha256'] and
            compiler['compiler_revision'] == build['compiler_revision'], 'Collector V2 source binding')
    code = (BUILD/'generated/generated.cpp').read_bytes()
    header = (BUILD/'generated/generated.hpp').read_bytes()
    block = code[428801:435221]
    headers = {p.name:sha(p.read_bytes()) for p in prior.INCLUDE.glob('*.hpp')}
    require(sha(code) == CPP and sha(header) == HEADER and sha(block) == BLOCK and
            sha(prior.encode(headers)) == prior.HEADERS, 'Isolated translation drift')
    return block, dict(archive=BUILD.relative_to(ROOT).as_posix(), receipt=RECEIPT,
                       st_sha256=sha(st), merged_sha256=sha(merged), generated_cpp=CPP,
                       generated_hpp=HEADER, byte_range_half_open=[428801,435221], fb_sha256=BLOCK,
                       strucpp_revision=compiler['compiler_revision'], header_set_sha256=prior.HEADERS)


def observed(name, original):
    """Add two separate readings without changing any prior switch or totalizer.

    Use previous completed strokes at the left edge. Baseline synthetic cup
    reaches 255.742 g. Integer mg avoid cumulative drift at half-gram ties.
    All cases are independent open-loop fixtures. After a latch only output
    inhibition is meaningful, since the remaining stimulus is not feedback.
    """
    rows = []
    extracted = 0
    for n, row in enumerate(original):
        intake = round(prior.normal(n)['TotalKg']*1_000_000)
        if name in ('no_at_fill', 'dose_no_flow'):
            intake = 0
        if name == 'start_not_empty':
            intake = 50000
        if name == 'mass_limit' and n >= 90:
            intake = 300000
        # The injected changes of TotalKg alone are meter tests. A false
        # early Low with a non-delivering pump leaves the full cup in place.
        if name == 'refill_after_permit' and n >= 332:
            intake += 5000
        image = dict(row, CupG=round((intake-extracted)/1000), DrawG=round(extracted/1000))
        rows.append(image)
        if (n >= 230 and name not in ('premature_low','low_before_any_draw','no_tail_clear')
                and row['AtHome'] and row['WasteFree'] and not row['PumpFault']
                and not row['Held'] and row['HeadQuiet'] and not row['CupLow']):
            extracted += min(2500, max(0, intake-extracted-20000))
    return rows


def legacy_inputs():
    cases = prior.fixtures()
    require(sha(prior.wire(cases)) == V1_INPUTS, 'Earlier case inventory changed')
    return {name: observed(name, rows) for name, rows in cases.items()}


# Each challenge alters a single reading on its specified otherwise nominal scan,
# except for the explicit pump hold, the subsequent package and the paired drop.
CHALLENGES = {
    'cup_out_of_range': (60, 17, dict(CupG=351)),
    'draw_out_of_range': (258, 17, dict(DrawG=65535)),
    'gram_residual_at_entry': (0, 18, dict(CupG=1)),
    'draw_before_filling': (10, 18, dict(DrawG=1)),
    'head_before_filling': (19, 18, dict(TotalKg=.001)),
    'fill_mass_disagreement': (100, 19, dict(CupG=140)),
    'draw_during_tail': (180, 19, dict(DrawG=1)),
    'quiet_meter_during_drain': (255, 20, dict(TotalKg=.256742)),
    'no_measured_extraction': (231, 21, dict(CupG=256, DrawG=0)),
    'low_after_one_stroke': (231, 23, dict(CupLow=True)),
    'cup_stagnant': (232, 21, dict(CupG=256)),
    'pump_meter_stagnant': (232, 21, dict(DrawG=0)),
    'offsetting_meter_errors': (232, 21, dict(CupG=249, DrawG=7)),
    'meter_moves_while_off': (232, 22, dict(DrawG=3, PumpFault=True)),
    'low_one_scan_early': (324, 23, dict(CupLow=True)),
    'low_lost_on_permit': (329, 24, dict(CupLow=False)),
    'cup_refills_switch_still_low': (337, 21, dict(CupG=25)),
    'meter_increases_after_drain': (337, 21, dict(DrawG=237)),
    'meter_resets_after_drain': (337, 21, dict(DrawG=0)),
    'head_below_initial_total': (338, 17, dict(TotalKg=-.002)),
}


def fixtures():
    cases = legacy_inputs()
    for name, (scan, _, patch) in CHALLENGES.items():
        rows = [dict(r) for r in cases['nominal'][:scan+4]]
        rows[scan].update(patch)
        if name == 'meter_moves_while_off':
            # At 231 the measured 2.5 g rounds to 2 g and the pump goes off.
            # At 232 a change to 3 g is still in tolerance but violates zero flow.
            rows[231]['PumpFault'] = True
            for r in rows[232:]:
                r.update(CupG=253, DrawG=3, PumpFault=True)
        cases[name] = rows
    for name, patch in {
        'next_package': dict(AtHome=True, Raised=False, StationFree=False, HeadState=2, HeadQuiet=False),
        'pump_fault_after_drain': dict(PumpFault=True),
        'waste_full_after_drain': dict(WasteFree=False),
        'head_active_after_drain': dict(HeadState=4, HeadQuiet=False),
    }.items():
        rows = [dict(r) for r in cases['nominal']]
        for n in range(330, len(rows)):
            rows[n].update(patch)
            if name == 'next_package':
                rows[n]['TotalKg'] += (n-329)*.0025
        cases[name] = rows
    return cases


def wire(cases):
    old = {name: [{k: row[k] for k in prior.INPUTS} for row in rows] for name, rows in cases.items()}
    lines = iter(prior.wire(old).splitlines())
    result = [next(lines)]
    for rows in cases.values():
        result.append(next(lines))
        for row in rows:
            require(set(row) == set(prior.INPUTS+MEASUREMENTS) and
                    all(type(row[k]) is int and 0 <= row[k] <= 65535 for k in MEASUREMENTS),
                    'Unsigned gram readings required')
            result.append(next(lines)+f" {row['CupG']} {row['DrawG']}".encode())
    return b'\n'.join(result)+b'\n'


def translation_unit(block):
    """Amend only the standalone input codec. The generated bytes precede it."""
    driver = prior.translation_unit(b'')
    anchor = b'      fb.HEADSTATE = head;'
    require(driver.count(anchor) == 1, 'Driver changed')
    return block+driver.replace(anchor, b'''      unsigned cup, draw;
      if (!(std::cin >> cup >> draw) || cup > 65535 || draw > 65535) return 6;
      fb.CUPG = cup;
      fb.DRAWG = draw;
'''+anchor)


def native(folder, data):
    block, identity = verified_sources()
    unit = translation_unit(block)
    source = folder/'isolated.cpp'
    executable = folder/'isolated'
    source.write_bytes(unit)
    def rel(path):
        return path.relative_to(ROOT).as_posix()
    def call(name, args, payload=b''):
        result = subprocess.run(prior.command(args), cwd=ROOT, input=payload,
                                capture_output=True, timeout=90)
        (folder/(name+'.stdout')).write_bytes(result.stdout)
        (folder/(name+'.stderr')).write_bytes(result.stderr)
        require(result.returncode == 0, f'{name} returned {result.returncode}, see preserved logs')
        return result.stdout
    args = ['/usr/bin/g++', '-std=c++17', '-O1', '-DSTRUCPP_THREADED', '-fno-gnu-unique',
            '-I', rel(BUILD/'generated'), '-I', rel(prior.INCLUDE), rel(source), '-o', rel(executable)]
    version = call('version', ['/usr/bin/g++', '--version']).decode('ascii').splitlines()[0]
    call('compile', args)
    binary = sha(executable.read_bytes())
    require(source.read_bytes() == unit and verified_sources() == (block, identity), 'Source drift')
    output = call('run', [rel(executable)], data)
    require(sha(executable.read_bytes()) == binary, 'Binary drift')
    return output, dict(identity, compiler=version, compiler_args=args, unit_sha256=sha(unit),
                        binary_sha256=binary)


def previous():
    inputs = (LEGACY/'scans.txt').read_bytes()
    outputs = (LEGACY/'run.stdout').read_bytes()
    report = (LEGACY/'report.json').read_bytes()
    require((sha(inputs), sha(outputs), sha(report)) == (V1_INPUTS, V1_OUTPUTS, V1_REPORT),
            'Missing or changed baseline')
    require(inputs == prior.wire(prior.fixtures()), 'Earlier inputs differ')
    return prior.decode(prior.fixtures(), outputs)


def summarize(inputs, rows):
    def active(k):
        return [i for i, r in enumerate(rows) if r[k]]
    def witness(n):
        return None if n is None else dict(scan=n, **{k: inputs[n][k] for k in
            ('CupG','DrawG','TotalKg','CupLow','AtHome','AtFill','HeadQuiet','HeadState')},
            **{k: rows[n][k] for k in ('Phase','Failure','Destination','Permit')})
    fault = next(iter(active('Failure')), None)
    permits = active('Permit')
    return dict(scans=len(rows), trip_scan=fault, failure=rows[-1]['Failure'],
                first_permit=permits[0] if permits else None, permit_scans=len(permits),
                dose_scans=len(active('Dose')), drain_scans=len(active('Drain')),
                phases=[[i, x['Phase']] for i, x in enumerate(rows)
                        if i == 0 or rows[i-1]['Phase'] != x['Phase']],
                quiet_destination_scans=[i for i, x in enumerate(rows)
                    if x['Failure'] and x['Destination'] and inputs[i]['HeadQuiet']
                    and inputs[i]['HeadState'] not in (2,4)],
                fault_image=witness(fault), permit_image=witness(permits[0] if permits else None),
                final_image=witness(len(rows)-1))


def check(name, inputs, rows, summary):
    expected = {
        'totalizer_reversal': (80, 19), 'low_before_any_draw': (231, 23),
        'low_stuck_false': (325, 24), 'refill_after_permit': (332, 21),
        'premature_low': (231, 21), 'meter_moves_on_quiet_return': (210, 20),
    }
    if name in CHALLENGES:
        scan, fault, _ = CHALLENGES[name]
    else:
        scan, fault = expected.get(name, prior.TRIPS.get(name, (None,0))[-2:])
    require((summary['trip_scan'],summary['failure']) == (scan,fault), 'First failure or code')
    for n, (x, y) in enumerate(zip(inputs, rows, strict=True)):
        require(y['Dose']+y['Drain']+y['Permit'] <= 1, 'Authority overlap')
        if scan is not None and n >= scan:
            require(y['Phase'] == 9 and y['Failure'] == fault and not any(y[k] for k in
                    ('Move','Dose','Drain','Permit')), 'Latched stop')
            active = not x['HeadQuiet'] or x['HeadState'] in (2,4)
            located = x['Valid'] and x['Enabled'] and x['AtFill'] and not x['AtHome'] and x['Raised'] and x['StationFree']
            require(y['Destination'] == int(active and located), 'Failure destination')
            continue
        require(y['Failure'] == 0 and y['Destination'] == int(y['Phase'] in (2,3)), 'Destination sequence')
        if y['Dose']:
            require(x['AtFill'] and not x['AtHome'] and not x['CupHigh'] and x['Raised'] and
                    x['StationFree'] and x['ProductionOK'] and y['Phase'] == 2, 'Dose scope')
        if y['Drain']:
            require(x['AtHome'] and not x['AtFill'] and x['WasteFree'] and not x['PumpFault'] and
                    not x['Held'] and not x['CupLow'] and y['Phase'] == 5, 'Pump scope')
        if y['Permit']:
            require(x['AtHome'] and not x['AtFill'] and not x['Held'] and x['CupLow'] and
                    (x['CupG'], x['DrawG']) == (20,236) and y['Phase'] == 6, 'Premature permit')
    if not fault:
        prior.check_case(name, inputs, rows)
    elif scan > 325:
        require(summary['first_permit'] == 325 and summary['permit_scans'] == scan-325,
                'Permit revocation')
    else:
        require(summary['first_permit'] is None, 'Permit before failed handoff')


def analyze(cases, output, earlier):
    traces = prior.decode(cases, output)
    outcomes, errors = {}, {}
    for name, inputs in cases.items():
        rows = traces[name]
        summary = outcomes[name] = summarize(inputs, rows)
        if name in earlier:
            old = earlier[name]
            before = summarize(inputs, old)
            summary['v1'] = {k:before[k] for k in ('trip_scan','failure','drain_scans',
                                                   'first_permit','permit_scans','quiet_destination_scans')}
            changed = [i for i, pair in enumerate(zip(rows, old, strict=True)) if pair[0] != pair[1]]
            summary['changed_scans'] = len(changed)
            summary['first_change'] = changed[0] if changed else None
        try:
            check(name, inputs, rows, summary)
        except ValueError as exc:
            errors[name] = str(exc)
    return outcomes, errors


def run(folder):
    target = folder.resolve()
    require(target.parent == TESTS.resolve() and not target.exists() and target.name.isidentifier(),
            'Use a fresh named child of block_v2')
    earlier = previous()
    cases = fixtures()
    target.mkdir()
    data = wire(cases)
    (target/'scans.txt').write_bytes(data)
    output, build = native(target, data)
    outcomes, errors = analyze(cases, output, earlier)
    unchanged = [name for name in earlier if not outcomes[name]['changed_scans']]
    report = dict(version='s1.collector.block_review.v2', scope='Standalone native function block on '
                  'synthetic open-loop 100 ms inputs. No PLC owner, pressure sensor, mechanical motion, '
                  'measured liquid, ABI binding, runtime timing or process qualification.',
                  assumptions='A nominal 255.742 g cup, suction 2.5 g per eligible prior scan, 20 g heel, '
                  'nearest gram with ties to even. No measured pump motion in premature_low. Only the '
                  'command latch is assessed after a terminal trip. Head activity and pump switches '
                  'are qualitative conditions. Permit refers only to the parked collector.',
                  build=build, harness_sha256=sha(Path(__file__).read_bytes()),
                  prior_harness_sha256=sha(Path(prior.__file__).read_bytes()),
                  earlier=dict(inputs=V1_INPUTS, outputs=V1_OUTPUTS, report=V1_REPORT,
                               matched_cases=len(earlier), matched_scans=sum(map(len, earlier.values())),
                               identical_outputs=unchanged),
                  inputs=prior.INPUTS+MEASUREMENTS, outputs=prior.OUTPUTS,
                  outputs_prefix=['case_index','scan_index'], wire_order=list(cases),
                  data_sha256=sha(data), results_sha256=sha(output), cases=outcomes,
                  scans=sum(map(len, cases.values())), errors=errors, checks_passed=not errors,
                  failure_codes=sorted({x['failure'] for x in outcomes.values() if x['failure']}),
                  whole_testbed_qualified=False, physical_qualification=False, customer_release=False)
    with (target/'report.json').open('x', encoding='utf8', newline='\n') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
    print(len(cases), 'cases,', report['scans'], 'scans,', len(unchanged), 'unchanged V1 output histories')
    require(not errors, str(errors))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output', type=Path)
    run(ap.parse_args().output)
