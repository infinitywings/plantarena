"""Independent reader of a closed-loop dry-line PLC run (gate R4-P2).

Reads only the run folder and re-decodes every logged PLC output image itself (dry_io layout, cell_plc codes):
- one transaction per capper scan (K) and handling scan (C) frame and per macro scan (S) frame, in order, each
  acknowledged with its own request, block and tick; no safe latch;
- the twin comparison clean on every transaction, and no divergence;
- what the plant received is the PLC's: the handling command at every physics frame (latest C), the capper commands
  and filler commands and belt targets in the 0.1 s trace (latest K / S), the outbound belt targets in the outbound
  stream (latest C);
- every outbound request and inbound transport message equals, in order, the messages decoded from block C;
- the manifest declares dry-line PLC control and the PLC build receipt matches the recorded source hashes.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow import cell_plc, dry_io, dry_plc  # noqa: E402
from setup.run_result import RunRefused, load_run_result, finish  # noqa: E402  M1e-a process change B


def records(path):
    from sim.materialflow.s1_delta import records as read_rows
    yield from read_rows(path)


# M1e-a revision 13a: the transaction sequence is a 16-bit register that wraps after 65535 (DryPLCLoop:
# self.sequence % 65535 + 1), so transaction i (0-based) carries i % 65535 + 1; identical to i + 1 below 65536 rows.
SEQUENCE_WRAP = 65535


def divergence_is_fault(divergence, fault, final):
    """M1e-a process change B: the summary's divergence is the run's fault: the same record (parsed from the error's
    argument), at the fault frame."""
    if divergence is None:
        return False
    error = fault.get('error') or ''
    try:
        logged = json.loads(divergence) if isinstance(divergence, str) else divergence
        raised = json.loads(error[error.index('{'):error.rindex('}') + 1])
    except ValueError:
        return False
    return logged == raised and logged.get('frame') == final == fault.get('frame')


def expected_sequence(i):
    return i % SEQUENCE_WRAP + 1


def audit(folder):
    m = json.loads((folder / 'manifest.json').read_text())
    # M1e-a revision 7: a failed or incomplete run is reported (passed false, with the reason), not raised on.
    # M1e-a process change B: a run that wrote result_partial.json is judged over the span before its fault.
    try:
        r, partial = load_run_result(folder)
    except RunRefused as exc:
        return {'passed': False, 'complete': False, 'reason': str(exc)}
    if 'final_sim_s' not in r:
        return {'passed': False, 'complete': False, 'reason': 'incomplete run: result.json without final_sim_s'}
    summary = json.loads((folder / 'dry_plc_summary.json').read_text())
    constants = json.loads((ROOT / 'plc/dry_line/plan_constants.json').read_text())
    layout = dry_plc.Layout(constants)
    dt = m['plan']['physics_dt_s']
    k_frames = round(m['capper_plan']['control_period_s'] / dt)
    c_frames = round(m['robot_transfer_plan']['control_period_s'] / dt)
    s_frames = round(m['plan']['control_period_s'] / dt)
    checks = {'manifest_declares_dry_plc': m.get('actual_PLC_dry_control') is True and r.get('actual_PLC_dry_control') is True}
    ok = True
    for record in summary['build_receipt']['files']:
        if record['path'] in m['source_sha256']:
            ok &= m['source_sha256'][record['path']] == record['sha256']
    for name in ('plc/dry_line/DryLineControl.st', 'plc/dry_line/modbus_io.c', 'sim/materialflow/dry_plc.py'):
        ok &= name in m['source_sha256']
    checks['build_receipt_matches_recorded_sources'] = ok
    plc_path = folder / 'dry_plc_trace.jsonl.gz'
    rows = []
    ack_ok = latch_ok = True
    blocks = {'K': 2, 'C': 1, 'S': 3}
    for row in records(plc_path):
        o=dry_io.unpack_outputs(row['qw'],row['ql'])
        ack_ok &= (o['Ack'][0]==row['seq'] and o['TickEcho'][0]==row['tick'] and
                   o['BlockEcho'][0]==blocks[row['block']] and row['tick']==round(row['frame']*dt*600))
        latch_ok &= o['SafeLatched'][0]==0 and o['ClockFault'][0]==0
        rows.append({k:row[k] for k in ('seq','frame','block','tick','mismatch','rebuilt_ok','exchange_ms')})
    final = round(r['final_sim_s'] / dt)
    expected = []
    for f in range(1, final + 1):
        if f % k_frames == 0:
            expected.append((f, 'K'))
        if f % c_frames == 0:
            expected.append((f, 'C'))
        if f % s_frames == 0:
            expected.append((f, 'S'))
    got = [(row['frame'], row['block']) for row in rows]
    checks['one_transaction_per_block_scan_in_order'] = got == expected[:len(got)] and len(got) >= len(expected) - 3 and \
        all(row['seq'] == expected_sequence(i) for i, row in enumerate(rows))
    checks['every_transaction_acknowledged'] = ack_ok
    checks['no_safe_latch'] = latch_ok
    checks['twin_witness_clean'] = (all(not row['mismatch'] and row['rebuilt_ok'] for row in rows) and summary['divergence'] is None
                                    and summary['mismatched'] == 0)
    if partial is not None:  # the logged rows are clean and the divergence is the fault itself; no divergence to the end is an endpoint criterion
        checks['no_divergence_to_end'] = summary['divergence'] is None
        checks['twin_witness_clean'] = (all(not row['mismatch'] and row['rebuilt_ok'] for row in rows) and summary['mismatched'] == 0
                                        and divergence_is_fault(summary['divergence'], partial['fault'], final))
    handling, caps, fills, s_belts, o_belts = {}, {}, {}, {}, {}
    out_msgs, in_msgs = [], []
    for row in records(plc_path):
        o=dry_io.unpack_outputs(row['qw'],row['ql'])
        f, tick = row['frame'], row['tick']
        if row['block'] == 'C':
            qw = [0, 0, 0] + list(o['CellQ'])
            ql = [tick] + list(o['CellL'])
            cmd, proof, inbound, outbound = cell_plc.commands(cell_plc.decode(qw, ql), tick, m['q502_proof_plan'])
            handling[f] = cmd
            o_belts[f] = {z: cell_plc.dequantize(o['OCmd'][k]) for k, z in enumerate(layout.outbound)}
            out_msgs += outbound
            in_msgs += [{'operation': x['operation'], **{k: x['payload'][k] for k in ('transfer_id', 'item_id', 'source', 'tick')}} for x in inbound]
        elif row['block'] == 'K':
            caps[f] = {}
            for i, L in enumerate(dry_plc.LANES):
                b = o['KCmd'][i]
                c = {n: bool(b >> j & 1) for j, n in enumerate(dry_plc.CAP_CMD)}
                c['pusher_position'] = dry_plc.PUSHER[o['KPusher'][i] - 1]
                caps[f][L] = c
        else:
            s_belts[f] = {z: cell_plc.dequantize(o['SCmd'][k]) for k, z in enumerate(layout.inbound)}
            fills[f] = {L: {'clamp_close': bool(o['FCmd'][i] & 1), 'nozzle_lower': bool(o['FCmd'][i] & 2),
                            'valve': float(bool(o['FCmd'][i] & 4)), 'departure': bool(o['FCmd'][i] & 8)} for i, L in enumerate(dry_plc.LANES)}
    applied_ok, change_ok, current, last = True, True, None, None
    for a in records(folder / 'handling_physics_witnesses.jsonl.gz'):
        if a['frame'] in handling:
            current = handling[a['frame']]
        applied_ok &= a['command'] == current
        if a['command'] != last and a['frame'] not in handling:
            change_ok = False
        last = a['command']
    checks['applied_handling_command_is_plc_command'] = applied_ok
    checks['handling_command_changes_only_at_a_transaction'] = change_ok
    station_ok, last_k = True, None
    cap_frames=sorted(caps)
    for t in records(folder / 'trace.jsonl.gz'):
        f = round(t['tick'] / (dt * 600))
        pos=bisect_right(cap_frames,f)
        if pos:
            last_k = caps[cap_frames[pos-1]]
        station_ok &= f in s_belts and t['commands_m_s'] == s_belts[f] and t['station_commands'] == fills[f]
        station_ok &= last_k is None or all({k: v for k, v in t['capper_commands'][L].items()} == last_k[L] for L in dry_plc.LANES)
    checks['applied_station_and_belt_commands_are_plc_commands'] = station_ok
    outbound_ok, current = True, None
    for b in records(folder / 'outbound_physics_witnesses.jsonl.gz'):
        if b['frame'] in o_belts:
            current = o_belts[b['frame']]
        if current is not None:
            outbound_ok &= b['commands'] == current
    checks['applied_outbound_belts_are_plc_commands'] = outbound_ok
    recorded_out = [e['request'] for e in json.loads((folder / 'outbound_message_events.json').read_text())]
    recorded_in = [{k: e[k] for k in ('operation', 'transfer_id', 'item_id', 'source', 'tick')}
                   for e in json.loads((folder / 'handling_transport_messages.json').read_text())]
    checks['outbound_requests_are_plc_messages'] = recorded_out == out_msgs
    checks['inbound_messages_are_plc_messages'] = recorded_in == in_msgs
    exchange = [row['exchange_ms'] for row in rows]
    return finish({'passed': all(checks.values()), 'checks': checks, 'transactions': {b: sum(1 for row in rows if row['block'] == b) for b in 'KCS'},
            'outbound_messages': len(out_msgs), 'inbound_messages': len(in_msgs),
            'exchange_ms': {'mean': sum(exchange) / len(exchange), 'max': max(exchange)},
            'auditor_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'scope': 'Dry-line PLC transactions and the commands applied; plant physics are judged by the cycle reader.'},
        partial, endpoint=('no_divergence_to_end',))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('folder', type=Path)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    try:
        result = audit(a.folder)
    except Exception as exc:
        import traceback
        result = {'passed': False, 'error': repr(exc), 'traceback': traceback.format_exc()}
    a.output.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'traceback'}, indent=2))
    raise SystemExit(0 if result['passed'] else 1)


if __name__ == '__main__':
    main()
