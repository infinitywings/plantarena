"""Offline IF97 consistency of one bench04 arm, including each raw event image.

Use --through SECONDS for a right-bounded live prefix. For a finished arm use
--receipt-sha256 ORIGINAL_DIGEST instead. Outputs are exclusive audit basenames.
No simulation, interpolation, controller replay or cross-arm qualification.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from functools import lru_cache
import hashlib
from importlib.metadata import version
import json
import math
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
POOL = ROOT / 'outputs/plantarena_recovery_20261222'
BUILD = '0cdd185197ee3559b6d1caa1b0ded378dd3fe51e30aa2bd6241863ca5a5dbd02'
CONTROL = '559e5c3d746f366e12ac74a946959fd7bfda3f97f085253fe6dd453ebc264bc5'
GATE = '12f4540682dcd154d997172266e1eb830e9ccfbd09c716ba99f31520e94509ea'
HEADER = '46cce9764f180dd999d3e7a2de0b5f6878de8d625e0afb04d83a324da143c3a0'
PLANS = {
    'normal': '5e90daf91488c8407730e64e75ca2e4db7b404e044e56d2fd3bd2f413dc10f5d',
    'refined': '270fb29f29f436a9a6e5be21e1c13634859570ae3067e7acd0c626dea6c568f8',
    'full': '20f158c546843467144312503da8e63807896fae6f11cc474a50eadb270cac49',
    'unheated': 'ceadc3f2bf6b16e9bcce5e6bb1d8b9da9b9ff15a9fdc53a3790caafd043e9c10',
}
PHASE = 'outputs/processnet_phase_qualification_v1/audit_v2.json'
GRID = 'outputs/materialflow_upstream_20261027/caloric_reference_v2_readback.json'
CRITERIA = 'configs/scenarios/concentration_qualification_v1.json'
PINS = {
    'configs/modelica/phase_reference.in': '3b13b1502882f4377f213c203caf487c1bbdb832bbc878e4f8a6472e2cd1dd69',
    'configs/modelica/phase_reference.lock': '6589e7da2ba6c101de8f8c4f1f1347e57705f39461b68c9d257ba21c4b446398',
    PHASE: 'b7b309188e30138363f6f2ba5360135569c69c3e1031550bf0e83c6c183d7c7b',
    GRID: '680de1fc2fd73040e1df47d272953613bf2939e7e069a5246ae0b36a5e088d9e',
    CRITERIA: 'afe58e99063839bed8ce9934d73bba4533f4f060fea332b7b64bb6f73da0432a',
}
END = 36000
SCOPE = ('One bench04 recording, pure-water IF97, equilibrium drums and printed liquid states only. '
         'Vapour volume is capacity less observed liquid volume. Receiver-medium mapping is a '
         'projection at bench pressure, not an observation of a connected stock tank. '
         'No continuous-time bounds, mixture, vacuum startup, cavitation, calibration, '
         'control, conservation, cross-arm, production or plant qualification.')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def regular(path):
    require(path.is_file() and not path.is_symlink(), f'Missing or indirect file {path}')
    return path


def sha(path):
    with regular(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), 'Duplicate JSON key')
    return obj


def read(path, pin=None):
    data = regular(path).read_bytes()
    require(pin is None or digest(data) == pin, f'Digest mismatch {path}')
    obj = json.loads(data, object_pairs_hook=unique)
    json.dumps(obj, allow_nan=False)
    return obj


def verify_receipt(folder, pin, job):
    hashes = read(folder/'receipt.json', pin)
    names = {'plan.json', 'recover_JacA.bin', 'trace.csv', 'simulation-exit.json', 'simulation.log'}
    require(set(hashes) == names and {p.name for p in folder.iterdir()} == names | {'receipt.json'},
            'Wrong receipt inventory')
    for name in names:
        require(sha(folder/name) == hashes[name], f'Changed arm artifact {name}')
    expected = ['../recover', '-f=../recover_init.xml', '-s=dassl', '-noEventEmit',
                '-r=trace.csv', '-maxStepSize='+str(job['max_step_s'])]
    if job['overrides']:
        expected.append('-override='+','.join(f'{k}={v}' for k, v in job['overrides'].items()))
    run = read(folder/'simulation-exit.json', hashes['simulation-exit.json'])
    require(run['command'] == expected and type(run['status']) is int and run['status'] == 0
            and 0 < run['elapsed_s'] <= 7200
            and 'simulation finished successfully' in (folder/'simulation.log').read_text().lower(),
            'Wrong arm command or unsuccessful/late simulation')
    return hashes['trace.csv']


def bind(folder, arm, receipt):
    require(arm in PLANS and folder == POOL/'bench04'/arm and not folder.is_symlink()
            and not folder.parent.is_symlink(), 'Only the named bench04 arm is supported')
    base = folder.parent
    build = read(base/'build.json', BUILD)
    inputs = read(base/'inputs.json', build['inputs'])
    for name, field in [('recover', 'binary'), ('recover_init.xml', 'init'),
                        ('recover_JacA.bin', 'jacobian'), ('compile.log', 'compile_log')]:
        require(sha(base/name) == build[field], f'Build changed {name}')
    require(inputs['spec'] == GATE and sha(base/'build.mos') == inputs['script'], 'Wrong protocol')
    for name, pin in inputs['sources'].items():
        if name != 'Complex.mo':  # only its acquisition digest is available in the local build
            require(sha(base/name) == pin, f'Snapshot changed {name}')
    spec = read(base/'recovery_gate_v1.json', GATE)
    job, = [j for j in spec['runs'] if j['name'] == arm]
    plan = read(folder/'plan.json', PLANS[arm])
    require(plan == dict(job, build=BUILD, control=CONTROL, admitted=False, formal_rank=None)
            and sha(folder/'recover_JacA.bin') == build['jacobian'], 'Cross-arm or changed acquisition')
    if receipt is not None:
        return verify_receipt(folder, receipt, job)
    require(not (folder/'simulation-exit.json').exists() or (folder/'receipt.json').is_file(),
            'Stopped arm without a successful receipt')


def cut(through):
    if through is None:
        return END
    require(math.isfinite(through) and 0 <= through < END/5, 'Prefix must precede 7200 s')
    step = round(through*5)
    require(step < END and abs(through-step/5) <= 1e-10, 'Prefix must lie on the 200 ms grid')
    return step


def frames(path, through, evidence):
    """Hash exactly the rows used. A live cut needs a complete next-grid witness."""
    end = cut(through)
    h = hashlib.sha256()
    counts = Counter()
    previous, previous_scan, previous_time, prior = -1, -1, -1., None
    witness = None
    with regular(path).open('rb') as f:
        line = f.readline()
        require(line.endswith(b'\n') and digest(line.rstrip(b'\r\n')) == HEADER, 'Column contract')
        fields = [key.removeprefix('rec.') for key in next(csv.reader([line.decode('ascii')]))]
        require(len(fields) == len(set(fields)) == 130, 'Duplicate or missing column')
        h.update(line)
        for raw in f:
            require(raw.endswith(b'\n'), 'Truncated raw row')
            z = dict(zip(fields, map(float, raw.split(b',')), strict=True))
            require(all(map(math.isfinite, z.values())), 'Nonfinite trace')
            t, scan = z['time'], z['scanNumber']
            i = round(5*t)
            require(0 <= i <= END and abs(t-i/5) < 1e-6 and t >= previous_time-1e-6
                    and i in (previous, previous+1), f'Gap or reversed time {t}')
            require(scan in (i-1, i) and scan >= previous_scan, f'Bad scan {scan} at {t}')
            if through is not None and i > end:
                witness = t
                break
            if i == previous:
                # Native finalization may repeat the final state at the stop time.
                require((raw != prior and counts[i] < 2) or (i == END and counts[i] < 3),
                        f'Duplicate observation at {t}')
            elif i == 0:
                require(scan == -1, 'Missing opening image')
            counts[i] += 1
            previous, previous_scan, previous_time, prior = i, scan, t, raw
            h.update(raw)
            yield z
    require(previous == end and counts[0] == 2 and (through is None or witness is not None),
            'Missing opening image or incomplete right edge')
    evidence.update(sha256=h.hexdigest(), through_s=end/5, last_raw_s=previous_time,
                    next_grid_witness_s=witness, raw_rows=sum(counts.values()), unique_grid=len(counts),
                    extra_same_clock_rows=sum(counts.values())-len(counts),
                    sample_multiplicities=dict(Counter(counts.values())))


def table_checks(water):
    """R7-97(2012) Tables 35 and 36, identical points and bounds to audit_concentration."""
    p_err = max(abs(float(water(T=t, x=0).P)-p)/p for t, p in
                [(300., .00353658941), (500., 2.63889776), (600., 12.3443146)])
    t_err = max(abs(float(water(P=p, x=0).T)-t) for p, t in
                [(.1, 372.755919), (1., 453.035632), (10., 584.149488)])
    require(p_err < 1e-8 and t_err < 1e-6, 'IF97 saturation reference tables')
    return dict(table35_max_relative_pressure_error=p_err, table36_max_temperature_error_K=t_err)


def linear_reference(points):
    """Invert the affine MSL LinearWater_pT_Ambient h(p,T) from its pinned fixture."""
    data = {(r['temperature_K'], r['pressure_Pa']): r['receiverH'] for r in points}
    require(len(points) == len(data) == 15, 'Missing or duplicate linear-water reference point')
    h0 = data[298.15, 100000]
    cp = (data[303.15, 100000]-h0)/5
    hp = (data[298.15, 103000]-h0)/3000
    def temperature(pa, h):
        return 298.15 + (h-h0-hp*(pa-100000))/cp
    error = max(abs(temperature(row['pressure_Pa'], row['upstreamH'])-row['mappedT']) for row in points)
    require(error < 1e-9 and all(abs(temperature(p, h)-t) < 1e-9 for (t, p), h in data.items()),
            'Linear-water inverse fixture')
    return temperature, dict(h_298K15_100kPa_J_kg=h0, cp_J_kg_K=cp, dh_dp_J_kg_Pa=hp,
                             maximum_fixture_error_K=error, points=len(points))


def reference():
    for name, pin in PINS.items():
        require(sha(ROOT/name) == pin, f'Historical reference changed {name}')
    versions = {k: version(k) for k in ('iapws', 'numpy', 'scipy')}
    require(versions == dict(iapws='1.5.5', numpy='2.4.6', scipy='1.17.1'), 'Phase lock versions')
    from iapws import IAPWS97
    from iapws.iapws97 import _Backward1_T_Ph
    old = read(ROOT/PHASE, PINS[PHASE])['reference']
    require(old['implementation'] == 'iapws1.5.5' and old['passed'] is True and
            old['checks'] == dict(table35=True, table36=True), 'Historical phase table gate')
    grid = read(ROOT/GRID, PINS[GRID])
    require(grid['passed'] is True, 'Caloric reference failed')
    linear, calibration = linear_reference(grid['points'])
    checks = table_checks(IAPWS97)
    # Cache only identical input states. No pressure or enthalpy binning.
    @lru_cache(maxsize=256)
    def saturated(pa):
        return IAPWS97(P=pa/1e6, x=0), IAPWS97(P=pa/1e6, x=1)

    @lru_cache(maxsize=256)
    def temperatures(pa, h):
        state = IAPWS97(P=pa/1e6, h=h/1000)
        require(state.region == 1, 'Bridge outside IF97 liquid region 1')
        return float(_Backward1_T_Ph(pa/1e6, h/1000)), float(state.T)

    return (saturated, temperatures, linear, 1000*float(IAPWS97(P=.1, T=298.15).h)), dict(
        versions=versions, tables=checks, source=old['source'], linear_medium=calibration,
        input_sha256=PINS, criteria=read(ROOT/CRITERIA, PINS[CRITERIA])['criteria'])


def drum(z, name, size, saturated):
    p, vl = z[name+'.p'], z[name+'.V_l']
    require(p == z[name+'P'] and vl == z[name+'Vol'] and 700 < p < 50000
            and 1e-5 < vl < size-1e-5, f'Invalid {name} pressure or volume')
    liquid, gas = saturated(p)
    ml, mg = float(liquid.rho)*vl, float(gas.rho)*(size-vl)
    t = float(liquid.T)
    fluid = 1000*(ml*float(liquid.u) + mg*float(gas.u))
    metal = 2*500*(t-273.15)
    observed_liquid = z[name+'Kg']
    total = z[name+'Total']
    require(total > observed_liquid > 0, 'Invalid drum inventory')
    errors = dict(saturation_K=t-z[name+'T'], liquid_kg=ml-observed_liquid,
                  vapour_kg=mg-(total-observed_liquid), total_kg=ml+mg-total,
                  stored_J=fluid+metal-z[name+'J'])
    values = dict(pressure_Pa=p, liquid_m3=vl, vapour_m3=size-vl, liquid_kg=ml, vapour_kg=mg,
                  fluid_internal_J=fluid, metal_J=metal, saturation_K=t, liquid_h_J_kg=1000*float(liquid.h))
    return errors, values


def observe(z, model, report):
    saturated, temperatures, linear, opening_h = model
    peaks, times, spans = report['max_abs'], report['peak_at_s'], report['ranges']
    def error(key, value):
        require(math.isfinite(value), 'Nonfinite residual '+key)
        if key not in peaks or peaks[key] < abs(value):
            peaks[key], times[key] = abs(value), z['time']

    def span(key, value):
        require(math.isfinite(value), 'Nonfinite property '+key)
        low, high = spans.get(key, (value, value))
        spans[key] = [min(low, value), max(high, value)]

    combined = {'stored_J': 0., 'total_kg': 0.}
    for i, (name, size) in enumerate([('evap', .005), ('cond', .010)], 1):
        residuals, values = drum(z, name, size, saturated)
        for key, value in residuals.items():
            error(name+'_'+key, value)
        for key in combined:
            combined[key] += residuals[key]
        for key, value in values.items():
            span(name+'_'+key, value)
        if name == 'evap':
            error('evap_exit_J_kg', values['liquid_h_J_kg']-z['liquidH'])
        rho = values['liquid_kg']/values['liquid_m3']
        work = (100000-values['pressure_Pa'])/(.65*rho)
        error(name+'_lift_J_kg', work-z[f'pumpSpecific[{i}]'])
    for key, value in combined.items():
        error('drums_'+key, value)
    error('opening_J_kg', z['hOpening']-opening_h)
    require(1 < z['stockKg'] <= 100.00001 and z['bKg'] > 0 and z['outH'] == z['returnLine.h']
            and 0 <= z['accepted'] <= z['transfer'], 'Invalid liquid path')
    error('buffer_J_kg', z['bJ']/z['bKg']-z['bH'])
    p = z['admittedPressure']
    error('stock_Pa', z['stockPressure']-(100000+9.81*z['stockKg']/.15))
    error('receiving_Pa', p-max(100000, z['stockPressure']))
    error('return_lift_J_kg', (p-100000)/(.65*997)-z['pumpSpecific[3]'])
    for label in ('b', 'out'):
        direct, iterative = temperatures(100000., z[label+'H'])
        error(label+'_backward_K', z[label+'T']-direct)
        span(label+'_logged_minus_iterative_K', z[label+'T']-iterative)
    # rec.outT is evaluated at 100 kPa. Both receiving media must use the
    # same outH and receiving pressure. Pump work is already in the line.
    backward, exact = temperatures(p, z['outH'])
    mapped = linear(p, z['outH'])
    projection = dict(receiving_Pa=p, IF97_backward_K=backward, IF97_iterative_K=exact,
                      linear_K=mapped, pressure_shift_K=backward-direct,
                      linear_minus_backward_K=mapped-backward, linear_minus_iterative_K=mapped-exact)
    for key, value in projection.items():
        span('projected_'+key, value)
    if z['accepted'] > 0:
        report['accepted_raw_rows'] += 1
        for key, value in projection.items():
            span('accepted_'+key, value)
        error('accepted_bridge_K', mapped-backward)


def limits(criteria):
    bounds = {'accepted_bridge_K': .05, 'stock_Pa': 1e-6, 'receiving_Pa': 1e-6,
              'b_backward_K': 1e-5, 'out_backward_K': 1e-5}
    for metric in ('opening', 'buffer', 'evap_exit', 'return_lift', 'evap_lift', 'cond_lift'):
        bounds[metric+'_J_kg'] = .001
    for name in ('evap', 'cond', 'drums'):
        bounds[name+'_stored_J'] = criteria['property_energy_j_max']
        bounds[name+'_total_kg'] = criteria['property_mass_kg_max']
        if name != 'drums':
            bounds[name+'_saturation_K'] = criteria['property_temperature_k_max']
            for phase in ('liquid', 'vapour'):
                bounds[name+'_'+phase+'_kg'] = criteria['property_mass_kg_max']
    return bounds


def review(arm, through, receipt, prefix_pin, report):
    require((through is None) != (receipt is None) and (through is not None or prefix_pin is None),
            'Choose a prefix or a receipt-pinned full arm')
    cut(through)
    base = POOL/'bench04'/arm
    report.update(arm=arm, acquisition='bench04', through_requested_s=through,
                  receipt_sha256=receipt, expected_prefix_sha256=prefix_pin,
                  build_sha256=BUILD, plan_sha256=PLANS[arm], control_sha256=CONTROL,
                  header_sha256=HEADER, gate_sha256=GATE, reader_sha256=sha(Path(__file__)),
                  trace={}, accepted_raw_rows=0, max_abs={}, peak_at_s={}, ranges={})
    trace_pin = bind(base, arm, receipt) or prefix_pin
    model, report['reference'] = reference()
    for row in frames(base/'trace.csv', through, report['trace']):
        observe(row, model, report)
    actual = report['trace']['sha256']
    require(trace_pin is None or actual == trace_pin, 'Trace pin mismatch')
    # Re-read to detect in-place replacement while a live file continued growing.
    second = {}
    for _ in frames(base/'trace.csv', through, second):
        pass
    require(report['trace'] == second and bind(base, arm, receipt) == (trace_pin if receipt else None)
            and sha(Path(__file__)) == report['reader_sha256'], 'Evidence changed during review')
    bounds = limits(report['reference']['criteria'])
    require(set(bounds)-set(report['max_abs']) == (set() if report['accepted_raw_rows'] else {'accepted_bridge_K'}),
            'Missing property checks')
    failures = [key for key, v in report['max_abs'].items() if v > bounds[key]]
    report.update(limits=bounds, failures=failures, observed_checks_passed=not failures,
                  full_record_verified=receipt is not None and not failures,
                  accepted_bridge_passed=('accepted_bridge_K' not in failures
                                          if report['accepted_raw_rows'] else None))


class Once(argparse.Action):
    def __call__(self, parser, args, value, option_string=None):
        if getattr(args, self.dest) is not None:
            parser.error('Duplicate '+option_string)
        setattr(args, self.dest, value)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--arm', required=True, action=Once, choices=PLANS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--through', type=float, action=Once)
    mode.add_argument('--receipt-sha256', action=Once)
    parser.add_argument('--prefix-sha256', action=Once, help='Prior SHA-256 of header and all rows through the cut')
    parser.add_argument('--output', required=True, action=Once)
    args = parser.parse_args()
    require(re.fullmatch('[A-Za-z0-9_-]+[.]json', args.output), 'Expected fresh audit basename')
    out = POOL/'audit'/args.output
    out.parent.mkdir(parents=True, exist_ok=True)
    report = dict(scope=SCOPE, prefix=args.through is not None, observed_checks_passed=False,
                  full_record_verified=False, whole_plant_qualified=False, admitted=False, formal_rank=None)
    with out.open('x', encoding='utf-8') as stream:
        try:
            review(args.arm, args.through, args.receipt_sha256, args.prefix_sha256, report)
        except Exception as exc:
            report['error'] = f'{type(exc).__name__}: {exc}'
        json.dump(report, stream, allow_nan=False, indent=2)
        stream.write('\n')
    print(out, sha(out), report.get('error') or report.get('failures') or 'observed checks passed')
    if not report['observed_checks_passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
