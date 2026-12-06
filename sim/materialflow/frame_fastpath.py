"""Identity-safe fast paths for the per-frame reads of the native robot cycle (M1e-a revision 15a).

Declared in docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md, "Fifth continuation". Every function here returns what the
code it replaces returned, bit for bit and in the same order: it only skips work whose result is known to be empty
(all-zero rows, zero patch counts, pairs certainly beyond a distance) and reuses results of unchanged inputs. The
arithmetic on every value that is kept is the old arithmetic. Pure numpy, so tests/test_frame_fastpath.py can compare
it with verbatim copies of the replaced code without Isaac.
"""
import numpy as np


def friction_sums(shape_like, ff, counts, starts, rows=None, cols=None):
    """Per-cell sums of the friction patches, as zeros_like(shape_like) with each nonzero-count cell set to
    ff[start:start+count].sum(axis=0). Only cells with a nonzero count are visited, in row-major order, which is the
    order of the replaced double loop over range(rows) x range(cols)."""
    friction = np.zeros_like(shape_like)
    c = counts if rows is None and cols is None else counts[:rows, :cols]
    for i, j in zip(*np.nonzero(c)):
        start = int(starts[i, j]); count = int(counts[i, j])
        friction[i, j] = ff[start:start + count].sum(axis=0)
    return friction


def nonzero_rows(matrix):
    """Mask of the (i, j) rows of an (n, m, 3) force matrix with any component different from zero (NaN counts as
    nonzero). A row outside the mask has norm exactly 0, so it never passed a `norm > tolerance` test."""
    return (matrix != 0).any(axis=2)


def _filtered(row_matrix, mask_row, names, offset, tolerance, out):
    for j in np.flatnonzero(mask_row):
        value = row_matrix[offset + j]
        if np.linalg.norm(value) > tolerance:
            out[names[j]] = value.astype(float).tolist()
    return out


class SnapshotRows:
    """Builds native_robot_cycle.snapshot()'s per-body rows.

    `rotation(q)` is the driver's own quaternion-to-matrix call (Gf.Matrix3d(Gf.Quatd(...))) on the float64 quaternion.
    The rotation and the world AABB of a body are reused while its float32 position and quaternion rows are bitwise
    unchanged since the frame they were computed for (a parked pool body never moves). The reused lists are copied, so
    no list object is shared between frames."""

    def __init__(self, item_ids, body_paths, corners, offset, zone_ids, mechanism_keys, contact_names, rotation):
        self.item_ids = list(item_ids); self.body_paths = list(body_paths); self.corners = corners; self.offset = offset
        self.zone_ids = list(zone_ids); self.mechanism_keys = list(mechanism_keys); self.contact_names = list(contact_names)
        self.friction_names = self.zone_ids + self.mechanism_keys + self.contact_names
        self.rotation = rotation
        self._pose = [None] * len(self.item_ids); self._aabb = [None] * len(self.item_ids)
        self.reused = 0; self.computed = 0

    def build(self, positions, quats, vel, contacts, friction):
        nzone, nmech = len(self.zone_ids), len(self.mechanism_keys)
        cmask = nonzero_rows(contacts); fmask = nonzero_rows(friction); offset = self.offset
        items = {}
        for i, item in enumerate(self.item_ids):
            q = quats[i].astype(float); p = positions[i].astype(float)
            key = positions[i].tobytes() + quats[i].tobytes()
            if key == self._pose[i]:
                lo_w, hi_w, lo_c, hi_c = self._aabb[i]; self.reused += 1
            else:
                rotation = self.rotation(q)
                points = self.corners @ rotation + p
                lo, hi = points.min(axis=0), points.max(axis=0)
                lo_w, hi_w, lo_c, hi_c = lo.tolist(), hi.tolist(), (lo - offset).tolist(), (hi - offset).tolist()
                self._pose[i] = key; self._aabb[i] = (lo_w, hi_w, lo_c, hi_c); self.computed += 1
            row = contacts[i]; frow = friction[i]
            items[item] = {'body_path': self.body_paths[i], 'position_world_m': p.tolist(), 'orientation_wxyz': q.tolist(),
                'velocity': vel[i].astype(float).tolist(), 'aabb_min_world_m': list(lo_w), 'aabb_max_world_m': list(hi_w),
                'aabb_min_cell_m': list(lo_c), 'aabb_max_cell_m': list(hi_c),
                'position_cell_m': (p - offset).tolist(),
                'support_forces_N': _filtered(row, cmask[i, :nzone], self.zone_ids, 0, 1e-8, {}),
                'mechanism_contact_forces_N': _filtered(row, cmask[i, nzone:nzone + nmech], self.mechanism_keys, nzone, 1e-8, {}),
                'handling_contact_forces_N': _filtered(row, cmask[i, nzone + nmech:nzone + nmech + len(self.contact_names)],
                                                       self.contact_names, nzone + nmech, 1e-8, {}),
                'friction_forces_N': _filtered(frow, fmask[i, :len(self.friction_names)], self.friction_names, 0, 1e-8, {})}
        return items


def lid_sensor_contacts(ln, ff, counts, starts, lid_ids, filter_names, on_contact):
    """The grip-load lid-sensor loop. Visits, in row-major order, only cells with a nonzero patch count or a nonzero
    normal row; any other cell has total exactly zero (norm 0) and never passed the `> 1e-8` test. For every other
    cell the old code runs: friction sum, total, norm test, and on_contact(lid_id, name, normal, friction, total)."""
    n, m = len(lid_ids), len(filter_names)
    lfr = np.zeros_like(ln)
    visit = (counts[:n, :m] != 0) | nonzero_rows(ln[:n, :m])
    for i, j in zip(*np.nonzero(visit)):
        c0 = int(counts[i, j])
        if c0: lfr[i, j] = ff[int(starts[i, j]):int(starts[i, j]) + c0].sum(axis=0)
        total = ln[i, j] + lfr[i, j]
        if np.linalg.norm(total) > 1e-8:
            on_contact(lid_ids[i], filter_names[j], ln[i, j], lfr[i, j], total)
    return lfr


