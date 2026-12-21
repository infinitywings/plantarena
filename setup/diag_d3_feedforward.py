"""D3 unload-carry diagnostics for revision 14 (docs/scenarios/S1_M1EA_D3_FEEDFORWARD_20261205_EN.md). Reads saved outputs only.

For each carry judged by setup/audit_filled_grip.py (its readback gives uid, start and end frame), over the free-carry
frames (owner ROBOT, jaws closed, mode and grip HOLD, contact with the two jaws only), per motion phase:
- the body's net motion along the carrier x axis (the ledge axis);
- the RMS and largest difference between the finite-difference carrier rate and the PhysX carrier velocity, in the
  carrier frame (section 1 of the doc);
- the jaw friction ratio |F_t|/|F_n| (jaw contacts with |F_n| > 0.5 N), median and largest.
With revision 14 it also reads ros2_velocity_feedforward.jsonl.gz (velocity-target readback against the command) and
ros2_control_trace.jsonl.gz (position target against the controller reference).

Usage: python setup/diag_d3_feedforward.py <attempt folder> --readback <filled_grip_readback.json> --output <json>
"""
import argparse
import collections
import gzip
import json
from pathlib import Path

import numpy as np

JAWS = ('ROBOT_JAW_MINUS', 'ROBOT_JAW_PLUS')
PHASES = {'load': ('PICK_CLEAR', 'Q_HOVER', 'Q_LOW'), 'unload': ('U_Q_CLEAR', 'U_DEPART', 'U_OUT_HOVER', 'U_OUT_LOW')}


