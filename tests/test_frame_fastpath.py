"""M1e-a revision 15a/15b: the fast paths equal the code they replace, bit for bit (docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md,
"Fifth continuation"). The OLD_* functions below are verbatim copies of the replaced code (5b52e7e), with only the Isaac
calls injected: the view arrays as arguments, Gf's quaternion matrix as `rotation`. Outputs are compared as canonical
JSON (repr of every float, key order kept), so a difference in any bit, sign of zero or order fails.
"""
import gzip
import io
import itertools
import json
import math
from pathlib import Path

import numpy as np
import pytest

from sim.materialflow import frame_fastpath as fp
from sim.materialflow.capping import ReferenceRetainer

FIXTURE = Path(__file__).parent / 'fixtures' / 'frame_fastpath_rows.json.gz'


def rotation(q):
    """Row-vector rotation matrix of a w, x, y, z quaternion (the convention of Gf.Matrix3d(Gf.Quatd))."""
    w, x, y, z = (float(v) for v in q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)],
                     [2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x)],
                     [2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)]])


def canon(o):
    return json.dumps(o, allow_nan=True)


# ---- verbatim copies of the replaced code ------------------------------------------------------------------------

def OLD_snapshot(item_ids, body_paths, positions, quats, vel, contacts, ff, counts, starts, corners, offset, zone_ids, mechanisms, contact_names):
    items = {}; friction = np.zeros_like(contacts)
    for i in range(len(item_ids)):
        for j in range(contacts.shape[1]):
            start=int(starts[i,j]);count=int(counts[i,j])
            if count:friction[i,j]=ff[start:start+count].sum(axis=0)
    for i,item in enumerate(item_ids):
        q=quats[i].astype(float);p=positions[i].astype(float)
        rot=rotation(q)
        points=corners@rot+p
        lo,hi=points.min(axis=0),points.max(axis=0)
        items[item]={'body_path':body_paths[i],'position_world_m':p.tolist(),'orientation_wxyz':q.tolist(),
            'velocity':vel[i].astype(float).tolist(),'aabb_min_world_m':lo.tolist(),'aabb_max_world_m':hi.tolist(),
            'aabb_min_cell_m':(lo-offset).tolist(),'aabb_max_cell_m':(hi-offset).tolist(),
            'position_cell_m':(p-offset).tolist(),
            'support_forces_N':{z:contacts[i,j].astype(float).tolist() for j,z in enumerate(zone_ids) if np.linalg.norm(contacts[i,j])>1e-8},
            'mechanism_contact_forces_N':{key:contacts[i,len(zone_ids)+j].astype(float).tolist() for j,key in enumerate(mechanisms) if np.linalg.norm(contacts[i,len(zone_ids)+j])>1e-8},
            'handling_contact_forces_N':{key:contacts[i,len(zone_ids)+len(mechanisms)+j].astype(float).tolist() for j,key in enumerate(contact_names) if np.linalg.norm(contacts[i,len(zone_ids)+len(mechanisms)+j])>1e-8},
            'friction_forces_N':{key:friction[i,j].astype(float).tolist() for j,key in enumerate(list(zone_ids)+list(mechanisms)+contact_names) if np.linalg.norm(friction[i,j])>1e-8}}
    return items


def OLD_forces(normal, f, counts, starts):
    friction=np.zeros_like(normal)
    for i in range(normal.shape[0]):
        for j in range(normal.shape[1]):
            st=int(starts[i,j]);n=int(counts[i,j])
            if n:friction[i,j]=f[st:st+n].sum(axis=0)
    return normal,friction


def OLD_states(p, q, v, w, ids):
    return {uid:{'p':p[i].astype(float).tolist(),'q':q[i].astype(float).tolist(),'v':v[i].astype(float).tolist(),'w':w[i].astype(float).tolist()} for i,uid in enumerate(ids)}


