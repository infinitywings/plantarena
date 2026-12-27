"""C1-P2 wet-trace reader: the wet channel of the plant PLC in a coupled cycle (--cell-control plc_plant).

Reads the attempt folder only (native_line/wet_plc_trace.jsonl, native_line/result.json, native_line/join.json,
native_line/line_res.csv, wet_transactions.jsonl). Criteria:
  W1 the worker ran in wet-PLC mode on port 15206 and closed with a result;
  W2 one wet transaction per native tick: ticks 1..last_tick, each exactly once, in order, Modbus sequence +1 each;
  W3 every coupled macro scan (each bridge 'step') has its wet transaction at the tick it scans (join_tick .. join_tick+steps-1);
  W4 every decoded image: acknowledged tick, configured, no safe latch, no fault, configuration echoed;
  W5 twin clean: 0 command differences (dosing heads excepted) and 0 PLC/twin phase disagreements;
  W6 the line rows are ticks 0 .. last scanned tick + 1 and the recomputed trace hash chain equals the worker's.
Gate C: a dual-line run (plan native_line 'lines') is read with its two lines: the configuration echo and the decoded
images are two-line, and W5 compares every line's PLC phase with the twin's (plc_phases / twin_phases).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow import wet_plc  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument('case', type=Path)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    c = a.case
    nl = c / 'native_line'
    m = json.loads((c / 'manifest.json').read_text())
    result = json.loads((nl / 'result.json').read_text())
    join = json.loads((nl / 'join.json').read_text())
    wp = result.get('wet_plc') or {}
    plan = m['plan']['native_line']
    lines = plan.get('lines') or [{'program': plan['program'], 'start_s': plan['start_s']}]
    n_lines = len(lines)
    cfg = wet_plc.config({'n_lines': n_lines, 'lines': [{'program': x['program'], 'start_s': x['start_s']} for x in lines], 'purge': False})
    steps = 0
    for line in (c / 'wet_transactions.jsonl').open(encoding='utf-8'):
        steps += json.loads(line)['request']['operation'] == 'step'
    chain = hashlib.sha256()
    n = bad_seq = bad_tick = bad_image = diffs = phases = 0
    expected_tick = 1
    first_seq = prev_seq = None
    first_bad = []
    for raw in (nl / 'wet_plc_trace.jsonl').open(encoding='utf-8'):
        raw = raw.rstrip('\n')
        chain.update(raw.encode())
        r = json.loads(raw)
        n += 1
        if r['tick'] != expected_tick:
            bad_tick += 1
            expected_tick = r['tick']
        expected_tick += 1
        if r['seq'] != (n-1) % 65535 + 1:
            bad_seq += 1
        first_seq = r['seq'] if first_seq is None else first_seq
        prev_seq = r['seq']
        cmd, status, _ = wet_plc.decode(r['qw'], r['ql'], n_lines)
        image_bad = (status['configured'] != 1 or status['safe_latched'] or status['fault'] or r['ql'][0] != r['tick']
                     or status['config_echo'] != [cfg['lines'], cfg['purge']] + cfg['steps'])
        bad_image += bool(image_bad)
        diffs += bool(r['diff'])
        decoded = [wet_plc.PHASES[status['lines'][i]['phase']] for i in range(1, n_lines + 1)]
        if n_lines > 1:
            phase_bad = r.get('plc_phases') != r.get('twin_phases') or decoded != r.get('plc_phases')
        else:
            phase_bad = r['plc_phase'] != r['twin_phase'] or decoded[0] != r['plc_phase']
        phases += phase_bad
        if (image_bad or r['diff'] or phase_bad) and len(first_bad) < 5:
            first_bad.append(r | {'qw': None, 'ql': None})
    last_tick = expected_tick - 1
    with (nl / 'line_res.csv').open(newline='') as f:
        rows = sum(1 for _ in csv.reader(f)) - 1
    jt = join['join_tick']
    checks = {
        'W1_wet_plc_mode': bool(wp) and wp.get('port') == 15206 and m.get('actual_PLC_wet_control') is True,
        'W2_one_transaction_per_tick': n > 0 and bad_tick == 0 and bad_seq == 0 and n == last_tick and wp.get('transactions') == n
                                       and wp.get('first_tick') == 1 and wp.get('last_tick') == last_tick,
        # a step at tick k scans row k, then advances to k+1: coupled step i scans tick join_tick + i - 1
        'W3_every_coupled_scan_at_its_tick': steps > 0 and last_tick == jt + steps - 1 and result.get('last_tick') == last_tick + 1,
        'W4_images_acknowledged_no_latch': bad_image == 0 and wp.get('protocol_errors') == 0,
        'W5_twin_clean': diffs == 0 and phases == 0 and wp.get('command_differences') == 0 and wp.get('phase_disagreements') == 0,
        'W6_rows_and_hash': rows == last_tick + 2 and chain.hexdigest() == wp.get('trace_sha256_chain'),  # rows 0..last_tick+1
    }
    out = {'case': str(c), 'checks': checks, 'passed': all(checks.values()), 'transactions': n, 'last_tick': last_tick,
           'join_tick': jt, 'coupled_steps': steps, 'line_rows': rows, 'sequence_first_last': [first_seq, prev_seq],
           'bad_tick': bad_tick, 'bad_sequence': bad_seq, 'bad_images': bad_image, 'command_differences': diffs,
           'phase_disagreements': phases, 'first_bad': first_bad, 'trace_sha256_chain': chain.hexdigest(),
           'worker_wet_plc': wp, 'reader_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    a.output.write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps({k: out[k] for k in ('checks', 'passed', 'transactions', 'join_tick', 'coupled_steps')}, indent=2))
    raise SystemExit(0 if out['passed'] else 1)


if __name__ == '__main__':
    main()