def state_rows(p, q, v, w, ids):
    """CapperScene.states(): one float conversion per array, then indexing. p[i].astype(float).tolist() and
    p.astype(float).tolist()[i] are the same Python floats."""
    P = p.astype(float).tolist(); Q = q.astype(float).tolist(); V = v.astype(float).tolist(); W = w.astype(float).tolist()
    return {uid: {'p': P[i], 'q': Q[i], 'v': V[i], 'w': W[i]} for i, uid in enumerate(ids)}


PAIR_MARGIN_M = 1e-6


def candidate_bodies(lid_positions, body_positions, limit=.2, margin=PAIR_MARGIN_M):
    """For each lid, the ascending body indices whose batched distance is not certainly above limit + margin. The
    caller keeps the exact per-pair test on these; a NaN distance stays a candidate, as the old test did not skip it."""
    L = np.asarray(lid_positions, float).reshape(-1, 3); B = np.asarray(body_positions, float).reshape(-1, 3)
    if not len(L) or not len(B):
        return [np.zeros(0, int) for _ in range(len(L))]
    d = np.sqrt(((L[:, None, :] - B[None, :, :]) ** 2).sum(axis=2))
    keep = ~(d > limit + margin)
    return [np.flatnonzero(keep[i]) for i in range(len(L))]


def capper_lid_loop(cap, frame, dt, bodies, lids, mech, contact, friction, seat_geometry, rotation, bounds_cache):
    """The lid loop of CapperScene.read(): pair geometry and retainer law, lid source departure and nest receipt.

    Same calls in the same order as the replaced loop. Differences, each without effect on any value: pairs certainly
    beyond 0.2 m are not visited (candidate_bodies; the exact test is kept for every visited pair), a lid's corner
    points are reused while its pose bits are unchanged (bounds_cache), and contact + friction is formed once."""
    geometries = {}
    cf = contact + friction
    candidates = candidate_bodies([lids[lid]['p'] for lid in cap.lid_ids], [bodies[b]['p'] for b in cap.body_ids])
    sx, sy, sz = cap.package['lid_size_m']
    for i, lid in enumerate(cap.lid_ids):
        for j in candidates[i]:
            body = cap.body_ids[j]
            if np.linalg.norm(np.array(lids[lid]['p']) - np.array(bodies[body]['p'])) > .2: continue
            geom = seat_geometry(bodies[body], lids[lid], cap.package, cap.plan); geometries[body + ':' + lid] = geom
            force = float(np.dot(contact[i, j], rotation(bodies[body]['q'])[2])); speed = float(np.linalg.norm(np.array(lids[lid]['v']) - bodies[body]['v']))
            geom.update(compression_N=force, relative_speed_m_s=speed)
            cap.law.observe(frame, dt, body, lid, geom['seated'], force, speed, lambda b, l: cap.create_fastener(b, l, bodies[b], lids[l]))
        lp = lids[lid]['p']

        def corners(lp=lp, q=lids[lid]['q']):
            r = rotation(q)
            return [(np.array([a * sx / 2, b * sy / 2, c * sz / 2]) @ r + lp).tolist() for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]
        bounds = bounds_cache.get(lid, lp, lids[lid]['q'], corners)
        source_s = [cap.sign * (v[1] - cap.y) for v in bounds]; max_z = max(v[2] for v in bounds)
        if min(source_s) < cap.plan['source_inner_s_m'] and lid not in cap._departed:
            cap._departed.add(lid); cap._dry_events.append({'event': 'lid_source_boundary_departure', 'frame': frame, 'lid_id': lid, 'p': lp, 'q': lids[lid]['q']})
        ps = cap.sign * (mech['ShuttleZ']['p'][1] - cap.y) - .005
        released = ps - max(source_s) > .005 or mech['ShuttleZ']['p'][2] - .0025 > max_z + .005
        supported = float(cf[i, :, 2].sum()) > .25 * cap.package['lid_tare_kg'] * 9.81
        if (lid in cap._departed and lid not in cap._arrived and max(source_s) < cap.plan['source_inner_s_m']
                and abs(cap.sign * (lp[1] - cap.y)) < .003 and abs(lp[0] - cap.x) < .003 and released and supported):
            cap._arrived.add(lid); cap._dry_events.append({'event': 'lid_nest_supported_receipt', 'frame': frame, 'lid_id': lid, 'p': lp, 'q': lids[lid]['q'],
                                                           'support_N': float(cf[i, :, 2].sum()), 'released_from_pusher': True})
    return geometries


class LidBoundsCache:
    """Reuses a lid's eight corner points while its p and q lists are bitwise equal to those they were computed for
    (compared as float64 bytes, so -0.0 and 0.0 differ); the same code on the same bits gives the same corners."""

    def __init__(self):
        self._key = {}; self._bounds = {}; self.reused = 0; self.computed = 0

    def get(self, lid, p, q, compute):
        key = np.array(list(p) + list(q), float).tobytes()
        if self._key.get(lid) == key:
            self.reused += 1
            return self._bounds[lid]
        bounds = compute(); self._key[lid] = key; self._bounds[lid] = bounds; self.computed += 1
        return bounds
