"""Gate C deliverables from one coupled-cycle attempt folder (docs/PLAN_NEXT_STEPS_20261109_EN.md, gate C design).

Writes, into --output:
1. causal_trace.jsonl.gz — one causal trace on the common clock. Every record of every control and plant source of the
   run, merged in the cycle's order: per Isaac frame, the physics state (macro samples), block K, block C, the robot job
   reply, the wet PLC transaction, the native transaction, the plant row, block S. Each record carries its layer, source,
   source sequence, a common time (s after the join, frame = 120 Hz) and its causal parents (ids that precede it).
2. signal_map.json and layer_map.json (+ .md) — every signal crossing a process or layer boundary, from the frozen
   contracts: the dry register map (sim/materialflow/dry_io.py), the wet register map (sim/materialflow/wet_plc.py), the
   native I/O contract (sim/materialflow/line_channels.py), the robot job and ROS2 topics, and the Isaac actuation
   points; each with producer, consumer, layers, transport, register and period.
3. witnesses.json — command-to-physical-response witnesses: every change of an actuator command paired with the first
   recorded physical response, with its latency and the declared bound (WITNESS_BOUNDS).
The gate-C reader (setup/audit_gate_c.py) checks these against the raw records independently.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow import dry_io, wet_plc  # noqa: E402
from sim.materialflow.line_channels import thermal_line_spec  # noqa: E402
from setup.run_result import RunRefused, load_run_result  # noqa: E402  M1e-a process change B

FRAME_HZ = 120
MACRO = 12
ORDER = {'physics': 0, 'dry:K': 1, 'dry:C': 2, 'job': 3, 'goal': 3.5, 'wet': 4, 'native': 5, 'plant': 6, 'dry:S': 7}
SAMPLE_S = 0.1  # macro sample interval of the cycle trace
LAYERS = {
    'L0_physics': 'Isaac PhysX bodies, belts, mechanisms, UR10; OpenModelica wet plant',
    'L1_instruments_actuators': 'Isaac instrument images (zones, stations, robot encoders), drives and joint targets; '
                                'the plant\'s measured channels and latched commands',
    'L2_io_transport': 'Modbus/TCP 15205 (dry) and 15206 (wet) through the WSL stdio relay; OPC UA (native owner); '
                       'ROS2 over Zenoh 7472; the JSON-lines native-line bridge',
    'L3_control': 'IEC 61131-3 PlantControl on OpenPLC v4: dry blocks K/C/S, the robot cell, the wet line(s), DoseGrant',
    'L4_supervision': 'Robot job server (goal catalogue), ros2_control ControllerManager / JointTrajectoryController',
    'L5_orchestration': 'Cycle driver (tick-locked clock, 1/120 s frames, 0.1 s macro), wrapper, owners',
}
# Declared witnesses: the FIRST physical response to each command change (a measurable change toward the new command), with
# its latency bound in seconds after the command reaches the plant. Settling is reported, not judged. Calibrated on c2_v1
# (development, outputs/plant_gc_20261118/dev_evidence_c2v1) before the gate run.
WITNESS_BOUNDS = {
    'belt_speed': (0.2, 'the drive speed moves >= 1e-6 m/s from its value at the command toward the new target (0.1 s samples); '
                        'the time to reach the target is reported, or "superseded" if the command changes first'),
    'filler_mechanism': (0.3, 'the jaw or nozzle position moves >= 1 mm toward its new goal'),
    'dosing_head': (0.3, 'open: nozzle flow > 1e-6 kg/s with rising outlet mass; close: nozzle flow falls >= 1 % below its '
                         'value at the command (drain to < 1e-6 kg/s reported)'),
    'wet_valve': (1.0, 'the native receipt is consumed within one 0.1 s tick, then the routed flow channel moves toward the '
                       'command: opening, |flow| > 1e-6 kg/s; closing, |flow| < 99 % of its value at the command (settling '
                       'below 1 % reported); thermal/pump commands without a routed flow are receipt-only'),
    'robot_goal': (0.5, 'the controller target leaves the hold position within +- 1 frame of the job start frame, and the '
                        'measured joints move >= 1e-5 rad (0.1 s samples); a goal commanding < 1e-4 rad in total is '
                        'receipt-only'),
}
FLOW_OF = {'water_inlet': 'waterFeed.massFlow', 'stock_inlet': 'stockFeed.massFlow', 'to_reactor': 'toReactor.massFlow',
           'to_buffer': 'toBuffer.massFlow', 'to_receiver': 'toReceiver.massFlow', 'to_waste': 'toWaste.massFlow',
           'fill_a': 'fillA.massFlow', 'fill_b': 'fillB.massFlow'}
# M1e-a revision 13b: the field holding each witness's command time, on the clock of its record end (macro samples, or
# native seconds for the wet valves)
COMMAND_TIME = {'belt_speed': 'command_s', 'filler_mechanism': 'command_s', 'dosing_head': 'command_s',
                'wet_valve': 'staged_native_s', 'robot_goal': 'command_s'}


def mark_end_of_record(pairs, ends):
    """M1e-a revision 13b: a pair whose command lies closer to the end of its record than its response bound and that has
    no recorded response had no full response window; it is checked for receipt only (end_of_record true). A pair that
    responded keeps being judged on its latency. Returns the number of pairs marked."""
    n = 0
    for kind, rows in pairs.items():
        for x in rows:
            t = x.get(COMMAND_TIME[kind])
            if x.get('receipt_only') or x.get('latency_s') is not None or t is None:
                continue
            if ends[kind] - t < x['bound_s'] - 1e-9:
                x['receipt_only'] = True
                x['end_of_record'] = True
                n += 1
    return n


def iter_records(path):
    from sim.materialflow.s1_delta import records as read_rows
    yield from read_rows(path)


def jl(path):
    return list(iter_records(path))


def response_sample(s):
    sample={k:s[k] for k in ('tick','sim_s','commands_m_s','drive_speed_m_s','joint_goals_m',
                             'mechanism_positions_m','feed_commands_next')}
    sample['wet']={lane:{k:s['wet'][lane][k] for k in ('nozzleFlow','outletMass')}
                   for lane in s['feed_commands_next']}
    sample['robot']={'joints':s['robot']['joints']}
    return sample


def run_config(case):
    m = json.loads((case / 'manifest.json').read_text())
    nl = m['plan']['native_line']
    lines = nl.get('lines') or [{'program': nl['program'], 'start_s': nl['start_s']}]
    lane_heads = {L: (int(v[0]), v[1]) for L, v in nl['lane_heads'].items()} if nl.get('lane_heads') else {'A': (1, 'A'), 'B': (1, 'B')}
    return m, lines, lane_heads


# ------------------------------------------------------------------------------------------------ 1. causal trace
def causal_trace(case, client_trace, out):
    m, lines, lane_heads = run_config(case)
    n_lines = len(lines)
    join = json.loads((case / 'native_line/join.json').read_text())
    jt = join['join_tick']
    recs = []

    def add(kind, frame, rid, parents, data, seq=None):
        recs.append({'frame': frame, 't_s': round(frame / FRAME_HZ, 6), 'kind': kind, 'layer': LAYER_OF[kind], 'id': rid,
                     'seq': seq, 'parents': [p for p in parents if p], 'data': data})

    samples = iter_records(case / 'trace.jsonl.gz')
    sample_frames = set()
    for s in samples:
        f = s['tick'] // 5
        sample_frames.add(f)
        t = jt + f // MACRO
        # the physics state after this frame's step: actuated by the previous macro's commands, filled from the previous row
        add('physics', f, f'physics:{f}', [f'dry:S:{f - MACRO}' if f > MACRO else None, f'dry:K:{f - 6}', f'dry:C:{f - 6}', f'plant:{t - 1}'],
            {'commands_m_s': s['commands_m_s'], 'drive_speed_m_s': s['drive_speed_m_s'], 'station_commands': s['station_commands'],
             'joint_goals_m': s['joint_goals_m'], 'robot_joints': s['robot']['joints'], 'robot_token': s['robot']['motion_token']})
    dry = iter_records(case / 'dry_plc_trace.jsonl.gz')
    last_c = {}
    for r in dry:
        f, b = r['frame'], r['block']
        rid = f'dry:{b}:{f}'
        add('dry:' + b, f, rid, [f'physics:{f}' if f in sample_frames else None, last_c.get(b)],
            {'tick': r['tick'], 'replayed': r.get('replayed', False), 'decoded': r['decoded']}, seq=r['seq'])
        last_c[b] = rid
    dry_ids = {x['id'] for x in recs if x['kind'].startswith('dry:')}
    jobs = iter_records(client_trace)
    for e in jobs:
        if e.get('event') == 'job_reply':
            f = e['frame']
            job = e['job'] or {}
            add('job', f, f'job:{f}', [f'dry:C:{f}' if f'dry:C:{f}' in dry_ids else None],
                {'kind': job.get('kind'), 'token': job.get('token'), 'start_frame': job.get('start_frame'),
                 'points': len(job.get('points') or [])})
            if job.get('points'):
                add('goal', f, f"goal:{job['token']}", [f'job:{f}'], {'start_frame': job['start_frame'], 'frames': job.get('frames')})
    wet = iter_records(case / 'native_line/wet_plc_trace.jsonl')
    for r in wet:
        t = r['tick']
        f = MACRO * (t - jt + 1)
        req = f'dry:S:{MACRO * (t - jt)}' if t > jt and f'dry:S:{MACRO * (t - jt)}' in dry_ids else None
        add('wet', f, f'wet:{t}', [f'plant:{t}', req], {'qw_head': r['qw'][:1], 'diff': r['diff'], 'req': r.get('req'), 'dose': r.get('dose'),
            'phase': r.get('plc_phases') or [r.get('plc_phase')]}, seq=r['seq'])
    res = json.loads((case / 'native_line/result.json').read_text())
    for tid, tx in res['transactions'].items():
        t = int(tid.rsplit('-', 1)[1])
        f = MACRO * (t - jt + 1)
        add('native', f, f'native:{tx["epoch"]}', [f'wet:{t}'], {'transaction': tid, 'epoch': tx['epoch'], 'status': tx['status'],
            'consumed_at_s': (tx.get('receipt') or {}).get('consumed_at_s'), 'payload': tx['payload']}, seq=tx['epoch'])
    staged = sorted((int(tid.rsplit('-', 1)[1]), tx['epoch']) for tid, tx in res['transactions'].items())
    spec, _ = thermal_line_spec(n_lines, cip=True, filling=True, steady_local=m['plan']['native_line'].get('steady_local', False))
    keep = [c for c in spec['read_channels'] if c.endswith(('measuredReceiverMass', 'transferredMass', 'massFlow'))] + ['time']
    k = 0
    last_epoch = None
    with (case / 'native_line/line_res.csv').open(newline='') as fh:
        for t, row in enumerate(csv.DictReader(fh)):
            while k < len(staged) and staged[k][0] < t:
                last_epoch = staged[k][1]
                k += 1
            f = MACRO * (t - jt)
            add('plant', f, f'plant:{t}', [f'plant:{t - 1}' if t else None, f'native:{last_epoch}' if last_epoch else None],
                {c: float(row[c]) for c in keep if c in row}, seq=t)
    recs.sort(key=lambda x: (x['frame'], ORDER[x['kind']], x['seq'] or 0))
    ids = set()
    dropped = []
    for x in recs:
        late = [p for p in x['parents'] if p not in ids]
        if late:
            dropped.append({'id': x['id'], 'parents_not_earlier': late})
        x['parents'] = [p for p in x['parents'] if p in ids]
        ids.add(x['id'])
    chain = hashlib.sha256()
    with gzip.open(out / 'causal_trace.jsonl.gz', 'wt', encoding='utf-8') as f:
        for x in recs:
            line = json.dumps(x, separators=(',', ':'), default=str)
            chain.update(line.encode())
            f.write(line + '\n')
    counts = {}
    for x in recs:
        counts[x['kind']] = counts.get(x['kind'], 0) + 1
    return {'records': len(recs), 'by_kind': counts, 'sha256_chain': chain.hexdigest(), 'join_tick': jt,
            'parents_not_earlier': len(dropped), 'parents_not_earlier_first': dropped[:10],
            'first_frame': recs[0]['frame'], 'last_frame': recs[-1]['frame']}


LAYER_OF = {'physics': 'L0_physics', 'plant': 'L0_physics', 'dry:K': 'L3_control', 'dry:C': 'L3_control', 'dry:S': 'L3_control',
            'wet': 'L3_control', 'native': 'L2_io_transport', 'job': 'L4_supervision', 'goal': 'L4_supervision'}


# ------------------------------------------------------------------------------------------------ 2. signal and layer maps
def signal_maps(case, out):
    m, lines, lane_heads = run_config(case)
    n_lines = len(lines)
    sig = []
    block_of = lambda n: ('C' if n[0] in 'CO' else 'K' if n[0] == 'K' else 'S' if n[0] in 'SFWP' else 'all')
    for name, kind, count in dry_io.INPUTS:
        sig.append({'signal': f'dry.in.{name}', 'count': count, 'kind': kind, 'block': block_of(name),
                    'producer': 'Isaac cycle driver: instrument/station/cell images (L1)', 'consumer': 'PlantControl dry blocks (L3)',
                    'layers': ['L1_instruments_actuators', 'L3_control'], 'transport': 'Modbus/TCP 15205 via wsl stdio relay (L2)',
                    'period_s': 0.1 if block_of(name) == 'S' else 0.05, 'contract': 'sim/materialflow/dry_io.py INPUTS'})
    for name, kind, count in dry_io.OUTPUTS:
        consumer = ('robot job server via /cps_robot/plc_command (L4)' if name.startswith('Cell')
                    else 'Isaac actuators: belts, filler jaws/nozzle, cappers, outbound (L1)')
        sig.append({'signal': f'dry.out.{name}', 'count': count, 'kind': kind, 'producer': 'PlantControl dry blocks (L3)',
                    'consumer': consumer, 'layers': ['L3_control', 'L1_instruments_actuators'],
                    'transport': 'Modbus/TCP 15205 via wsl stdio relay (L2)', 'contract': 'sim/materialflow/dry_io.py OUTPUTS'})
    sig.append({'signal': 'wet.in.Req,config', 'count': 5, 'producer': 'native line worker', 'consumer': 'PlantControl wet part',
                'layers': ['L5_orchestration', 'L3_control'], 'transport': 'Modbus/TCP 15206', 'register': 'IW600..604',
                'contract': 'sim/materialflow/wet_plc.py input_image'})
    sig.append({'signal': 'wet.in.SimTick,starts', 'count': 3, 'producer': 'native line worker (tick)', 'consumer': 'PlantControl wet part',
                'layers': ['L5_orchestration', 'L3_control'], 'transport': 'Modbus/TCP 15206', 'register': 'IL200..202', 'contract': 'wet_plc.py'})
    for j, name in enumerate(wet_plc.input_names()):
        line = 2 if name.startswith('line[2]') else 1
        sig.append({'signal': f'wet.in.{name}', 'producer': 'OpenModelica plant measured channel (L1) via OPC UA and the worker',
                    'consumer': 'PlantControl wet part (L3)', 'layers': ['L1_instruments_actuators', 'L3_control'],
                    'transport': 'OPC UA (owner) then Modbus/TCP 15206, 2^-40 fixed point', 'register': f'IL{203 + j}',
                    'active': line <= n_lines, 'period_s': 0.1, 'contract': 'wet_plc.py input_names'})
    for j, name in enumerate(wet_plc.GLOBAL_COMMANDS):
        sig.append({'signal': f'wet.out.{name}', 'producer': 'PlantControl wet part (L3)', 'consumer': 'native owner input (L1)',
                    'layers': ['L3_control', 'L1_instruments_actuators'], 'transport': 'Modbus/TCP 15206 then OPC UA transaction',
                    'register': f'QW{408 + j}', 'scale': 'per mille', 'contract': 'wet_plc.py decode'})
    for i in range(1, 3):
        for j, name in enumerate(wet_plc.LINE_COMMANDS):
            head = name in ('fill_a', 'fill_b')
            mapped = [L for L, (n, H) in lane_heads.items() if n == i and name == f'fill_{H.lower()}']
            sig.append({'signal': f'wet.out.line{i}_{name}', 'producer': ('PlantControl DoseGrant (L3)' if mapped else 'PlantControl wet part (L3)'),
                        'consumer': 'native owner input (L1)', 'layers': ['L3_control', 'L1_instruments_actuators'],
                        'transport': 'Modbus/TCP 15206 then OPC UA transaction', 'register': f'QW{400 + 16 * i + j}', 'scale': 'per mille',
                        'active': i <= n_lines and (not head or bool(mapped)), 'serves_lane': mapped[0] if mapped else None,
                        'contract': 'wet_plc.py decode'})
    spec, _ = thermal_line_spec(n_lines, cip=True, filling=True, steady_local=m['plan']['native_line'].get('steady_local', False))
    for name, v in spec['payload'].items():
        sig.append({'signal': f'native.in.{name}', 'node': v['node'], 'bounds': [v['minimum'], v['maximum']],
                    'producer': 'native line worker (staged PLC command)', 'consumer': 'OpenModelica latch (commit/epoch)',
                    'layers': ['L2_io_transport', 'L0_physics'], 'transport': 'OPC UA write + commit bit, epoch receipt',
                    'contract': 'sim/materialflow/line_channels.py thermal_line_spec'})
    for name in spec['read_channels']:
        sig.append({'signal': f'native.out.{name}', 'producer': 'OpenModelica plant (L0)', 'consumer': 'native line worker, wet PLC, lane snapshot',
                    'layers': ['L0_physics', 'L1_instruments_actuators'], 'transport': 'OPC UA read per tick', 'period_s': 0.1,
                    'contract': 'line_channels.py read_channels'})
    for L, (n, H) in lane_heads.items():
        sig.append({'signal': f'lane.{L}.snapshot', 'producer': f'native line worker (line {n} head {H}, line {n} receiver)',
                    'consumer': f'Isaac Contents ledger and filler {L} instruments', 'layers': ['L1_instruments_actuators', 'L0_physics'],
                    'transport': 'JSON-lines bridge (wsl.exe)', 'period_s': 0.1})
    for topic, prod, cons in [('/cps_robot/plc_command', 'Isaac cycle driver (PLC CellQ words + measured joints)', 'robot job server'),
                              ('/cps_robot/job_reply', 'robot job server', 'Isaac cycle driver'),
                              ('/arm_controller/follow_joint_trajectory', 'robot job server (action client)', 'ControllerManager JTC in Isaac'),
                              ('/clock', 'Isaac OmniGraph ROS2PublishClock', 'ControllerManager (use_sim_time)')]:
        sig.append({'signal': f'ros2.{topic}', 'producer': prod, 'consumer': cons, 'layers': ['L4_supervision', 'L1_instruments_actuators'],
                    'transport': 'ROS2 Jazzy, rmw_zenoh 127.0.0.1:7472'})
    layer_map = {'layers': LAYERS, 'components': {
        'Isaac Sim (PhysX, cycle driver)': ['L0_physics', 'L1_instruments_actuators', 'L5_orchestration'],
        'OpenModelica wet plant (native owner)': ['L0_physics', 'L1_instruments_actuators'],
        'Native line worker (WSL)': ['L2_io_transport', 'L5_orchestration'],
        'OpenPLC v4 PlantControl (WSL)': ['L3_control'],
        'Robot job server (ROS2)': ['L4_supervision'],
        'ros2_control in Isaac': ['L4_supervision', 'L1_instruments_actuators']},
        'edges': sorted({(s['layers'][0], s['layers'][-1], s['transport']) for s in sig})}
    layer_map['edges'] = [{'from': a, 'to': b, 'transport': t} for a, b, t in layer_map['edges']]
    (out / 'signal_map.json').write_text(json.dumps({'case': str(case), 'n_lines': n_lines, 'lane_heads': lane_heads, 'signals': sig}, indent=1))
    (out / 'layer_map.json').write_text(json.dumps(layer_map, indent=1))
    md = ['# Signal map', '', f'Run `{case}`; {n_lines} line(s); lanes {lane_heads}.', '',
          '| Signal | Producer | Consumer | Layers | Transport | Register | Active |', '|---|---|---|---|---|---|---|']
    for s in sig:
        md.append(f"| `{s['signal']}` | {s['producer']} | {s['consumer']} | {' → '.join(s['layers'])} | {s.get('transport', '')} | "
                  f"{s.get('register', s.get('node', ''))} | {s.get('active', True)} |")
    md += ['', '# Layer map', ''] + [f'- **{k}**: {v}' for k, v in LAYERS.items()] + [''] + \
          [f"- {c}: {', '.join(v)}" for c, v in layer_map['components'].items()]
    (out / 'signal_map.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    return {'signals': len(sig), 'active_wet_heads': [s['signal'] for s in sig if s['signal'].startswith('wet.out.') and s.get('serves_lane')]}


# ------------------------------------------------------------------------------------------------ 3. witnesses
def witnesses(case, client_trace, out):
    m, lines, lane_heads = run_config(case)
    plan = m['plan']
    amax = json.loads((ROOT / 'configs/design/material_chain_v2.json').read_text())['mechanical_rules']['acceleration_limit_m_s2']
    samples = [response_sample(row) for row in iter_records(case / 'trace.jsonl.gz')]
    T = [s['sim_s'] for s in samples]
    pairs = {k: [] for k in WITNESS_BOUNDS}

    def first(i0, pred, horizon):
        for j in range(i0, len(samples)):
            if T[j] - T[i0] > horizon + 1e-9:
                return None
            if pred(j):
                return j
        return None

    def bound(k):
        return WITNESS_BOUNDS[k][0]

    # belts: command change at sample i -> the drive speed starts to move toward the target
    for z in samples[0]['commands_m_s']:
        changes = [i for i in range(1, len(samples)) if samples[i - 1]['commands_m_s'][z] != samples[i]['commands_m_s'][z]]
        for n_, i in enumerate(changes):
            a, b = samples[i - 1]['commands_m_s'][z], samples[i]['commands_m_s'][z]
            v0 = samples[i]['drive_speed_m_s'][z]
            nxt = changes[n_ + 1] if n_ + 1 < len(changes) else len(samples)
            toward = lambda j: (abs(samples[j]['drive_speed_m_s'][z]) - abs(v0)) * (1 if abs(b) > abs(v0) else -1) >= 1e-6
            j = first(i, toward, bound('belt_speed') + 1.0)
            reached = next((k for k in range(i, nxt) if abs(abs(samples[k]['drive_speed_m_s'][z]) - abs(b)) <= 1e-9), None)
            pairs['belt_speed'].append({'zone': z, 'command_s': T[i], 'from': a, 'to': b, 'response_s': None if j is None else T[j],
                                        'latency_s': None if j is None else round(T[j] - T[i], 6), 'bound_s': bound('belt_speed'),
                                        'reached_s': None if reached is None else T[reached], 'superseded': reached is None and nxt < len(samples)})
    # filler jaws / nozzle: goal change -> position moves >= 1 mm toward the goal
    ref = json.loads((case / 'mechanisms.json').read_text())
    for key in samples[0]['joint_goals_m']:
        axis = 1 if ref[key]['sign'] else 2
        for i in range(1, len(samples)):
            a, b = samples[i - 1]['joint_goals_m'][key], samples[i]['joint_goals_m'][key]
            if a != b:
                p0 = samples[i]['mechanism_positions_m'][key][axis]
                direction = 1 if b > a else -1
                j = first(i, lambda j: direction * (samples[j]['mechanism_positions_m'][key][axis] - p0) >= 1e-3, 1.0)
                pairs['filler_mechanism'].append({'mechanism': key, 'command_s': T[i], 'from': a, 'to': b,
                                                  'response_s': None if j is None else T[j],
                                                  'latency_s': None if j is None else round(T[j] - T[i], 6), 'bound_s': bound('filler_mechanism')})
    # dosing heads: the feed bit S writes at sample i is acted on by the next macro's wet transaction (sample i+1)
    for L in lane_heads:
        for i in range(1, len(samples) - 1):
            a, b = samples[i - 1]['feed_commands_next'][L], samples[i]['feed_commands_next'][L]
            if a != b:
                i1 = i + 1
                f0 = samples[i]['wet'][L]['nozzleFlow']
                if b:
                    j = first(i1, lambda j: samples[j]['wet'][L]['nozzleFlow'] > 1e-6 and samples[j]['wet'][L]['outletMass'] > samples[i]['wet'][L]['outletMass'], 1.0)
                    drained = None
                else:
                    j = first(i1, lambda j: samples[j]['wet'][L]['nozzleFlow'] < 0.99 * f0, 1.0)
                    drained = first(i1, lambda j: samples[j]['wet'][L]['nozzleFlow'] < 1e-6, 5.0)
                pairs['dosing_head'].append({'lane': L, 'line_head': list(lane_heads[L]), 'command_s': T[i1], 'to': b,
                                             'response_s': None if j is None else T[j], 'latency_s': None if j is None else round(T[j] - T[i1], 6),
                                             'drained_s': None if drained is None else T[drained], 'bound_s': bound('dosing_head')})
    # wet valves: every native transaction -> receipt, then the routed flow moves toward the command
    res = json.loads((case / 'native_line/result.json').read_text())
    join = json.loads((case / 'native_line/join.json').read_text())
    t0 = join['join_native_time_s']
    with (case / 'native_line/line_res.csv').open(newline='') as fh:
        reader=csv.reader(fh)
        selected=[(i,k) for i,k in enumerate(next(reader)) if k=='time' or
                  any(k==f'line[{n}].{v}' for n in (1,2) for v in FLOW_OF.values())]
        rows=[{k:r[i] for i,k in selected} for r in reader]
    tt = [float(r['time']) for r in rows]
    prev = None
    for tid, tx in sorted(res['transactions'].items(), key=lambda kv: kv[1]['epoch']):
        pay = tx['payload']
        if prev is not None:
            for k, v in pay.items():
                if v == prev[k]:
                    continue
                n = k[4] if k.startswith('line') else None
                flow = FLOW_OF.get(k[6:]) if n else None
                staged = tx.get('prepared_at_s')
                consumed = (tx.get('receipt') or {}).get('consumed_at_s')
                rec = {'command': k, 'transaction': tid, 'epoch': tx['epoch'], 'from': prev[k], 'to': v, 'staged_native_s': staged,
                       'consumed_native_s': consumed, 'receipt_latency_s': None if consumed is None else round(consumed - staged, 6),
                       'after_join': staged >= t0, 'flow_channel': f'line[{n}].{flow}' if flow else None, 'bound_s': bound('wet_valve'),
                       'receipt_only': flow is None}
                if flow:
                    ch = f'line[{n}].{flow}'
                    i0 = next(i for i, x in enumerate(tt) if x >= staged - 1e-9)
                    f0 = abs(float(rows[max(i0 - 1, 0)][ch]))
                    want = (lambda x: abs(x) > 1e-6) if v > prev[k] else (lambda x: abs(x) < 0.99 * f0)
                    j = next((i for i in range(i0, len(rows)) if tt[i] - staged <= 2.0 + 1e-9 and want(float(rows[i][ch]))), None)
                    settled = next((i for i in range(i0, len(rows)) if tt[i] - staged <= 10. and
                                    (abs(float(rows[i][ch])) < 0.01 * f0 if v < prev[k] else abs(float(rows[i][ch])) > 1e-6)), None)
                    rec.update(response_native_s=None if j is None else tt[j], latency_s=None if j is None else round(tt[j] - staged, 6),
                               settled_native_s=None if settled is None else tt[settled])
                pairs['wet_valve'].append(rec)
        prev = pay
    # robot goals: job start frame -> controller target leaves hold, measured joints move
    ctrl = {r['frame']: {'target':r['target']} for r in iter_records(case / 'ros2_control_trace.jsonl.gz')}
    for e in iter_records(client_trace):
        job = e.get('job') or {}
        if e.get('event') != 'job_reply' or not job.get('points'):
            continue
        sf = job['start_frame']
        pts = job['points']
        span = max(abs(a - b) for p_ in pts for a, b in zip(p_, pts[0]))
        hold = ctrl.get(sf - 2, {}).get('target')
        moved = next((f for f in range(sf - 1, sf + 2) if f in ctrl and hold is not None and ctrl[f]['target'] != hold), None)
        i0 = next((i for i, s_ in enumerate(samples) if s_['tick'] // 5 >= sf), None)
        j = None
        if i0 is not None and span >= 1e-4:
            q0 = samples[max(i0 - 1, 0)]['robot']['joints']
            j = first(i0, lambda j: max(abs(a - b) for a, b in zip(samples[j]['robot']['joints'], q0)) >= 1e-5, 1.0)
        pairs['robot_goal'].append({'token': job['token'], 'start_frame': sf, 'commanded_span_rad': span,
                                    'target_leaves_hold_frame': moved, 'receipt_only': span < 1e-4,
                                    'joints_move_s': None if j is None else T[j], 'command_s': sf / FRAME_HZ,
                                    'latency_s': None if j is None else round(T[j] - sf / FRAME_HZ, 6), 'bound_s': bound('robot_goal')})
    # M1e-a revision 13b: unresponded commands inside the last bound of their record are receipt-only (end_of_record)
    mark_end_of_record(pairs, {**{k: T[-1] for k in pairs}, 'wet_valve': tt[-1]})
    summary = {}
    for k, v in pairs.items():
        judged = [x for x in v if not x.get('receipt_only')]
        lat = [x['latency_s'] for x in judged if x.get('latency_s') is not None]
        summary[k] = {'pairs': len(v), 'judged': len(judged), 'receipt_only': len(v) - len(judged), 'with_response': len(lat),
                      'max_latency_s': max(lat) if lat else None, 'bound_s': WITNESS_BOUNDS[k][0],
                      'within_bound': sum(1 for x in judged if x.get('latency_s') is not None and x['latency_s'] <= x['bound_s'] + 1e-9),
                      'end_of_record': sum(1 for x in v if x.get('end_of_record'))}
    summary['wet_valve']['receipts_within_one_tick'] = sum(1 for x in pairs['wet_valve'] if x['receipt_latency_s'] is not None and x['receipt_latency_s'] <= 0.1 + 1e-9)
    summary['robot_goal']['target_leaves_hold'] = sum(1 for x in pairs['robot_goal'] if x['target_leaves_hold_frame'] is not None)
    (out / 'witnesses.json').write_text(json.dumps({'case': str(case), 'bounds': WITNESS_BOUNDS, 'summary': summary, 'pairs': pairs}, indent=1, default=str))
    return summary


def main():
    p = argparse.ArgumentParser()
    p.add_argument('case', type=Path)
    p.add_argument('--client-trace', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    # M1e-a revision 7: a failed or incomplete run gets an evidence file that says so (complete false, with the reason).
    # M1e-a process change B: a run with result_partial.json gets evidence over its stored streams, marked partial.
    reason = None
    partial = None
    try:
        partial = load_run_result(a.case)[1]
    except RunRefused as exc:
        reason = str(exc)
    if reason is None and next(iter_records(a.case / 'trace.jsonl.gz'),None) is None:
        reason = 'incomplete run: no macro samples in trace.jsonl.gz'
    if reason:
        out = {'case': str(a.case), 'complete': False, 'reason': reason,
               'tool_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
        (a.output / 'evidence.json').write_text(json.dumps(out, indent=1, default=str))
        print(json.dumps(out, indent=1, default=str))
        raise SystemExit(1)
    out = {'case': str(a.case), 'causal_trace': causal_trace(a.case, a.client_trace, a.output), 'signal_maps': signal_maps(a.case, a.output),
           'witnesses': witnesses(a.case, a.client_trace, a.output), 'tool_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    if partial is not None:
        out.update(complete=False, partial_result=True, fault=partial['fault'], judged_span_s=[0., partial['last_sim_s']])
    (a.output / 'evidence.json').write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str)[:4000])
    if partial is not None:  # partial evidence is written in full and the run still never passes
        raise SystemExit(1)


if __name__ == '__main__':
    main()