def matrix(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def rows(path):
    from sim.materialflow.s1_delta import records as read_rows
    yield from read_rows(path)


def phase(token):
    return str(token).split(':')[0] if token else None


def collect(folder, carries):
    windows = [(c['uid'], c['start_frame'], c['end_frame']) for c in carries]
    out = collections.defaultdict(list)
    for v in rows(folder / 'handling_physics_witnesses.jsonl.gz'):
        f = v['frame'];hits = [(u, a) for u, a, b in windows if a <= f <= b]
        if not hits:continue
        rb = v['robot'];car = rb['tool']['carrier'];cmd = v.get('command') or {}
        for uid, a in hits:
            body = v['bodies'].get(uid)
            if body is None:continue
            names = {}
            for g in ('support_forces_N', 'handling_contact_forces_N', 'friction_forces_N', 'mechanism_contact_forces_N'):
                for n, x in (body.get(g) or {}).items():
                    if np.linalg.norm(x) > 1e-6:names.setdefault(n, {})[g] = x
            free = (v['physical_owners'][uid]['owner'] == 'ROBOT' and rb.get('jaws_closed') and rb.get('mode') == 'HOLD'
                    and cmd.get('grip_mode') == 'HOLD' and set(names) <= set(JAWS) and rb.get('jaw_contact_points') is not None)
            if not free:continue
            R = matrix(car['q']);rel = R.T @ (np.array(body['position_world_m']) - np.array(car['p']))
            mu = []
            for n in JAWS:
                d = names.get(n, {});fn = np.linalg.norm(d.get('handling_contact_forces_N', [0, 0, 0]))
                if fn > .5:mu.append(float(np.linalg.norm(d.get('friction_forces_N', [0, 0, 0])) / fn))
            out[(uid, a)].append({'f': f, 'phase': phase(rb.get('motion_token')), 'rel': rel, 'cp': np.array(car['p']),
                                  'cv': np.array(car['v']), 'R': R, 'mu': mu})
    return out


def summarize(series, dt):
    kind = 'unload' if any(r['phase'] in PHASES['unload'] for r in series) else 'load'
    first = series[0]['rel'];result = {'kind': kind, 'frames': len(series),
        'maximum_in_tool_motion_mm': float(max(np.linalg.norm(r['rel'] - first) for r in series) * 1e3), 'phases': {}}
    for name in PHASES[kind]:
        seg = [r for r in series if r['phase'] == name]
        if len(seg) < 20:continue
        contiguous = [i for i in range(1, len(seg)) if seg[i]['f'] == seg[i - 1]['f'] + 1]
        diff = np.array([seg[i]['R'].T @ ((seg[i]['cp'] - seg[i - 1]['cp']) / dt - seg[i]['cv']) for i in contiguous])
        rate = np.array([seg[i]['R'].T @ ((seg[i]['cp'] - seg[i - 1]['cp']) / dt) for i in contiguous])
        mu = np.array([m for r in seg for m in r['mu']])
        result['phases'][name] = {'frames': len(seg), 'net_motion_x_mm': float((seg[-1]['rel'][0] - seg[0]['rel'][0]) * 1e3),
            'peak_carrier_rate_mm_s': (np.abs(rate).max(axis=0) * 1e3).round(1).tolist(),
            'rms_rate_minus_physx_velocity_mm_s': (np.sqrt((diff ** 2).mean(axis=0)) * 1e3).round(1).tolist(),
            'max_rate_minus_physx_velocity_mm_s': (np.abs(diff).max(axis=0) * 1e3).round(1).tolist(),
            'friction_ratio_median': float(np.median(mu)) if len(mu) else None,
            'friction_ratio_p99': float(np.percentile(mu, 99)) if len(mu) else None,
            'friction_ratio_max': float(mu.max()) if len(mu) else None}
    return result


def feedforward(folder):
    path = folder / 'ros2_velocity_feedforward.jsonl.gz'
    if not path.exists():return None
    n = err = 0;active = 0;peak = 0.;missing = 0;pre_err = 0.;pre_missing = 0;motion_peak = collections.defaultdict(float)
    for r in rows(path):
        n += 1
        if r['command'] is None:missing += 1;continue
        c = np.array(r['command']);err = max(err, float(np.abs(np.array(r['velocity_target']) - c).max()))
        if np.abs(c).max() > 0:active += 1;peak = max(peak, float(np.abs(c).max()))
        if r['token'] is not None:motion_peak[r['token']] = max(motion_peak[r['token']], float(np.abs(c).max()))
        pre = r.get('velocity_target_pre_step')  # criterion 4' (doc section 8); absent before that revision
        if pre is None:pre_missing += 1
        else:pre_err = max(pre_err, float(np.abs(np.array(pre) - c).max()))
    return {'frames': n, 'frames_without_command': missing, 'frames_with_nonzero_command': active,
            'maximum_abs_command_rad_s': peak, 'maximum_readback_minus_command_rad_s': err,
            'frames_without_pre_step_readback': pre_missing, 'maximum_pre_step_readback_minus_command_rad_s': pre_err if pre_missing < n - missing else None,
            'motions': len(motion_peak), 'motions_with_zero_command': sorted(t for t, p in motion_peak.items() if p == 0),
            'smallest_motion_peak_command_rad_s': min(motion_peak.values()) if motion_peak else None}


def joint_velocity_consistency(folder):
    """Section 6 (declared after the criterion-4 readback failed): per motion group, the RMS difference between the
    PhysX joint velocity and the encoder (finite-difference) joint velocity over moving frames (|encoder v| > 0.02
    rad/s), per joint. A PD drive with a zero velocity target damps the PhysX velocity against the motion; an
    effective feedforward removes that difference."""
    groups = {'approach': ('HOME', 'PICK_HOVER', 'PICK_LOW', 'PICK_CONTACT'), 'load': PHASES['load'] + ('Q_RETRACT', 'Q_SAFE'),
              'unload': ('U_Q_HOVER', 'U_Q_LOW', 'U_Q_CONTACT') + PHASES['unload'] + ('U_OUT_RETRACT',)}
    acc = {g: [] for g in groups}
    for v in rows(folder / 'handling_physics_witnesses.jsonl.gz'):
        rb = v['robot'];name = phase(rb.get('motion_token'))
        for g, names in groups.items():
            e = rb.get('joint_encoder_velocities_rad_s')  # no encoder rate yet on the first frame after a reset
            if name in names and e is not None and len(e) == len(rb['joint_velocities']) and None not in e:
                acc[g].append((rb['joint_velocities'], e))
    out = {}
    for g, pairs in acc.items():
        if not pairs:continue
        V = np.array([p[0] for p in pairs]);E = np.array([p[1] for p in pairs]);res = []
        for j in range(V.shape[1]):
            m = np.abs(E[:, j]) > .02
            res.append(None if m.sum() < 20 else round(float(np.sqrt(((V[m, j] - E[m, j]) ** 2).mean())), 4))
        out[g] = {'frames': len(pairs), 'rms_physx_minus_encoder_velocity_rad_s': res}
    return out


def position_targets(folder):
    worst = 0.;n = 0
    for r in rows(folder / 'ros2_control_trace.jsonl.gz'):
        n += 1;worst = max(worst, float(np.abs(np.array(r['target']) - np.array(r['reference'])).max()))
    return {'frames': n, 'maximum_position_target_minus_reference_rad': worst}


def main():
    p = argparse.ArgumentParser();p.add_argument('folder', type=Path);p.add_argument('--readback', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True);p.add_argument('--dt', type=float, default=1 / 120)
    p.add_argument('--skip-traces', action='store_true')
    a = p.parse_args();carries = json.loads(a.readback.read_text())['carries']
    data = collect(a.folder, carries)
    out = {'carries': [{'uid': uid, 'start_frame': start, **summarize(series, a.dt)} for (uid, start), series in sorted(data.items(), key=lambda x: x[0][1])]}
    for kind in ('load', 'unload'):
        for name in PHASES[kind]:
            vals = [c['phases'][name] for c in out['carries'] if name in c['phases']]
            if vals:
                out.setdefault('pooled', {})[name] = {'carries': len(vals),
                    'rms_x_mean_mm_s': float(np.mean([v['rms_rate_minus_physx_velocity_mm_s'][0] for v in vals])),
                    'rms_x_max_mm_s': float(np.max([v['rms_rate_minus_physx_velocity_mm_s'][0] for v in vals])),
                    'friction_ratio_median_of_medians': float(np.median([v['friction_ratio_median'] for v in vals if v['friction_ratio_median'] is not None])),
                    'friction_ratio_max': float(np.max([v['friction_ratio_max'] for v in vals if v['friction_ratio_max'] is not None]))}
    out['joint_velocity_consistency'] = joint_velocity_consistency(a.folder)
    if not a.skip_traces:
        out['feedforward_record'] = feedforward(a.folder);out['position_targets'] = position_targets(a.folder)
    a.output.write_text(json.dumps(out, indent=1), encoding='utf-8')
    print(json.dumps(out.get('pooled'), indent=1))


if __name__ == '__main__':
    main()
