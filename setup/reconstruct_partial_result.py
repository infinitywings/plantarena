"""Reconstruct result_partial.json offline for a run that faulted before process change B (M1e-a, 7 December 2026).

Declared before it ran in docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md section 5. The stored attempt folder is read
only. The output folder mirrors it file by file (real directories, hard links; copies only where a link is impossible)
and adds the reconstructed result_partial.json. Every field names its source under recomputed_fields; the fields the
driver held only in memory are listed under unavailable_fields and are never invented.

    python setup/reconstruct_partial_result.py <attempt folder> --output outputs/s1_m1ea_20261207_process/complete_v1_partial
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow.partial_result import SCHEMA, NAME  # noqa: E402

UNAVAILABLE = {
    'maximum_mass_mirror_pose_change_m': 'driver memory only (mass mirror pose change maximum)',
    'mass_updates': 'driver memory only (mass update counter)',
    'maximum_robot_fixture_contact_N': 'driver memory only (running maximum)',
    'maximum_tool_lid_contact_N': 'driver memory only (running maximum)',
    'lid_floor_contacts': 'driver memory only',
    'grip_hold_lock_events': 'driver memory only (robot.tool.lock_events)',
    'physical_items': 'driver memory only (PhysicalCustody.items)',
    'full_stability_s': 'driver memory only (full_since)',
    'factory_ingress_ids': 'driver memory only',
    'robot': 'driver memory only (robot.current)',
    'original_assembly_seated_and_retained': 'driver memory only',
    'actual_robot_handling_observed': 'not in the declared source table (physical_transfers.json is not a declared source)',
    'boundary_supply_entries': 'driver memory only',
    'boundary_supply_pending': 'driver memory only',
    'boundary_supply_bodies': 'driver memory only',
    'boundary_supply_lids': 'driver memory only',
    'boundary_supply_lids_parked': 'driver memory only',
    'surface_rest_switches': 'driver memory only',
    'boundary_first_dock_full_tick': 'driver memory only; not in the declared source table',
    'fillers.completed.reported_load_kg': 'driver memory only (filtered load at completion)',
}


def load(path):
    return json.loads(Path(path).read_text())


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def mirror(src, dst):
    """Real directories, hard-linked files; returns (linked, copied)."""
    linked = copied = 0
    for folder, dirs, files in os.walk(src):
        rel = Path(folder).relative_to(src)
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for name in files:
            if rel == Path('.') and name in ('result.json', NAME):  # nested native_line/result.json is the line gate's
                raise ValueError('source folder already has ' + name)
            try:
                os.link(Path(folder) / name, dst / rel / name)
                linked += 1
            except OSError:
                shutil.copy2(Path(folder) / name, dst / rel / name)
                copied += 1
    return linked, copied


def trace_scan(path):
    """Row count, last row, and the first sample of the final run of component_endpoint true (informational)."""
    rows, last, since = 0, None, None
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            rows += 1
            last = line
            if '"component_endpoint": true' in line:
                if since is None:
                    since = line
            elif '"component_endpoint": false' in line:
                since = None
            else:
                raise ValueError('trace row %d has no component_endpoint' % rows)
    return rows, json.loads(last), None if since is None else json.loads(since)['sim_s']


def replay_retainers(events):
    records = {}
    for lane, rows in events.items():
        out = records.setdefault(lane, {})
        for e in rows:
            if e['event'] == 'physical_retention_engaged':
                out[e['lid_id']] = {'body_id': e['body_id'], 'joint_path': e['joint_path'], 'formed_frame': e['frame'], 'broken': False}
            elif e['event'] == 'native_joint_break':
                out[e['lid_id']].update(broken=True, broken_frame=e['frame'])
    return records


def fillers_from_events(events):
    out = {}
    for lane, rows in events.items():
        states = [e for e in rows if e.get('event') == 'state']
        out[lane] = {'state': states[-1]['to'] if states else 'IDLE',
                     'completed': {e['item_id']: {'tick': e['tick'], 'reported_load_kg': None} for e in states if e['to'] == 'DONE'}}
    return out


def reconstruct(attempt, series):
    a = Path(attempt)
    m = load(a / 'manifest.json')
    failure = load(a / 'failure.json')
    summary = load(a / 'dry_plc_summary.json')
    progress = load(a / 'progress.json')
    args = load(series)['cycle_args'] if series else []
    dt = m['plan']['physics_dt_s']
    divergence = json.loads(summary['divergence'])
    frame = divergence['frame']
    sim_s = frame * dt
    tick = round(sim_s * 600)
    if failure['error'].find(summary['divergence']) < 0:
        raise ValueError('dry_plc_summary.json divergence is not the failure.json error')
    rows, last, since_s = trace_scan(a / 'trace.jsonl.gz')
    trace_s = last['sim_s']
    src_trace = 'trace.jsonl.gz last row (tick %d, %.4f s, %d frames before the fault)' % (last['tick'], trace_s, frame - round(trace_s / dt))
    handling = load(a / 'handling_control_checkpoint.json')
    q502 = load(a / 'q502_control_checkpoint.json')
    history = load(a / 'inspection_history.json')
    caps = load(a / 'capper_controller_events.json')
    retainers = replay_retainers(load(a / 'retainer_events.json'))
    values, sources = {}, {}

    def put(name, value, source):
        values[name] = value
        sources[name] = source

    put('final_sim_s', sim_s, 'dry_plc_summary.json divergence frame x physics_dt_s (the fault frame)')
    put('samples', rows, 'trace.jsonl.gz row count')
    put('first_cap_s', progress['first_cap_s'], 'progress.json (%.1f s); set once' % progress['sim_s'])
    put('body_count', len(last['body_masses_kg']), src_trace + ': len(body_masses_kg)')
    put('falls', progress['falls'], 'progress.json; the driver stops on the first fall, so empty before the fault')
    put('overlaps', progress['overlaps'], 'progress.json; the driver stops on the first overlap, so empty before the fault')
    put('actual_body_masses_kg', last['body_masses_kg'], src_trace)
    put('component_endpoint', last['component_endpoint'], src_trace)
    put('first_pick_s', progress['first_pick_s'], 'progress.json (%.1f s); set once' % progress['sim_s'])
    put('capper_claims', last['capper_claims'], src_trace)
    put('capper_states', {L: v[-1]['to'] for L, v in caps.items() if v}, 'capper_controller_events.json last transition (written at the fault)')
    put('physical_retainers', retainers, 'retainer_events.json replay (written at the fault)')
    put('weigh_claims', last['weigh_claims'], src_trace)
    put('pick_proofs', last['pick_proofs'], src_trace)
    put('lid_ids', {L: list(v['lids']) for L, v in last['capper'].items()}, src_trace + ': capper[lane].lids order')
    put('actual_lid_masses_kg', last['actual_lid_masses_kg'], src_trace)
    put('controller', load(a / 'controller_checkpoint.json'), 'controller_checkpoint.json (written at the fault)')
    put('scope', m['plan']['scope'], 'manifest plan.scope')
    put('wet', last['wet'], src_trace)
    put('handling', handling, 'handling_control_checkpoint.json (written at the fault)')
    for k in ('actual_ROS2_control', 'actual_PLC_cell_control', 'actual_PLC_dry_control', 'actual_PLC_wet_control', 'actual_PLC_dose_coupling'):
        put(k, m[k], 'manifest')
    put('Q502_inspection_performed', bool(q502.get('verdict') is not None or any(v['summary']['verdict'] is not None for v in history.values())),
        'q502_control_checkpoint.json and inspection_history.json')
    put('q502_proof', q502, 'q502_control_checkpoint.json (written at the fault)')
    put('unloaded_robot_path_preflight', '--robot-path-preflight' in args, 'series.json cycle_args')
    put('outbound', load(a / 'outbound_control_checkpoint.json'), 'outbound_control_checkpoint.json (written at the fault)')
    put('supported_exports', last['supported_exports'], src_trace)
    put('inspection_history', history, 'inspection_history.json (written at the fault)')
    put('inspection_records', {**{u: v['summary'] for u, v in history.items()}, **({q502['item_id']: q502} if q502.get('item_id') else {})},
        'inspection_history.json and q502_control_checkpoint.json')
    put('actual_supported_export_observed', bool(last['supported_exports']), src_trace)
    put('whole_testbed_qualified', False, 'constant')
    put('boundary_sink', m['outbound_plan'].get('boundary_collection') is not None, 'manifest outbound_plan.boundary_collection')
    put('boundary_removals', load(a / 'boundary_removals.json'), 'boundary_removals.json (written as removals happen)')
    hold = args[args.index('--boundary-backpressure-hold-s') + 1] if '--boundary-backpressure-hold-s' in args else None
    put('boundary_backpressure_hold_s', None if hold is None else float(hold), 'series.json cycle_args (argument default when absent)')
    put('contents', last['contents'], src_trace)
    put('fillers', fillers_from_events(load(a / 'filler_events.json')), 'filler_events.json state transitions (written at the fault); reported_load_kg unavailable')
    put('maximum_balance_kg_kg_J', progress['maximum_balance_kg_kg_J'], 'progress.json (%.1f s); a running maximum to that sample' % progress['sim_s'])
    if m.get('surface_rest_off'):
        put('surface_rest_off', True, 'manifest')
    if m.get('boundary_supply'):
        put('boundary_supply', True, 'manifest')
    if m.get('scrap_tray_exchange'):
        exchanges = load(a / 'scrap_tray_exchanges.json') if (a / 'scrap_tray_exchanges.json').exists() else []
        put('scrap_tray_exchange', True, 'manifest')
        put('scrap_tray_exchanges', exchanges, 'scrap_tray_exchanges.json, written at every exchange; absent means none')
    if m.get('grip_load_instruments'):
        put('grip_load_instruments', True, 'manifest')
    if m.get('ros2_arm_velocity_feedforward'):
        put('ros2_arm_velocity_feedforward', True, 'manifest')
    if m.get('grip_hold_lock'):
        put('grip_hold_lock', True, 'manifest')
    if m.get('drop_recovery'):
        raise ValueError('drop-recovery runs are not covered by this declared reconstruction')
    unavailable = {k: v for k, v in UNAVAILABLE.items()}
    for k in ('surface_rest_switches',) if not m.get('surface_rest_off') else ():
        unavailable.pop(k)
    if not m.get('boundary_supply'):
        for k in [k for k in unavailable if k.startswith('boundary_supply_')]:
            unavailable.pop(k)
    if not (m.get('grip_load_instruments') or m.get('drop_recovery')):
        unavailable.pop('maximum_tool_lid_contact_N');unavailable.pop('lid_floor_contacts')
    if not m.get('grip_hold_lock'):
        unavailable.pop('grip_hold_lock_events')
    partial = {**{k: failure[k] for k in ('case', 'development_unadmitted') if k in failure}, **values,
               'complete': False, 'partial_result_schema': SCHEMA,
               'fault': {'error': failure['error'], 'type': failure['error'].split('(', 1)[0], 'frame': frame, 'tick': tick, 'sim_s': sim_s,
                         'failure_file': 'failure.json', 'traceback_file': 'failure_traceback.txt'},
               'last_frame': frame, 'last_sim_s': sim_s, 'component_expectation_met': False, 'whole_testbed_qualified': False,
               'unavailable_fields': unavailable, 'recomputed_fields': sources,
               'reconstruction': {'tool': 'setup/reconstruct_partial_result.py', 'tool_sha256': sha(__file__),
                                  'declared_in': 'docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md section 5',
                                  'inputs_sha256': {n: sha(a / n) for n in ('manifest.json', 'failure.json', 'dry_plc_summary.json', 'progress.json',
                                                                            'handling_control_checkpoint.json', 'q502_control_checkpoint.json',
                                                                            'outbound_control_checkpoint.json', 'controller_checkpoint.json',
                                                                            'inspection_history.json', 'boundary_removals.json', 'retainer_events.json',
                                                                            'capper_controller_events.json', 'filler_events.json')},
                                  'last_trace_sample': {'tick': last['tick'], 'sim_s': trace_s},
                                  'component_endpoint_true_since_sample_s': since_s,
                                  'retainer_replay_equals_trace_retainers': {L: retainers.get(L) == v.get('retainers') for L, v in last['capper'].items()},
                                  'note': 'Sampled fields are taken 6 frames before the fault; a change in those frames is not claimed either way. '
                                          'Fields recomputed from a stream that a reader also reads make that reader check non-independent.'}}
    return partial


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('attempt', type=Path)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--series', type=Path, help='series.json (default: the attempt folder\'s parent)')
    a = p.parse_args()
    attempt = a.attempt.resolve()
    out = a.output.resolve()
    if not out.is_relative_to(ROOT / 'outputs'):
        raise SystemExit('output must be under this worktree\'s outputs/')
    if out.exists():
        raise SystemExit('output exists; a reconstruction goes into a fresh folder')
    if (attempt / 'result.json').exists() or (attempt / NAME).exists():
        raise SystemExit('the attempt already has a result file')
    series = a.series or attempt.parent / 'series.json'
    partial = reconstruct(attempt, series if series.exists() else None)
    linked, copied = mirror(attempt, out)
    (out / NAME).write_text(json.dumps(partial, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps({'output': str(out), 'linked': linked, 'copied': copied, 'fault': partial['fault'],
                      'unavailable': sorted(partial['unavailable_fields']),
                      'reconstruction': {k: v for k, v in partial['reconstruction'].items() if k != 'inputs_sha256'}}, indent=2))


if __name__ == '__main__':
    main()