def OLD_seat_geometry(body,lid,package,plan):
    bp=np.array(body['p']);lp=np.array(lid['p']);br=rotation(body['q']);lr=rotation(lid['q'])
    x,y,z=package['body_size_m'];sx,sy,sz=package['lid_size_m'];rim=package['lid_skirt_width_m']
    underside=sz/2-package['lid_membrane_m']
    corners=[(np.array([a*x/2,b*y/2,z/2])@br+bp-lp)@lr.T for a in (-1,1) for b in (-1,1)]
    margin=plan['seat_corner_margin_m']
    return {'seated':bool(np.dot(br[2],lr[2])>.9999 and all(abs(c[0])<sx/2-rim-margin and abs(c[1])<sy/2-rim-margin and abs(c[2]-underside)<plan['seat_z_tolerance_m'] for c in corners)),
        'rim_corners_in_lid_m':[c.tolist() for c in corners],
        'relative_p_body_m':((lp-bp)@br.T).tolist(),'up_dot':float(np.dot(br[2],lr[2]))}


def OLD_lid_loop(self, frame, dt, bodies, lids, mech, contact, friction):
    geometries={}
    for i,lid in enumerate(self.lid_ids):
        for j,body in enumerate(self.body_ids):
            if np.linalg.norm(np.array(lids[lid]['p'])-np.array(bodies[body]['p']))>.2:continue
            geom=OLD_seat_geometry(bodies[body],lids[lid],self.package,self.plan);geometries[body+':'+lid]=geom
            force=float(np.dot(contact[i,j],rotation(bodies[body]['q'])[2]));speed=float(np.linalg.norm(np.array(lids[lid]['v'])-bodies[body]['v']))
            geom.update(compression_N=force,relative_speed_m_s=speed)
            self.law.observe(frame,dt,body,lid,geom['seated'],force,speed,lambda b,l:self.create_fastener(b,l,bodies[b],lids[l]))
        lp=lids[lid]['p'];r=rotation(lids[lid]['q']);sx,sy,sz=self.package['lid_size_m']
        bounds=[(np.array([a*sx/2,b*sy/2,c*sz/2])@r+lp).tolist() for a in (-1,1) for b in (-1,1) for c in (-1,1)]
        source_s=[self.sign*(v[1]-self.y) for v in bounds];max_z=max(v[2] for v in bounds)
        if min(source_s)<self.plan['source_inner_s_m'] and lid not in self._departed:
            self._departed.add(lid);self._dry_events.append({'event':'lid_source_boundary_departure','frame':frame,'lid_id':lid,'p':lp,'q':lids[lid]['q']})
        ps=self.sign*(mech['ShuttleZ']['p'][1]-self.y)-.005
        released=ps-max(source_s)>.005 or mech['ShuttleZ']['p'][2]-.0025>max_z+.005
        supported=float((contact+friction)[i,:,2].sum())>.25*self.package['lid_tare_kg']*9.81
        if (lid in self._departed and lid not in self._arrived and max(source_s)<self.plan['source_inner_s_m']
                and abs(self.sign*(lp[1]-self.y))<.003 and abs(lp[0]-self.x)<.003 and released and supported):
            self._arrived.add(lid);self._dry_events.append({'event':'lid_nest_supported_receipt','frame':frame,'lid_id':lid,'p':lp,'q':lids[lid]['q'],'support_N':float((contact+friction)[i,:,2].sum()),'released_from_pusher':True})
    return geometries


def OLD_lid_sensor(ln, ff, counts, starts, lid_sensor_ids, lid_filter_names):
    lfr=np.zeros_like(ln);lid_contacts={};calls=[]
    for i,lidid in enumerate(lid_sensor_ids):
        for j,name in enumerate(lid_filter_names):
            c0=int(counts[i,j])
            if c0:lfr[i,j]=ff[int(starts[i,j]):int(starts[i,j])+c0].sum(axis=0)
            total=ln[i,j]+lfr[i,j]
            if np.linalg.norm(total)>1e-8:
                lid_contacts.setdefault(lidid,{})[name]={'normal_N':ln[i,j].astype(float).tolist(),'friction_N':lfr[i,j].astype(float).tolist()}
                calls.append((lidid,name,float(np.linalg.norm(total))))
    return lid_contacts,calls


