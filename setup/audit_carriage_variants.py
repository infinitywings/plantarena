"""Offline measurement review of the four isolated carriage solver/drive variants.

Usage: python -B setup/audit_carriage_variants.py <variants01> --output <fresh.json>
The command succeeds on an intact review even when no run passes the declared
velocity tests. Consult velocity_passed and rejected_variants for disposition.
No participant, carriage driver, solver or simulation runtime is loaded.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_prime_carriage as baseline

check, digest, read = baseline.check, baseline.digest, baseline.read
ROOT = baseline.ROOT
ORIGINAL = ROOT/'outputs/plantarena_diag_20261221/carriage01'
ORIGINAL_SCENE = 'bacc5a4aacaa271e19233a50e1ec46967ac56cc3083e9704552130b1cb65e3a3'
ORIGINAL_PROTOCOL = '4476628d92c3f62bef93e32f87d6b22efcfe46e90d9bf0334b8ad6799d5ebf3c'
ORIGINAL_RESULT = 'b5dfbc5cccd7be9390046958a4b3242a6c09104fe171e379c44f58cb518d431d'
DRIVER = 'b8f4aa8cf5fd8391e4b82d745753b95e542d72ac95f58c5898d138331e300bb9'
LAUNCHER = 'a8c6af67846a5279b4f950ed5739c587c5df27178ebcc77cf8db0c3bec0921a6'
PRIOR_READER = '95a5464fffd4b41c4fe5078d26429d1d1e04942e98ac5bab04be641dfd7759fc'
# Intake receipts bind the corresponding scenes and trajectories, including failures.
INTAKE = {
    'TGS_position': '7192b6805ee765e2189d25cf23c4a37d170522dd66803b98194dc7b853044887',
    'PGS_position': '3a43fad8371062e56eb338fbd843f0bc978c04abc5055b04d5de109c941e60e7',
    'TGS_feedforward': 'd13cd9e28567cf0ea8489c6f9eabc02354f855439cf05f0431eb66f24fdcdfdf',
    'PGS_feedforward': '5c6093cd2f1caec8b12f455891b57f18169621b67a49b65a106751834b1e6e3e',
}
LIMITS = dict(max_integral_error_m=.002, max_trapezoid_error_m=.002, max_speed_gap_m_s=.005)
INPUT_FIELDS = ('frame', 'steps', 'time_s', 'target_m', 'contents', 'transfer', 'mass_kg')
LEGS = {'outbound': (0, 240), 'loaded_return': (2400, 2760)}
HZ = 120


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def derivative(n):
    """Differentiate the prescribed quintic at the sampling instant."""
    if 0 < n < 216:
        elapsed, count, step = n, 216, .27
    elif 2400 < n < 2712:
        elapsed, count, step = n-2400, 312, -.27
    else:
        return 0.
    return HZ*step*30*elapsed**2*(count-elapsed)**2/count**5


def commands(rows, original, feedforward):
    """Test authored position and velocity targets plus the binary32 USD attributes."""
    projected = []
    fingerprint = hashlib.sha256()
    nonzero_rate = 0
    for n, (row, prior) in enumerate(zip(rows, original, strict=True)):
        check(set(row) == set(prior) | {'drive_readback', 'rate_target_m_s'}, f'frame fields {n}')
        common = encode({k: row[k] for k in INPUT_FIELDS})
        check(common == encode({k: prior[k] for k in INPUT_FIELDS}), f'shared trace mismatch {n}')
        fingerprint.update(common+b'\n')
        rate = row['rate_target_m_s']
        expect = derivative(n) if feedforward else 0.
        check(baseline.finite(rate) and abs(rate-expect) < 1e-12 and
              abs(row['target_m']-baseline.reference(n)) < 1e-12, f'command mismatch {n}')
        pair = row['drive_readback']
        check(baseline.vector(pair, 2) and pair == [f32(row['target_m']), f32(rate)], f'drive readback {n}')
        nonzero_rate += int(rate != 0.)
        projected.append({k: row[k] for k in prior})
    return projected, dict(shared_trace_sha256=fingerprint.hexdigest(), frames=len(projected),
                           nonzero_rate_targets=nonzero_rate, readback_pairs=len(projected))


def hardware(text, original, solver, fixed):
    """Require exactly the two declared edits relative to the pinned source scene."""
    check(solver in ('TGS', 'PGS'), 'unknown solver')
    old_target = '        float drive:linear:physics:targetPosition = 0\n'
    old_physics = '    bool physxScene:enableGPUDynamics = 0\n'
    expected = original.replace(old_target, old_target+'        float drive:linear:physics:targetVelocity = 0\n')
    expected = expected.replace(old_physics, old_physics+f'    uniform token physxScene:solverType = "{solver}"\n')
    check(expected == text and expected != original, 'scene edits beyond solver and velocity attribute')
    return baseline.scene(text, fixed)


def segment(rows, first, last):
    """Integrate on one leg, so outbound and return errors cannot cancel."""
    y = [r['p'][1] for r in rows[first:last+1]]
    v = [r['v'][1] for r in rows[first:last+1]]
    poses = [(after-before)*HZ for before, after in zip(y, y[1:])]
    right = math.fsum(v[1:])/HZ
    trap = (math.fsum(v)-(v[0]+v[-1])/2)/HZ
    travel = y[-1]-y[0]
    gaps = [abs(s-u) for s, u in zip(poses, v[1:])]
    # This fit is descriptive only. Do not substitute its time scale in any gate.
    power = math.fsum(u*u for u in v[1:])
    scale = math.fsum(s*u for s, u in zip(poses, v[1:]))/power if power else None
    return dict(frames=[first, last], displacement_m=travel, right_integral_m=right,
                trapezoid_integral_m=trap, integral_error_m=abs(right-travel),
                trapezoid_error_m=abs(trap-travel), max_speed_gap_m_s=max(gaps),
                peak_gap_frame=first+1+gaps.index(max(gaps)),
                pose_speed_per_reported_speed_fit=scale,
                max_fit_residual_m_s=max(abs(s-u*scale) for s, u in zip(poses, v[1:])) if power else None)


def consistency(rows):
    paths = {name: segment(rows, a, b) for name, (a, b) in LEGS.items()}
    full = segment(rows, 0, len(rows)-1)
    observed = dict(max_integral_error_m=max(s['integral_error_m'] for s in paths.values()),
                    max_trapezoid_error_m=max(s['trapezoid_error_m'] for s in paths.values()),
                    max_speed_gap_m_s=full['max_speed_gap_m_s'])
    failures = [k for k in LIMITS if observed[k] > LIMITS[k]]
    return dict(legs=paths, observed=observed, rejected_metrics=failures, velocity_passed=not failures,
                maximum_gap_frame=full['peak_gap_frame'])


def compare(rows, original):
    return dict(max_abs_position_difference_m=max(abs(x['p'][1]-y['p'][1]) for x, y in zip(rows, original)),
                max_abs_velocity_difference_m_s=max(abs(x['v'][1]-y['v'][1]) for x, y in zip(rows, original)),
                differing_positions=sum(x['p'] != y['p'] for x, y in zip(rows, original)),
                differing_velocities=sum(x['v'] != y['v'] for x, y in zip(rows, original)))


def variant(folder, prior, packets, fixed, original, cfg):
    name = folder.name
    solver, mode = name.split('_')
    protocol = dict(variant=name, options=list(INTAKE), config=cfg, limits=LIMITS, driver=DRIVER, launcher=LAUNCHER,
                    scene=ORIGINAL_SCENE, original=ORIGINAL_PROTOCOL)
    check(encode(protocol) == encode(read(folder/'protocol.json')), name+' changed plan')
    files = {f: digest(folder/f) for f in ('protocol.json', 'frames.jsonl', 'result.json', 'scene.usda')}
    check(files['result.json'] == INTAKE[name], name+' changed result')
    usd = (folder/'scene.usda').read_text(encoding='utf8')
    hardware(usd, original, solver, fixed)
    rows, command = commands(baseline.lines(folder/'frames.jsonl'), prior, mode == 'feedforward')
    physical = baseline.trajectory(rows, packets, fixed)
    metrics = consistency(rows)
    check(abs(physical['max_speed_disagreement_m_s']-metrics['observed']['max_speed_gap_m_s']) < 1e-12,
          'speed discrepancy disagreement')
    for leg, path in metrics['legs'].items():
        check(abs(path['trapezoid_error_m']-physical['travel'][leg]['absolute_error_m']) < 1e-12,
              'travel disagreement')
    expected = dict(status='complete', variant=name, whole_testbed_qualified=False, customer_release=False,
                    live_wet=False, closed_loop=False, physics_engine='physx', solver_attribute=solver,
                    frames=physical['frames'], contents=physical['contents'],
                    maximum=dict(speed=physical['max_speed_m_s'], stopped_error=physical['max_stopped_error_m'],
                                 mirror_shift=physical['peak_shift_m']),
                    frames_sha256=files['frames.jsonl'], scene_sha256=files['scene.usda'])
    check(encode(read(folder/'result.json')) == encode(expected), name+' result disagreement')
    log = folder.with_suffix('.log')
    raw = log.read_bytes()
    text = raw.decode('utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')
    check('Simulation App Shutting Down' in text and
          [baseline.decode(s) for s in text.splitlines() if s.startswith('{"status":')] == [expected],
          name+' runtime log mismatch')
    summary = {k: physical[k] for k in ('max_speed_m_s', 'pose_peak_speed_m_s', 'max_stopped_error_m',
               'max_moving_target_error_m', 'max_mass_error_kg', 'transfer_count', 'freeboard')}
    return dict(status='complete', solver_attribute=solver, mode=mode, files=files, log_sha256=digest(log),
                command_checks=command, motion_and_loading=summary, comparison_to_original=compare(rows, prior),
                **metrics)


def audit(folder):
    check(digest(Path(baseline.__file__)) == PRIOR_READER and
          digest(ROOT/'setup/run_s1_carriage_variant.py') == DRIVER and
          digest(ROOT/'setup/launch_s1_carriage_variants.ps1') == LAUNCHER, 'changed reader or producer')
    check(digest(ORIGINAL/'scene.usda') == ORIGINAL_SCENE and digest(ORIGINAL/'result.json') == ORIGINAL_RESULT
          and digest(ORIGINAL/'protocol.json') == ORIGINAL_PROTOCOL, 'original carriage changed')
    check({p.name for p in folder.iterdir()} == set(INTAKE) | {n+'.log' for n in INTAKE},
          'missing or unplanned variant')
    original_audit = baseline.audit(ORIGINAL)
    cfg = read(ROOT/baseline.CONFIG)
    packets, wet = baseline.source(cfg)
    fixed = baseline.station(cfg)
    prior = list(baseline.lines(ORIGINAL/'frames.jsonl'))
    source = (ORIGINAL/'scene.usda').read_text(encoding='utf8')
    variants = {n: variant(folder/n, prior, packets, fixed, source, cfg) for n in INTAKE}
    check(len({r['command_checks']['shared_trace_sha256'] for r in variants.values()}) == 1, 'unmatched inputs')
    reference = consistency(prior)
    position = variants['TGS_position']
    delta = {k: position['observed'][k]-reference['observed'][k] for k in LIMITS}
    rejected = [n for n, v in variants.items() if not v['velocity_passed']]
    return dict(version='s1.carriage_variants.review.v1', verified=True, velocity_passed=not rejected,
                motion_and_loading_passed=True, rejected_variants=rejected, limits=LIMITS,
                reader_sha256=digest(Path(__file__)), prior_reader_sha256=PRIOR_READER, driver_sha256=DRIVER,
                launcher_sha256=LAUNCHER, original_files=original_audit['files'], wet=wet,
                original_against_variant_limits=reference, TGS_position_minus_original=delta,
                variants=variants, closed_loop=False, live_wet=False, whole_testbed_qualified=False,
                customer_release=False, formal_rank=None,
                interpretation=[
                    'Readback is the authored binary32 drive attribute. No independent actuator response sensor.',
                    'The shared trace digest covers '+', '.join(INPUT_FIELDS)+'.',
                    'Use the larger absolute error across [0,240] and [2400,2760] frames for each quadrature.',
                    'Compare each Y displacement times 120 Hz with the velocity at the right endpoint.',
                    'Reported time and step counts cannot establish the internal integration timebase.',
                    'Fits are descriptive. No retrospective rescaling changes the observed failures.',
                    'The original scene had no explicit solver attribute. The variant imports that scene.',
                    'One run per condition. No causal attribution of the observed differences.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    check(not args.output.resolve().is_relative_to(args.folder.resolve()), 'write outside variants')
    with args.output.open('x', encoding='utf8') as sink:
        try:
            result = audit(args.folder)
            body = json.dumps(result, indent=2, allow_nan=False)
        except Exception as exc:
            json.dump(dict(verified=False, error=f'{type(exc).__name__}: {exc}'), sink)
            raise
        sink.write(body+'\n')
    print('Measurements verified. Rejected variants:', ', '.join(result['rejected_variants']))


if __name__ == '__main__':
    main()
