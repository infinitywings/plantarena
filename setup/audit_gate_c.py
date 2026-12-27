"""Gate C reader: the three G3 deliverables of a coupled-cycle attempt, checked against the raw records.

Reads the attempt folder, its job-server trace and the deliverables folder written by setup/gate_c_evidence.py.
Criteria (docs/PLAN_NEXT_STEPS_20261109_EN.md, gate C):
  G1 one causal trace: its record counts equal the raw sources' (dry PLC transactions, wet PLC transactions, native
     transactions, plant rows, job replies, goals, macro samples); ids are unique; records are in the cycle's order on
     one clock (frame, then K, C, job, wet, native, plant, S); every parent precedes its child; every coupled wet
     transaction has its plant row and the S transaction that carried the request, every native transaction its wet
     transaction, every job reply its C transaction; the recomputed hash chain equals the tool's;
  G2 signal and layer maps: every field of the dry register map (INPUTS, OUTPUTS), every wet input channel and command,
     every native payload and read channel and the four ROS2 interfaces are present, each with producer, consumer,
     declared layers and transport; the active dosing heads are exactly the run's lane_heads;
  G3 witnesses: recounted from the raw records, every belt-target change, filler goal change, feed-bit change, native
     command change and robot goal is paired; every judged pair has a physical response within its declared bound;
     every native receipt is consumed within one tick; every robot goal moves the controller target within +-1 frame
     of its start; each class has at least one judged pair.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow import dry_io, wet_plc  # noqa: E402
from sim.materialflow.line_channels import thermal_line_spec  # noqa: E402

ORDER = ['physics', 'dry:K', 'dry:C', 'job', 'goal', 'wet', 'native', 'plant', 'dry:S']
LAYERS = {'L0_physics', 'L1_instruments_actuators', 'L2_io_transport', 'L3_control', 'L4_supervision', 'L5_orchestration'}


def iter_records(path):
    from sim.materialflow.s1_delta import records as read_rows
    yield from read_rows(path)


def jl(path):
    return list(iter_records(path))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('case', type=Path)
    p.add_argument('--client-trace', type=Path, required=True)
    p.add_argument('--evidence', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    c, ev = a.case, a.evidence
    m = json.loads((c / 'manifest.json').read_text())
    nl = m['plan']['native_line']
    lines = nl.get('lines') or [{'program': nl['program'], 'start_s': nl['start_s']}]
    lane_heads = {L: (int(v[0]), v[1]) for L, v in nl['lane_heads'].items()} if nl.get('lane_heads') else {'A': (1, 'A'), 'B': (1, 'B')}
    meta = json.loads((ev / 'evidence.json').read_text())
    # M1e-a revision 7: an incomplete run's evidence is reported, not read further. M1e-a process change B: partial evidence
    # (partial_result true, from a run's result_partial.json) is judged over its span and never passes.
    if meta.get('complete') is False and not meta.get('partial_result'):
        out = {'case': str(c), 'passed': False, 'complete': False, 'reason': meta.get('reason')}
        a.output.write_text(json.dumps(out, indent=2, default=str) + chr(10))
        print(json.dumps(out, indent=1))
        raise SystemExit(1)
    # ---------------------------------------------------------------- G1
    raw = {'dry:K': 0, 'dry:C': 0, 'dry:S': 0}
    for r in iter_records(c / 'dry_plc_trace.jsonl.gz'):
        raw['dry:' + r['block']] += 1
    raw['wet'] = sum(1 for _ in iter_records(c / 'native_line/wet_plc_trace.jsonl'))
    raw['native'] = len(json.loads((c / 'native_line/result.json').read_text())['transactions'])
    with (c / 'native_line/line_res.csv').open() as f:
        raw['plant'] = sum(1 for _ in f) - 1
    jobs = [e for e in jl(a.client_trace) if e.get('event') == 'job_reply']
    raw['job'] = len(jobs)
    raw['goal'] = sum(1 for e in jobs if (e.get('job') or {}).get('points'))
    raw['physics'] = sum(1 for _ in iter_records(c / 'trace.jsonl.gz'))
    recs = []
    chain = hashlib.sha256()
    with gzip.open(ev / 'causal_trace.jsonl.gz', 'rt', encoding='utf-8') as f:
        for line in f:
            line = line.rstrip('\n')
            chain.update(line.encode())
            record=json.loads(line)
            recs.append({key:record[key] for key in ('frame','kind','id','parents')})
    counts = {}
    for x in recs:
        counts[x['kind']] = counts.get(x['kind'], 0) + 1
    ids = {}
    order_ok = parents_ok = True
    prev = None
    missing_links = {'wet_without_plant': 0, 'coupled_wet_without_request': 0, 'native_without_wet': 0, 'job_without_C': 0}
    jt = json.loads((c / 'native_line/join.json').read_text())['join_tick']
    for k, x in enumerate(recs):
        key = (x['frame'], ORDER.index(x['kind']))
        if prev is not None and key < prev:
            order_ok = False
        prev = key
        if any(pid not in ids for pid in x['parents']):
            parents_ok = False
        ids[x['id']] = k
        par = x['parents']
        if x['kind'] == 'wet':
            t = int(x['id'].split(':')[1])
            missing_links['wet_without_plant'] += f'plant:{t}' not in par
            missing_links['coupled_wet_without_request'] += t > jt and not any(q.startswith('dry:S:') for q in par)
        if x['kind'] == 'native':
            missing_links['native_without_wet'] += not any(q.startswith('wet:') for q in par)
        if x['kind'] == 'job':
            missing_links['job_without_C'] += not any(q.startswith('dry:C:') for q in par)
    g1 = (counts == raw and len(ids) == len(recs) and order_ok and parents_ok and not any(missing_links.values())
          and chain.hexdigest() == meta['causal_trace']['sha256_chain'])
    # ---------------------------------------------------------------- G2
    sm = json.loads((ev / 'signal_map.json').read_text())
    lm = json.loads((ev / 'layer_map.json').read_text())
    names = {s['signal'] for s in sm['signals']}
    spec, _ = thermal_line_spec(len(lines), cip=True, filling=True, steady_local=nl.get('steady_local', False))
    want = ({f'dry.in.{n}' for n, _, _ in dry_io.INPUTS} | {f'dry.out.{n}' for n, _, _ in dry_io.OUTPUTS}
            | {f'wet.in.{n}' for n in wet_plc.input_names()} | {f'wet.out.{n}' for n in wet_plc.GLOBAL_COMMANDS}
            | {f'wet.out.line{i}_{n}' for i in range(1, len(lines) + 1) for n in wet_plc.LINE_COMMANDS}
            | {f'native.in.{n}' for n in spec['payload']} | {f'native.out.{n}' for n in spec['read_channels']}
            | {f'ros2.{t}' for t in ('/cps_robot/plc_command', '/cps_robot/job_reply', '/arm_controller/follow_joint_trajectory', '/clock')})
    complete = all(s.get('producer') and s.get('consumer') and s.get('transport') and set(s['layers']) <= LAYERS for s in sm['signals'])
    heads = {s['signal'][8:] for s in sm['signals'] if s['signal'].startswith('wet.out.') and s.get('serves_lane')}
    want_heads = {f'line{n}_fill_{H.lower()}' for n, H in lane_heads.values()}
    g2 = want <= names and complete and heads == want_heads and set(lm['layers']) == LAYERS
    # ---------------------------------------------------------------- G3
    w = json.loads((ev / 'witnesses.json').read_text())
    pairs = w['pairs']
    samples = [{key:r[key] for key in ('commands_m_s','joint_goals_m','feed_commands_next')}
               for r in iter_records(c / 'trace.jsonl.gz')]
    n_belt = sum(1 for z in samples[0]['commands_m_s'] for i in range(1, len(samples))
                 if samples[i - 1]['commands_m_s'][z] != samples[i]['commands_m_s'][z])
    n_mech = sum(1 for k in samples[0]['joint_goals_m'] for i in range(1, len(samples))
                 if samples[i - 1]['joint_goals_m'][k] != samples[i]['joint_goals_m'][k])
    n_feed = sum(1 for L in lane_heads for i in range(1, len(samples) - 1)
                 if samples[i - 1]['feed_commands_next'][L] != samples[i]['feed_commands_next'][L])
    txs = sorted(json.loads((c / 'native_line/result.json').read_text())['transactions'].values(), key=lambda t: t['epoch'])
    n_valve = sum(1 for p_, q in zip(txs, txs[1:]) for k in q['payload'] if q['payload'][k] != p_['payload'][k])
    n_goal = raw['goal']
    recount = {'belt_speed': n_belt, 'filler_mechanism': n_mech, 'dosing_head': n_feed, 'wet_valve': n_valve, 'robot_goal': n_goal}
    got = {k: len(v) for k, v in pairs.items()}
    bounded = {k: all(x.get('latency_s') is not None and x['latency_s'] <= x['bound_s'] + 1e-9 for x in v if not x.get('receipt_only'))
               for k, v in pairs.items()}
    judged = {k: sum(1 for x in v if not x.get('receipt_only')) for k, v in pairs.items()}
    receipts = all(x['receipt_latency_s'] is not None and x['receipt_latency_s'] <= 0.1 + 1e-9 for x in pairs['wet_valve'])
    holds = all(x['target_leaves_hold_frame'] is not None for x in pairs['robot_goal'])
    g3 = got == recount and all(bounded.values()) and all(v > 0 for v in judged.values()) and receipts and holds
    checks = {'G1_one_causal_trace': g1, 'G2_signal_and_layer_maps': g2, 'G3_command_to_physical_response': g3}
    out = {'case': str(c), 'checks': checks, 'passed': all(checks.values()),
           **({'complete': False, 'partial_result': True, 'fault': meta.get('fault'), 'judged_span_s': meta.get('judged_span_s'),
               'endpoint_checks': {}, 'not_judged': [], 'span_checks_passed': all(checks.values()), 'overall': 'FAIL'}
              if meta.get('partial_result') else {}),
           'causal_trace': {'records': len(recs), 'counts': counts, 'raw_counts': raw, 'order_ok': order_ok, 'parents_ok': parents_ok,
                            'missing_links': missing_links, 'chain_equal': chain.hexdigest() == meta['causal_trace']['sha256_chain']},
           'signal_map': {'signals': len(names), 'required': len(want), 'missing': sorted(want - names)[:20], 'complete_fields': complete,
                          'active_heads': sorted(heads), 'expected_heads': sorted(want_heads)},
           'witnesses': {'pairs': got, 'recount': recount, 'judged': judged, 'all_within_bound': bounded,
                         'receipts_within_one_tick': receipts, 'robot_targets_leave_hold': holds, 'summary': w['summary']},
           'reader_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    if meta.get('partial_result'):
        out['passed'] = False
    a.output.write_text(json.dumps(out, indent=2, default=str) + '\n')
    print(json.dumps({k: out[k] for k in ('checks', 'passed')}, indent=1))
    raise SystemExit(0 if out['passed'] else 1)


if __name__ == '__main__':
    main()