# ---- helpers -------------------------------------------------------------------------------------------------------

def patches(friction_cells, shape, rng=None):
    """Friction patch arrays (ff, counts, starts) whose per-cell sums are the given float32 cell values; with rng, some
    cells are split into two or three patches."""
    counts = np.zeros(shape[:2], np.uint32); starts = np.zeros(shape[:2], np.uint32); rows = []
    for (i, j), value in friction_cells:
        value = np.asarray(value, np.float32); k = 1 if rng is None else int(rng.integers(1, 4))
        parts = [value] if k == 1 else [value * np.float32(0.5)] * (k - 1) + [value - np.float32(0.5) * np.float32(k - 1) * value]
        starts[i, j] = len(rows); counts[i, j] = k; rows.extend(parts)
    rows.append(np.zeros(3, np.float32))
    return np.array(rows, np.float32), counts, starts


class Law(ReferenceRetainer):
    """The real retainer law plus a record of every call."""
    def __init__(self, plan):
        super().__init__(plan); self.calls = []

    def observe(self, frame, dt, body, lid, seated, compression_N, relative_speed, create):
        self.calls.append((frame, body, lid, seated, repr(compression_N), repr(relative_speed)))
        return super().observe(frame, dt, body, lid, seated, compression_N, relative_speed, create)


class Cap:
    def __init__(self, lane, lid_ids, body_ids, package, plan, x, y):
        self.lane = lane; self.lid_ids = list(lid_ids); self.body_ids = list(body_ids); self.package = package
        self.plan = {**plan, 'fastener_compression_N': 2., 'fastener_compression_s': .05, 'fastener_unload_N': 1.}
        self.x = x; self.y = y; self.sign = 1 if lane == 'A' else -1
        self.law = Law(self.plan); self._departed = set(); self._arrived = set(); self._dry_events = []; self.fasteners = []

    def create_fastener(self, b, l, bb, ll):
        self.fasteners.append((b, l, repr(bb['p']), repr(ll['p']))); return '/Fasteners/' + b + '__' + l

    def state(self):
        return canon({'calls': self.law.calls, 'records': self.law.records, 'events': self.law.events, 'departed': sorted(self._departed),
                      'arrived': sorted(self._arrived), 'dry': self._dry_events, 'fasteners': self.fasteners})


def dense(sparse):
    n, m, _ = sparse['shape']; a = np.zeros((n, m, 3), np.float32)
    for i, j, v in sparse['nonzero']: a[i, j] = v
    return a


def load_fixture():
    with gzip.open(FIXTURE, 'rt', encoding='utf-8') as f:
        return json.load(f)


def snapshot_inputs(fixture, frame, rng=None):
    items = frame['items']; ids = list(items)
    zone_ids = fixture['zone_ids']
    mech = sorted({k for v in items.values() for k in v['mechanism_contact_forces_N']}) + ['Mech_unused_1', 'Mech_unused_2']
    robot = sorted({k for v in items.values() for k in v['handling_contact_forces_N']}) + ['ROBOT_unused_1', 'ROBOT_unused_2']
    names = zone_ids + mech + robot; col = {k: j for j, k in enumerate(names)}
    n, nf = len(ids), len(names)
    positions = np.array([items[u]['position_world_m'] for u in ids], np.float32)
    quats = np.array([items[u]['orientation_wxyz'] for u in ids], np.float32)
    vel = np.array([items[u]['velocity'] for u in ids], np.float32)
    contacts = np.zeros((n, nf, 3), np.float32); cells = []
    for i, u in enumerate(ids):
        for group in ('support_forces_N', 'mechanism_contact_forces_N', 'handling_contact_forces_N'):
            for k, v in items[u][group].items(): contacts[i, col[k]] = v
        for k, v in items[u]['friction_forces_N'].items(): cells.append(((i, col[k]), v))
    ff, counts, starts = patches(cells, (n, nf), rng)
    size = fixture['body_size_m']
    corners = np.array(list(itertools.product(*[(-s / 2, s / 2) for s in size])))
    offset = np.array(items[ids[0]]['aabb_min_world_m'], float) - np.array(items[ids[0]]['aabb_min_cell_m'], float)
    return dict(item_ids=ids, body_paths=['/World/Bodies/' + u for u in ids], positions=positions, quats=quats, vel=vel,
                contacts=contacts, ff=ff, counts=counts, starts=starts, corners=corners, offset=offset,
                zone_ids=zone_ids, mechanisms=mech, contact_names=robot)


