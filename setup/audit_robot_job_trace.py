"""Independent reader of the R3 PLC -> ROS2 job bridge (gate R3). Run with the Pixi interpreter (the run's numpy/scipy).

Joins, on the physics frame: the PLC transactions (cell_plc_trace), the robot job server's trace (client trace JSONL),
the robot motion events, the JTC per-frame trace (ros2_control_trace) and the plant stream (handling witnesses).
- every PLC scan was forwarded to the server exactly once, with the PLC's output words bitwise;
- jobs occur exactly where the PLC words alone call for one (a new motion token, or the first fault), and nowhere else;
- each job was decided at its PLC transaction frame and starts `lead` frames later; the motion-start event agrees;
- each job, recomputed by this reader from the logged inputs alone (PLC words, measured joints, calibration,
  activation hold, simulation time), equals bitwise the points the server sent and the references the JTC received;
- from the frame after each motion job's decision frame until the next job, the robot instrument reports the job's token.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow.robot_jobs import JobCatalogue, command_from_words  # noqa: E402


def gz(path):
    from sim.materialflow.s1_delta import records as read_rows
    yield from read_rows(path)


def audit(folder, client_trace):
    m = json.loads((folder / 'manifest.json').read_text())
    dt = m['plan']['physics_dt_s']
    checks = {'manifest_declares_job_bridge': m.get('robot_job_bridge') is True and m.get('actual_PLC_cell_control') is True}  # dry mode sets it too
    if (folder / 'dry_plc_trace.jsonl.gz').exists():
        # Reader revision (R4c, declared before the gate): with the dry-line PLC the cell's output words are block C's
        # CellQ, in the R2 word layout after the three header words.
        from sim.materialflow import dry_io
        plc = {}
        for r in gz(folder / 'dry_plc_trace.jsonl.gz'):
            if r['block'] == 'C':
                plc[r['frame']] = {'qw': [0, 0, 0] + dry_io.unpack_outputs(r['qw'], r['ql'])['CellQ']}
    else:
        plc = {r['frame']: r for r in gz(folder / 'cell_plc_trace.jsonl.gz')}
    trace = [json.loads(l) for l in client_trace.read_text(encoding='utf-8').splitlines() if l.strip()]
    cmds = [e for e in trace if e['event'] == 'plc_command']
    replies = {e['frame']: e for e in trace if e['event'] == 'job_reply' and e.get('job')}
    cat_event = next(e for e in trace if e['event'] == 'catalogue')
    cal_event = next((e for e in trace if e['event'] == 'calibration'), None)
    lead = cat_event['lead']
    frames = [e['frame'] for e in cmds]
    checks['every_plc_scan_forwarded_once'] = (frames == sorted(plc) and len(set(frames)) == len(frames)
                                               and all(e['qw'] == plc[e['frame']]['qw'] for e in cmds))
    # expected jobs from the PLC words alone
    expected, token, frozen = [], '', False
    for f in sorted(plc):
        c = command_from_words(plc[f]['qw'])
        if c['fault']:
            if not frozen:
                expected.append((f, 'FAULT_HOLD:%d' % f))
                frozen = True
            continue
        if not frozen and c['motion'] is not None and c['motion_token'] != token:
            expected.append((f, c['motion_token']))
            token = c['motion_token']
    issued = [(e['frame'], e['job']['token']) for e in cmds if e.get('job')]
    checks['jobs_exactly_where_plc_words_call_for_them'] = issued == expected and sorted(replies) == [f for f, _ in issued]
    # recompute every job from logged inputs
    cat = JobCatalogue(ROOT, m, Path(cat_event['urdf']).read_text(encoding='utf-8'), lead)
    cat.hold = cat_event['activation_hold']
    refs = {r['frame']: r['reference'] for r in gz(folder / 'ros2_control_trace.jsonl.gz')}
    events = {e['token']: e for e in json.loads((folder / 'robot_motion_events.json').read_text())
              if e.get('event') == 'motor_motion_started'}
    recompute_ok = timing_ok = jtc_ok = True
    worst = 0.
    for e in cmds:
        if cal_event and cat.world_root is None and e['frame'] >= cal_event['frame']:
            cat.calibrate(cal_event['world_root'], cal_event['tip'])
        job = cat.step(e['frame'], e['sim_s'], dt, e['qw'], e['q'])
        sent = replies.get(e['frame'], {}).get('job')
        if (job is None) != (sent is None):
            recompute_ok = False
            continue
        if job is None:
            continue
        recompute_ok &= job == sent
        pts = np.array(job['points'])
        jtc = np.array([refs[job['start_frame'] + k] for k in range(len(pts)) if job['start_frame'] + k in refs])
        if len(jtc):
            worst = max(worst, float(np.max(np.abs(pts[:len(jtc)] - jtc))))
            jtc_ok &= np.array_equal(pts[:len(jtc)], jtc)
        timing_ok &= job['start_frame'] == e['frame'] + lead
        if job['kind'] == 'motion':
            ev = events.get(job['token'])
            timing_ok &= bool(ev and ev['decided_frame'] == e['frame'] and ev['frame'] == job['start_frame'])
    checks['jobs_recomputed_bitwise_from_logged_inputs'] = recompute_ok
    checks['decided_at_plc_frame_started_after_lead'] = timing_ok
    checks['jtc_received_the_job_points'] = jtc_ok
    motion_jobs = [(f, t) for f, t in issued if not t.startswith('FAULT_HOLD:')]
    bounds = {f: (t, motion_jobs[i + 1][0] if i + 1 < len(motion_jobs) else None) for i, (f, t) in enumerate(motion_jobs)}
    instrument_ok, current = True, None
    for a in gz(folder / 'handling_physics_witnesses.jsonl.gz'):
        f = a['frame']
        if f - 1 in bounds:  # the instrument row of frame F is read before F's scan; the job shows from F + 1
            current = bounds[f - 1][0]
        if current is not None:
            instrument_ok &= a['robot']['motion_token'] == current
    checks['instrument_reports_job_token'] = instrument_ok and bool(motion_jobs)
    return {'passed': all(checks.values()), 'checks': checks, 'plc_scans': len(plc), 'forwarded': len(cmds),
            'jobs': len(issued), 'expected_jobs': len(expected), 'max_job_vs_jtc_reference_rad': worst,
            'interpreter': sys.executable, 'numpy': np.__version__,
            'auditor_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('folder', type=Path)
    p.add_argument('--client-trace', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    try:
        result = audit(a.folder, a.client_trace)
    except Exception as exc:
        import traceback
        result = {'passed': False, 'error': repr(exc), 'traceback': traceback.format_exc()}
    a.output.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'traceback'}, indent=2))
    raise SystemExit(0 if result['passed'] else 1)


if __name__ == '__main__':
    main()
