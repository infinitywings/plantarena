"""Short-check verdict: one PASS/FAIL line per reader (M1e-a process change A, 7 December 2026).

Declared in docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md section 4. The short check passes only when the run wrote
result.json (no failure.json) with component_expectation_met and component_endpoint true, and every reader of the audit
step passed with every check true. The one declared exception is the cycle reader's admitted_not_development_run, false by
design on --development-unadmitted runs. A partial result (result_partial.json) fails by construction.

    python setup/short_check_verdict.py <attempt folder> <readers folder> [--feedforward] [--output verdict.json]
"""
import argparse
import json
from pathlib import Path

DEVELOPMENT_EXCEPTION = {'cycle': {'admitted_not_development_run'}}
# name -> (file in the readers folder, kind); kind 'checks' = every check true (and passed), 'output' = the file exists
READERS = (
    ('cycle', 'cycle_audit/readback.json', 'checks'),
    ('recording', 'recording_audit/readback.json', 'checks'),
    ('ros2', 'ros2_readback.json', 'checks'),
    ('dry_plc_13a', 'dry_plc_readback.json', 'checks'),
    ('job', 'job_readback.json', 'checks'),
    ('wet', 'wet_readback.json', 'checks'),
    ('dose', 'dose_readback.json', 'checks'),
    ('gate_c_evidence', 'evidence/evidence.json', 'evidence'),
    ('gate_c_13b', 'gate_c_readback.json', 'checks'),
    ('boundary', 'boundary_readback.json', 'checks'),
    ('filler_head', 'filler_head.json', 'output'),
    ('filled_grip', 'filled_grip_readback.json', 'checks'),
)
RECEIPTS = {'cycle': 'cycle_audit/receipt.json', 'recording': 'recording_audit/receipt.json'}  # setup/run_frozen_audit.py layout


def judge_run(attempt):
    attempt = Path(attempt)
    if (attempt / 'result_partial.json').exists():
        return False, 'partial result (fault): ' + str(json.loads((attempt / 'result_partial.json').read_text()).get('fault', {}).get('error'))
    if (attempt / 'failure.json').exists():
        return False, 'failure.json present: ' + str(json.loads((attempt / 'failure.json').read_text()).get('error'))
    if not (attempt / 'result.json').exists():
        return False, 'no result.json'
    r = json.loads((attempt / 'result.json').read_text())
    if r.get('component_expectation_met') is not True or r.get('component_endpoint') is not True:
        return False, 'component_expectation_met %r, component_endpoint %r' % (r.get('component_expectation_met'), r.get('component_endpoint'))
    return True, 'result.json: last shipment and endpoint hold met at %.3f s' % r['final_sim_s']


def judge_reader(readers, name, file, kind):
    path = Path(readers) / file
    if not path.exists():
        return False, 'no output ' + file
    if kind == 'output':
        return True, 'output written'
    data = json.loads(path.read_text())
    if data.get('complete') is False:
        return False, 'incomplete: ' + str(data.get('reason') or data.get('fault', {}).get('error'))
    if kind == 'evidence':
        return True, 'evidence complete'
    if 'error' in data:
        return False, 'reader error ' + str(data['error'])
    checks = data.get('checks')
    if not isinstance(checks, dict) or not checks:
        return False, 'no checks'
    allowed = DEVELOPMENT_EXCEPTION.get(name, set())
    failed = sorted(k for k, v in checks.items() if v is not True and k not in allowed)
    if failed:
        return False, 'failed checks ' + ', '.join(failed)
    excepted = sorted(k for k in allowed if checks.get(k) is not True)
    if not excepted and data.get('passed') is not True:
        return False, 'passed false'
    receipt = RECEIPTS.get(name)
    if receipt and (Path(readers) / receipt).exists() and json.loads((Path(readers) / receipt).read_text()).get('source_snapshot_unchanged') is not True:
        return False, 'reader source snapshot changed'
    return True, 'all checks true' + (' (declared development exception: %s)' % ', '.join(excepted) if excepted else '')


def verdict(attempt, readers, feedforward=False):
    lines = [('run',) + judge_run(attempt)]
    table = READERS + ((('d3_feedforward', 'diag_d3_feedforward.json', 'output'),) if feedforward else ())
    for name, file, kind in table:
        lines.append((name,) + judge_reader(readers, name, file, kind))
    return {'passed': all(ok for _, ok, _ in lines), 'lines': [{'name': n, 'passed': ok, 'detail': d} for n, ok, d in lines],
            'attempt': str(attempt), 'readers': str(readers), 'whole_testbed_qualified': False}


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('attempt', type=Path)
    p.add_argument('readers', type=Path)
    p.add_argument('--feedforward', action='store_true')
    p.add_argument('--output', type=Path)
    a = p.parse_args()
    v = verdict(a.attempt, a.readers, a.feedforward)
    for row in v['lines']:
        print('%s %-16s %s' % ('PASS' if row['passed'] else 'FAIL', row['name'], row['detail']))
    print('SHORT CHECK ' + ('PASS' if v['passed'] else 'FAIL'))
    if a.output:
        a.output.write_text(json.dumps(v, indent=2) + '\n')
    raise SystemExit(0 if v['passed'] else 1)


if __name__ == '__main__':
    main()
