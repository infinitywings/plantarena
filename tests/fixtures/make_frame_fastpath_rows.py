"""Builds tests/fixtures/frame_fastpath_rows.json.gz from a stored D1 run (M1e-a revision 15a tests).

Usage: python tests/fixtures/make_frame_fastpath_rows.py <attempt folder>
Takes three macro-scan records of trace.jsonl.gz within the first 240 s (one with a robot contact, one with a capper
pair, one at the first caps near 90 s), and keeps only what the fast paths read: the 60 body rows (pose,
velocity and the recorded contact dictionaries) and, per capper lane, the bodies, lids, mechanisms and the lid
contact matrices (stored sparse). Floats are the recorded values (float32 values written as Python floats), so the
float32 arrays the views returned can be rebuilt exactly. No path or wall-clock field is kept.
"""
import gzip, json, sys
from pathlib import Path


def sparse(m):
    out = []
    for i, row in enumerate(m):
        for j, v in enumerate(row):
            if any(x != 0 for x in v): out.append([i, j, v])
    return {'shape': [len(m), len(m[0]) if m else 0, 3], 'nonzero': out}


def pick(folder):
    best = {}
    with gzip.open(Path(folder) / 'trace.jsonl.gz', 'rt', encoding='utf-8') as s:
        for line in s:
            r = json.loads(line)
            if r['sim_s'] > 240: break
            items = r['items']
            robot = sum(bool(v['handling_contact_forces_N']) for v in items.values())
            pairs = sum(len(r['capper'][L]['geometries']) for L in r['capper'])
            rows = sum(len(v['support_forces_N']) + len(v['mechanism_contact_forces_N']) + len(v['handling_contact_forces_N']) + len(v['friction_forces_N']) for v in items.values())
            for key, score in (('robot_contact', robot * 1000 + rows), ('capper_pair', pairs * 1000 + rows), ('first_caps', -abs(r['sim_s'] - 90.))):
                if score > best.get(key, (-1, None))[0]: best[key] = (score, r)
    return best


def main():
    folder = Path(sys.argv[1]); best = pick(folder)
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    frames = []
    for key in ('robot_contact', 'capper_pair', 'first_caps'):
        r = best[key][1]
        keep = ('position_world_m', 'orientation_wxyz', 'velocity', 'aabb_min_world_m', 'aabb_max_world_m', 'aabb_min_cell_m',
                'support_forces_N', 'mechanism_contact_forces_N', 'handling_contact_forces_N', 'friction_forces_N')
        cap = {}
        for L, raw in r['capper'].items():
            cap[L] = {'bodies': raw['bodies'], 'lids': raw['lids'], 'mechanisms': raw['mechanisms'], 'geometries': raw['geometries'],
                      'lid_normal_forces_N': sparse(raw['lid_normal_forces_N']), 'lid_friction_forces_N': sparse(raw['lid_friction_forces_N']),
                      'contact_paths_count': len(raw['contact_paths'])}
        frames.append({'selected_for': key, 'tick': r['tick'], 'sim_s': r['sim_s'],
                       'items': {uid: {k: v[k] for k in keep} for uid, v in r['items'].items()}, 'capper': cap})
    out = {'source': 'M1e-a smoke_v8 trace.jsonl.gz, three macro-scan records within the first 240 s',
           'zone_ids': [z['id'] for z in manifest['zones']], 'body_size_m': manifest['body_size_m'],
           'capper_package': {k: manifest['package'][k] for k in ('lid_size_m', 'lid_tare_kg', 'body_size_m', 'lid_skirt_width_m', 'lid_membrane_m')},
           'capper_plan': {k: manifest['capper_plan'][k] for k in ('source_inner_s_m', 'seat_corner_margin_m', 'seat_z_tolerance_m')},
           'capper_zones': {z['lane']: {'x': z['stop_x'], 'y': z['y']} for z in manifest['zones'] if z['id'].startswith('CAP_')},
           'frames': frames}
    target = Path(__file__).with_name('frame_fastpath_rows.json.gz')
    with gzip.open(target, 'wt', encoding='utf-8', compresslevel=9) as f: json.dump(out, f, allow_nan=False)
    print(target.name, target.stat().st_size, [(f['selected_for'], f['tick']) for f in frames])


if __name__ == '__main__':
    main()
