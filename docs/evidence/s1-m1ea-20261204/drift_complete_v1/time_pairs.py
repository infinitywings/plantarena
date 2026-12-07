"""Offline replica of the per-pair work in CapperScene.read for a pair within 0.2 m (seat_geometry, the force dot,
relative speed, geom.update) and in the driver's pair witness dict. rotation() uses numpy instead of pxr Gf (not
installed here); the cost is an estimate. Pair states come from complete_v1's sampled capper witness rows."""
import json, sys, time
import numpy as np
from pathlib import Path
S = Path(sys.argv[1])

def rotation(q):
    w, x, y, z = map(float, q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)],
                     [2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x)],
                     [2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)]])

package = {'body_size_m': [0.12, 0.12, 0.15], 'lid_size_m': [0.13, 0.13, 0.02], 'lid_skirt_width_m': 0.004, 'lid_membrane_m': 0.002}
plan = {'seat_corner_margin_m': 0.001, 'seat_z_tolerance_m': 0.004}

def seat_geometry(body, lid):
    bp = np.array(body['p']); lp = np.array(lid['p']); br = rotation(body['q']); lr = rotation(lid['q'])
    x, y, z = package['body_size_m']; sx, sy, sz = package['lid_size_m']; rim = package['lid_skirt_width_m']
    underside = sz / 2 - package['lid_membrane_m']
    corners = [(np.array([a * x / 2, b * y / 2, z / 2]) @ br + bp - lp) @ lr.T for a in (-1, 1) for b in (-1, 1)]
    margin = plan['seat_corner_margin_m']
    return {'seated': bool(np.dot(br[2], lr[2]) > .9999 and all(abs(c[0]) < sx / 2 - rim - margin and abs(c[1]) < sy / 2 - rim - margin and abs(c[2] - underside) < plan['seat_z_tolerance_m'] for c in corners)),
            'rim_corners_in_lid_m': [c.tolist() for c in corners], 'relative_p_body_m': ((lp - bp) @ br.T).tolist(), 'up_dot': float(np.dot(br[2], lr[2]))}

pairs = []
for line in open(S / 'sizes_capper_physics_witnesses.rows.jsonl', encoding='utf-8'):
    r = json.loads(json.loads(line)['row'])
    for k, v in r['pairs'].items():
        pairs.append((v['body'], v['lid']))
pairs = pairs[-40:]
contact = np.zeros(3)
N = 20000
t0 = time.perf_counter()
for i in range(N):
    b, l = pairs[i % len(pairs)]
    if np.linalg.norm(np.array(l['p']) - np.array(b['p'])) > .2:
        continue
    g = seat_geometry(b, l)
    force = float(np.dot(contact, rotation(b['q'])[2])); speed = float(np.linalg.norm(np.array(l['v']) - b['v']))
    g.update(compression_N=force, relative_speed_m_s=speed)
    w = {'body': b, 'lid': l, 'geometry': g, 'normal_force_N': [0., 0., 0.]}
t1 = time.perf_counter()
per_pair_ms = (t1 - t0) * 1e3 / N
far = 0
t2 = time.perf_counter()
for i in range(N):
    b, l = pairs[i % len(pairs)]
    if np.linalg.norm(np.array(l['p']) - np.array(b['p']) + 1.0) > .2:
        far += 1
t3 = time.perf_counter()
print(json.dumps({'pairs_sampled': len(pairs), 'near_pair_ms': round(per_pair_ms, 4), 'far_pair_ms': round((t3 - t2) * 1e3 / N, 4),
                  'extra_ms_per_frame_for_28_more_near_pairs': round(28 * (per_pair_ms - (t3 - t2) * 1e3 / N), 2)}))