def new_snapshot(builder, a):
    friction = fp.friction_sums(a['contacts'], a['ff'], a['counts'], a['starts'], rows=len(a['item_ids']), cols=a['contacts'].shape[1])
    return builder.build(a['positions'], a['quats'], a['vel'], a['contacts'], friction)


def make_builder(a):
    return fp.SnapshotRows(a['item_ids'], a['body_paths'], a['corners'], a['offset'], a['zone_ids'], a['mechanisms'], a['contact_names'], rotation)


# ---- recorded rows ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('k', range(3))
def test_snapshot_equals_old_on_recorded_rows(k):
    fixture = load_fixture(); frame = fixture['frames'][k]
    a = snapshot_inputs(fixture, frame, rng=np.random.default_rng(k))
    old = OLD_snapshot(**a)
    builder = make_builder(a)
    assert canon(new_snapshot(builder, a)) == canon(old)
    # A second identical frame takes the reuse path for every body and is still equal.
    assert canon(new_snapshot(builder, a)) == canon(old) and builder.reused == len(a['item_ids'])
    # The rebuilt inputs reproduce the recorded rows (the fixture is faithful); the AABB within Gf's rounding.
    for uid, row in old.items():
        rec = frame['items'][uid]
        for key in ('position_world_m', 'orientation_wxyz', 'velocity', 'support_forces_N', 'mechanism_contact_forces_N', 'handling_contact_forces_N'):
            assert canon(row[key]) == canon(rec[key])
        assert np.allclose(row['aabb_min_world_m'], rec['aabb_min_world_m'], atol=1e-6)


def test_snapshot_reuse_with_moving_bodies():
    fixture = load_fixture(); a = snapshot_inputs(fixture, fixture['frames'][0])
    builder = make_builder(a); rng = np.random.default_rng(7)
    for step in range(6):
        moved = rng.choice(len(a['item_ids']), 8, replace=False)
        a['positions'][moved] += np.float32(1e-4) * rng.standard_normal((8, 3)).astype(np.float32)
        a['quats'][moved[:3]] = (a['quats'][moved[:3]] + np.float32(1e-5)).astype(np.float32)
        if step == 3: a['positions'][moved[0], 0] = np.float32(-0.0) if a['positions'][moved[0], 0] == 0 else a['positions'][moved[0], 0]
        assert canon(new_snapshot(builder, a)) == canon(OLD_snapshot(**a))
    assert builder.reused > 0 and builder.computed > len(a['item_ids'])


