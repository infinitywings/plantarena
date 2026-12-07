"""Independent reader for plan S0-1N (docs/scenarios/S0_1_BOUNDARY_SINK_20261201_EN.md): the native boundary sink and
the dock back-pressure of a native robot cycle run.

Reads only the run folder: result.json, manifest.json, physical_transfers.json, physical_events.json,
outbound_control_events.json, outbound_message_events.json, boundary_removals.json, outbound_physics_witnesses.jsonl.gz
and trace.jsonl.gz. Zone occupancy is judged from body geometry against the declared dock topology, not from the
controller.

    python setup/audit_boundary_sink.py <run folder> --output <readback.json>
"""
import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path

from sim.materialflow.receiving import topology
from setup.run_result import RunRefused, refused, load_run_result, finish, PARTIAL_NAME  # M1e-a process change B

MIN_PER_ROUTE = 6
SUPPORT_FRACTION = .8
HOLD_S = 60.
FIRST_CHECKED_ZONE = 3  # the export receiver; through the last zone (index 7)
# S0-2N declared reader scope (docs/scenarios/S0_2_FILLED_GRIP_20261203_EN.md): six orders with one drop and no
# back-pressure hold; the S0-1N count and hold checks do not apply, every other check does.
S0_1N_ONLY = ('six_per_route', 'collection_paused_before_any_request', 'dock_full_refusal_while_paused_with_four_bodies_stored',
              'refused_body_later_reserved_and_exported_on_its_route', 'collection_resumed_after_declared_hold')


def load(path):
    return json.loads(path.read_text())