@pytest.mark.parametrize('k', range(3))
def test_capper_lid_loop_equals_old_on_recorded_rows(k):
    fixture = load_fixture(); frame = fixture['frames'][k]
    for L, raw in frame['capper'].items():
        z = fixture['capper_zones'][L]
        contact = dense(raw['lid_normal_forces_N']); friction = dense(raw['lid_friction_forces_N'])
        args = (frame['tick'] // 5, 1 / 120, raw['bodies'], raw['lids'], raw['mechanisms'], contact, friction)
        old_cap = Cap(L, raw['lids'], raw['bodies'], fixture['capper_package'], fixture['capper_plan'], z['x'], z['y'])
        new_cap = Cap(L, raw['lids'], raw['bodies'], fixture['capper_package'], fixture['capper_plan'], z['x'], z['y'])
        cache = fp.LidBoundsCache()
        for repeat in range(3):  # repeated frames: the retainer counts up, the bounds cache is reused
            f = args[0] + repeat
            old = OLD_lid_loop(old_cap, f, *args[1:])
            new = fp.capper_lid_loop(new_cap, f, *args[1:], OLD_seat_geometry, rotation, cache)
            assert canon(new) == canon(old)
            assert new_cap.state() == old_cap.state()
        assert len(old) == len(raw['geometries'])
        assert cache.reused == 2 * len(raw['lids'])


def test_capper_states_and_forces_equal_old():
    rng = np.random.default_rng(3)
    p = rng.standard_normal((60, 3)).astype(np.float32); q = rng.standard_normal((60, 4)).astype(np.float32)
    v = rng.standard_normal((60, 3)).astype(np.float32); w = rng.standard_normal((60, 3)).astype(np.float32)
    p[5] = [-0.0, 0.0, np.float32(1e-30)]
    ids = [f'A{i:03d}' for i in range(60)]
    assert canon(fp.state_rows(p, q, v, w, ids)) == canon(OLD_states(p, q, v, w, ids))
    normal = np.zeros((30, 67, 3), np.float32)
    cells = [((int(i), int(j)), rng.standard_normal(3).astype(np.float32)) for i, j in zip(rng.integers(0, 30, 40), rng.integers(0, 67, 40))]
    cells = list({c[0]: c for c in cells}.values())
    ff, counts, starts = patches(cells, normal.shape, rng)
    _, old = OLD_forces(normal, ff, counts, starts)
    new = fp.friction_sums(normal, ff, counts, starts)
    assert old.tobytes() == new.tobytes()


# ---- synthetic arrays ------------------------------------------------------------------------------------------------

def test_snapshot_synthetic_sparse_and_special_values():
    rng = np.random.default_rng(11); n, nz, nm, nr = 60, 32, 6, 5; nf = nz + nm + nr
    a = dict(item_ids=[f'B{i:03d}' for i in range(n)], body_paths=[f'/B{i}' for i in range(n)],
             positions=(rng.standard_normal((n, 3)) * 3).astype(np.float32), quats=np.tile(np.float32([1, 0, 0, 0]), (n, 1)),
             vel=rng.standard_normal((n, 6)).astype(np.float32), contacts=np.zeros((n, nf, 3), np.float32),
             corners=np.array(list(itertools.product(*[(-s / 2, s / 2) for s in (.16, .12, .08)]))), offset=np.array([0., 0., .68]),
             zone_ids=[f'Z{j}' for j in range(nz)], mechanisms=[f'M{j}' for j in range(nm)], contact_names=[f'R{j}' for j in range(nr)])
    for i in range(n):
        for j in rng.integers(0, nf, 3): a['contacts'][i, j] = rng.standard_normal(3)
    a['contacts'][0, 0] = [1e-9, 0, 0]          # nonzero, below the tolerance: kept out by the exact test
    a['contacts'][0, 1] = [-0.0, 0.0, -0.0]     # signed zeros: norm 0
    a['contacts'][1, 2] = [1e-8, 0, 0]          # at the tolerance (float32 of 1e-8)
    a['contacts'][2, 3] = [np.nan, 0, 0]        # NaN: norm NaN, not > tolerance in either version
    a['quats'][3] = [0.70710677, 0, 0, 0.70710677]
    cells = [((int(i), int(j)), rng.standard_normal(3).astype(np.float32)) for i, j in zip(rng.integers(0, n, 50), rng.integers(0, nf, 50))]
    cells = list({c[0]: c for c in cells}.values())
    a['ff'], a['counts'], a['starts'] = patches(cells, (n, nf), rng)
    builder = make_builder(a)
    for _ in range(3):
        assert canon(new_snapshot(builder, a)) == canon(OLD_snapshot(**a))
        a['positions'][::7] += np.float32(0.001)


def test_capper_pair_loop_borderline_distances():
    package = {'lid_size_m': [.167, .127, .003], 'lid_tare_kg': .014, 'body_size_m': [.16, .12, .08], 'lid_skirt_width_m': .002, 'lid_membrane_m': .0006}
    plan = {'source_inner_s_m': .065, 'seat_corner_margin_m': 1e-4, 'seat_z_tolerance_m': 6e-4}
    base = np.array([2.6, -.35, .9])
    offsets = [.2, .2 - 1e-12, .2 + 1e-12, .2 + 5e-7, .2 + 2e-6, .19999999999999998, .1, .0, .3, math.nextafter(.2, 1.), math.nextafter(.2, 0.)]
    bodies = {f'A{k:03d}': {'p': (base + [d, 0, 0]).tolist(), 'q': [1., 0., 0., 0.], 'v': [0., 0., 0.], 'w': [0., 0., 0.]} for k, d in enumerate(offsets)}
    bodies['A099'] = {'p': [float('nan'), 0., 0.], 'q': [1., 0., 0., 0.], 'v': [0., 0., 0.], 'w': [0., 0., 0.]}
    lids = {'LA000': {'p': base.tolist(), 'q': [1., 0., 0., 0.], 'v': [0., 0., 0.], 'w': [0., 0., 0.]},
            'LA001': {'p': (base + [0, .05, .04]).tolist(), 'q': [1., 0., 0., 0.], 'v': [0., 0., .01], 'w': [0., 0., 0.]}}
    mech = {'ShuttleZ': {'p': [2.6, -.2, .95]}}
    contact = np.random.default_rng(5).standard_normal((2, len(bodies) + 4, 3)).astype(np.float32); friction = contact * np.float32(.3)
    old_cap = Cap('A', lids, bodies, package, plan, 2.6, -.35); new_cap = Cap('A', lids, bodies, package, plan, 2.6, -.35)
    try:
        old = OLD_lid_loop(old_cap, 10, 1 / 120, bodies, lids, mech, contact, friction)
    except ValueError as exc:  # the NaN body makes the retainer refuse in the old code; the new code must refuse the same way
        with pytest.raises(ValueError, match=str(exc)):
            fp.capper_lid_loop(new_cap, 10, 1 / 120, bodies, lids, mech, contact, friction, OLD_seat_geometry, rotation, fp.LidBoundsCache())
        return
    new = fp.capper_lid_loop(new_cap, 10, 1 / 120, bodies, lids, mech, contact, friction, OLD_seat_geometry, rotation, fp.LidBoundsCache())
    assert canon(new) == canon(old) and new_cap.state() == old_cap.state()


def test_capper_pair_loop_without_nan():
    package = {'lid_size_m': [.167, .127, .003], 'lid_tare_kg': .014, 'body_size_m': [.16, .12, .08], 'lid_skirt_width_m': .002, 'lid_membrane_m': .0006}
    plan = {'source_inner_s_m': .065, 'seat_corner_margin_m': 1e-4, 'seat_z_tolerance_m': 6e-4}
    base = np.array([2.6, -.35, .9]); rng = np.random.default_rng(9)
    bodies = {f'A{k:03d}': {'p': (base + rng.uniform(-.3, .3, 3)).tolist(), 'q': [1., 0., 0., 0.], 'v': rng.standard_normal(3).tolist(), 'w': [0., 0., 0.]} for k in range(60)}
    for k, d in enumerate((.2, math.nextafter(.2, 1.), math.nextafter(.2, 0.), .2 + 9e-7)):
        bodies[f'A{k:03d}']['p'] = (base + [0, d, 0]).tolist()
    lids = {f'LA{k:03d}': {'p': (base + rng.uniform(-.1, .1, 3)).tolist(), 'q': [1., 0., 0., 0.], 'v': [0., 0., 0.], 'w': [0., 0., 0.]} for k in range(30)}
    lids['LA000']['p'] = base.tolist()
    mech = {'ShuttleZ': {'p': [2.6, -.2, .95]}}
    contact = rng.standard_normal((30, 64, 3)).astype(np.float32); friction = contact * np.float32(.3)
    old_cap = Cap('A', lids, bodies, package, plan, 2.6, -.35); new_cap = Cap('A', lids, bodies, package, plan, 2.6, -.35)
    cache = fp.LidBoundsCache()
    for f in range(10, 13):
        assert canon(fp.capper_lid_loop(new_cap, f, 1 / 120, bodies, lids, mech, contact, friction, OLD_seat_geometry, rotation, cache)) == \
            canon(OLD_lid_loop(old_cap, f, 1 / 120, bodies, lids, mech, contact, friction))
        assert new_cap.state() == old_cap.state()


def test_lid_sensor_loop_equals_old():
    rng = np.random.default_rng(13); n, m = 60, 6
    ln = np.zeros((n, m, 3), np.float32)
    for i, j in zip(rng.integers(0, n, 20), rng.integers(0, m, 20)): ln[i, j] = rng.standard_normal(3)
    ln[0, 0] = [1e-9, 0, 0]; ln[1, 1] = [-0.0, 0, 0]
    cells = [((int(i), int(j)), rng.standard_normal(3).astype(np.float32)) for i, j in zip(rng.integers(0, n, 15), rng.integers(0, m, 15))]
    cells = list({c[0]: c for c in cells}.values())
    cells.append(((2, 2), np.float32([1, 0, 0]))); ln[2, 2] = [-1, 0, 0]  # normal and friction cancel: total 0
    ff, counts, starts = patches(cells, (n, m), rng)
    ids = [f'L{i}' for i in range(n)]; names = ['ROBOT_A', 'ROBOT_B', 'FLOOR', 'CAP', 'Q502', 'TRAY']
    old_contacts, old_calls = OLD_lid_sensor(ln, ff, counts, starts, ids, names)
    new_contacts, new_calls = {}, []

    def on_contact(lidid, name, normal, friction, total):
        new_contacts.setdefault(lidid, {})[name] = {'normal_N': normal.astype(float).tolist(), 'friction_N': friction.astype(float).tolist()}
        new_calls.append((lidid, name, float(np.linalg.norm(total))))
    fp.lid_sensor_contacts(ln, ff, counts, starts, ids, names, on_contact)
    assert canon(new_contacts) == canon(old_contacts) and new_calls == old_calls


# ---- 15b -------------------------------------------------------------------------------------------------------------

def test_compression_level_one_decompresses_to_the_same_bytes():
    fixture = load_fixture()
    lines = [json.dumps(f, allow_nan=False) + '\n' for f in fixture['frames']] * 3
    out = {}; text = {}
    for level in (9, 1):
        buf = io.BytesIO()
        with gzip.open(buf, 'wt', encoding='utf-8', compresslevel=level) as s:  # the driver's call, text mode
            for line in lines: s.write(line)
        out[level] = gzip.decompress(buf.getvalue())
        with gzip.open(io.BytesIO(buf.getvalue()), 'rt', encoding='utf-8') as s: text[level] = s.read()
    assert out[1] == out[9] and text[1] == text[9] == ''.join(lines)


# ---- 15d -------------------------------------------------------------------------------------------------------------

def test_section_timers_off_by_default_and_profile_file(tmp_path):
    import gc
    from sim.materialflow import section_profile as sp
    assert sp.no_lap('anything') is None  # the driver's lap without --profile-sections: no timing, no file
    callbacks = len(gc.callbacks)
    prof = sp.SectionProfile(tmp_path / 'profile_sections.json', flush_frames=2)
    assert len(gc.callbacks) == callbacks + 1
    for frame in range(1, 5):
        prof.lap('loop_tail'); prof.frame(frame, frame / 120.)
        prof.lap('a'); gc.collect(); prof.lap('b')
    prof.extra['render_benchmark'] = {'viewport': False}
    prof.close()
    assert len(gc.callbacks) == callbacks and not (tmp_path / 'profile_sections.tmp').exists()
    data = json.loads((tmp_path / 'profile_sections.json').read_text(encoding='utf-8'))
    assert data['final'] and data['frames'] == 4 and list(data['sections']) == ['loop_tail', 'a', 'b']
    assert data['sections']['a']['laps'] == 4 and data['gc']['2']['collections'] >= 4 and len(data['windows']) == 2
    assert data['render_benchmark'] == {'viewport': False}