def stream(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            yield json.loads(line)


def inside(row, z):
    lo, hi = row['aabb_min_world_m'], row['aabb_max_world_m']
    return (lo[0] >= z.y - z.width / 2 and hi[0] <= z.y + z.width / 2 and lo[1] > -z.inlet_x and hi[1] < -z.outlet_x
            and abs(lo[2] - z.deck_z) < .005)


def audit(folder, scope='s01n'):
    if scope not in ('s01n', 's02n'):
        raise ValueError('Unknown reader scope')
    (result, partial), manifest = load_run_result(folder), load(folder / 'manifest.json')
    plan = manifest['outbound_plan']
    collection = plan.get('boundary_collection')
    if collection is None:
        raise ValueError('Not a boundary-collection run')
    zones, paths = topology(plan)
    zones = {z.id: z for z in zones}
    storage = {r: p[-plan['external_storage_slots_per_route']:] for r, p in paths.items()}
    terminal = {r: p[-1] for r, p in paths.items()}
    rest_ticks = round(collection['rest_s'] * 600)
    transfers = load(folder / 'physical_transfers.json')
    events = load(folder / 'outbound_control_events.json')
    messages = load(folder / 'outbound_message_events.json')
    removals = load(folder / 'boundary_removals.json')
    custody = load(folder / 'physical_events.json')
    shipped = result['outbound']['boundary_collection']['shipped']
    exported = result['supported_exports']
    checks, report = {}, {}

    # 1. Completion and six per route.
    per_route = {r: sorted(s['item_id'] for s in shipped if s['route'] == r) for r in paths}
    checks['run_completed_without_fault'] = bool(result.get('component_expectation_met')) and not result.get('failure_reason')
    checks['six_per_route'] = all(len(v) >= MIN_PER_ROUTE for v in per_route.values())
    checks['every_export_shipped_and_every_shipment_exported'] = set(exported) == {s['item_id'] for s in shipped}
    if partial is not None:  # M1e-a process change B: over the span every shipment was exported; the equality is an endpoint criterion
        checks['every_export_shipped_by_end'] = checks['every_export_shipped_and_every_shipment_exported']
        checks['every_export_shipped_and_every_shipment_exported'] = {s['item_id'] for s in shipped} <= set(exported)
        report['exported_not_shipped_at_fault'] = sorted(set(exported) - {s['item_id'] for s in shipped})
    report['shipped_per_route'] = per_route

    # 2. Support on every zone transit from the export receiver to the last zone.
    transits = {}
    for uid in {s['item_id'] for s in shipped}:
        route = next(s['route'] for s in shipped if s['item_id'] == uid)
        for zid in paths[route][FIRST_CHECKED_ZONE:]:
            tx = [t for t in transfers.values() if t['item_id'] == uid and t['receiver'] == zid and t['received_tick'] is not None]
            ok = len(tx) == 1
            if ok:
                m = tx[0]['arrival_witness'].get('metrics', {})
                ok = (tx[0]['arrival_witness']['checks'].get('supported') is True
                      and m.get('receiving_support_N', 0.) >= SUPPORT_FRACTION * m.get('actual_body_weight_N', math.inf))
            transits[f'{uid}:{zid}'] = ok
    checks['supported_receipt_on_every_zone_transit'] = bool(transits) and all(transits.values())
    report['failed_transits'] = [k for k, v in transits.items() if not v]

    # 3. No removal before the last zone.
    exits = [e for e in custody if e['event'] == 'boundary_exit']
    removal_ok = {}
    for s in shipped:
        uid = s['item_id']
        r = removals.get(uid)
        req = (r or {}).get('request', {})
        removal_ok[uid] = bool(
            r and r['zone'] == terminal[s['route']] and r['custody_owner_before'] == r['zone'] and r['fully_inside'] is True
            and r['receiving_support_N'] >= SUPPORT_FRACTION * r['actual_body_weight_N']
            and req.get('requested_tick', 0) - req.get('rest_start_tick', math.inf) >= rest_ticks
            and [e['zone'] for e in exits if e['item_id'] == uid] == [r['zone']] and r['simulation_disabled'] is True)
    checks['removal_only_from_last_zone_after_rest'] = bool(removal_ok) and all(removal_ok.values()) and len(exits) == len(removals)
    checks['no_exit_from_other_zones'] = all(e['zone'] in terminal.values() for e in exits)
    report['failed_removals'] = [k for k, v in removal_ok.items() if not v]

    # 4/5. Shipped after physical absence; back-pressure under paused collection.
    # S0-1N v5 reader revision: two routes can ship at the same scan (acceptance_v4b: B000 and A000 at tick 923430); a
    # tick -> one-item map dropped B000's absence record. Map each tick to every item shipped at it.
    ship_ticks = {}
    for s in shipped:
        ship_ticks.setdefault(s['shipped_tick'], []).append(s['item_id'])
    paused = [e['tick'] for e in events if e['operation'] == 'boundary_collection_paused']
    resumed = [e['tick'] for e in events if e['operation'] == 'boundary_collection_resumed']
    requests = [e['tick'] for e in events if e['operation'] == 'boundary_collection_requested']
    refusals = [e for e in events if e['operation'] == 'dock_full_refusal']
    accepted = [(ev['tick'], ev['request']['payload']['route'], ev['request']['payload']['item_id']) for ev in messages
                if ev['request']['operation'] == 'reserve_original_body' and ev['reply'].get('accepted') is True]
    wanted = set(ship_ticks) | {e['tick'] for e in refusals} | {t for t, _, _ in accepted}
    seen, absent, full_at = set(), {}, {}
    for rec in stream(folder / 'outbound_physics_witnesses.jsonl.gz'):
        t = rec['tick']
        if t not in wanted or t in seen:
            continue
        seen.add(t)
        if t in ship_ticks:
            for uid in ship_ticks[t]:
                absent[uid] = not any(uid in img['present'] for img in rec['images'].values())
        full_at[t] = {r: all(any(inside(row, zones[z]) for row in rec['items'].values()) for z in storage[r]) for r in paths}
    checks['shipped_only_after_physical_absence'] = (all(absent.get(s['item_id']) is True for s in shipped)
        and all(s['shipped_tick'] > removals[s['item_id']]['tick'] for s in shipped if s['item_id'] in removals))
    while_paused = [e for e in refusals if paused and paused[0] <= e['tick'] and (not resumed or e['tick'] < resumed[0])]
    refused_ok = [e for e in while_paused if full_at.get(e['tick'], {}).get(e['route']) is True]
    later = {e['item_id']: any(uid == e['item_id'] and route == e['route'] and t > e['tick'] for t, route, uid in accepted)
             for e in refused_ok}
    checks['collection_paused_before_any_request'] = bool(paused) and paused[0] == 0 and (not requests or requests[0] > paused[0])
    checks['dock_full_refusal_while_paused_with_four_bodies_stored'] = bool(refused_ok)
    checks['refused_body_later_reserved_and_exported_on_its_route'] = bool(later) and all(later.values()) and all(
        uid in exported and exported[uid]['route'] == next(e['route'] for e in refused_ok if e['item_id'] == uid) for uid in later)
    checks['no_reservation_accepted_while_dock_full'] = all(full_at.get(t, {}).get(route) is False for t, route, _ in accepted)
    checks['collection_resumed_after_declared_hold'] = bool(resumed and refusals) and resumed[0] - refusals[0]['tick'] >= round(HOLD_S * 600)
    report['back_pressure'] = {'paused_tick': paused[:1], 'resumed_tick': resumed[:1], 'refusals': len(refusals),
                               'refusals_while_paused_with_full_dock': len(refused_ok),
                               'hold_s': (resumed[0] - refusals[0]['tick']) / 600 if resumed and refusals else None}

    # 6. Removed bodies stay at their parking slot with no contact.
    stay = {uid: True for uid in removals}
    for rec in stream(folder / 'trace.jsonl.gz'):
        for uid, r in removals.items():
            if rec['tick'] <= r['tick'] or not stay[uid]:
                continue
            row = rec['items'][uid]
            stay[uid] = (math.dist(row['position_world_m'], r['position_after_m']) < 1e-6
                         and row['position_world_m'][1] > r['dock_end_y_m']
                         and not row['support_forces_N'] and not row['mechanism_contact_forces_N'] and not row['handling_contact_forces_N'])
    checks['removed_bodies_parked_beyond_dock_without_contact'] = bool(stay) and all(stay.values())
    report['bodies_moving_after_removal'] = [k for k, v in stay.items() if not v]

    checks = {k: bool(v) for k, v in checks.items()}
    if scope == 's02n':
        report['not_applicable_in_scope'] = {k: checks.pop(k) for k in S0_1N_ONLY}
        report['scope'] = 's02n'
    return finish({'passed': all(checks.values()), 'checks': checks, **report,
            'removals': len(removals), 'shipped': len(shipped), 'final_sim_s': result.get('final_sim_s'),
            'inputs_sha256': {n: hashlib.sha256((folder / n).read_bytes()).hexdigest() for n in
                              ('result.json' if partial is None else PARTIAL_NAME, 'manifest.json', 'physical_transfers.json', 'boundary_removals.json')},
            'reader_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'whole_testbed_qualified': False},
        partial, endpoint=('run_completed_without_fault', 'every_export_shipped_by_end'))


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('folder', type=Path)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--scope', choices=('s01n', 's02n'), default='s01n', help='s02n: S0-2N drop-recovery run without the S0-1N count and hold checks')
    a = p.parse_args()
    try:
        out = audit(a.folder, a.scope)
    except RunRefused as exc:
        out = refused(exc)
    except Exception as exc:
        out = {'passed': False, 'error': repr(exc), 'whole_testbed_qualified': False}
    a.output.write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps({k: v for k, v in out.items() if k not in ('inputs_sha256',)}, indent=2))
    raise SystemExit(0 if out['passed'] else 1)


if __name__ == '__main__':
    main()
