"""M1e-a process changes A and B (docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md): partial results, readers, short check."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from setup import audit_boundary_sink as boundary_reader
from setup import audit_dry_plc_trace as dry_reader
from setup import audit_filled_grip as grip_reader
from setup import audit_native_recording as recording_reader
from setup import audit_robot_cycle as cycle_reader
from setup import run_result
from setup import short_check_verdict as short
from sim.materialflow import partial_result

ROOT = Path(__file__).resolve().parents[1]
ERROR = 'DryPLCDivergence(\'{"frame": 396306, "block": "C", "identity_fault": "unknown_code", "value": 2010, "plc_id_fault": [1, 2010], "safe_latched": 1}\')'
DIVERGENCE = '{"frame": 396306, "block": "C", "identity_fault": "unknown_code", "value": 2010, "plc_id_fault": [1, 2010], "safe_latched": 1}'


def partial_record(**extra):
    out = partial_result.build_partial({'case': 'nominal', 'error': 'x'}, {'samples': 3, 'robot': 1}, {'robot': 'RuntimeError()'},
                                       error=ValueError('boom'), frame=12, tick=60, sim_s=.1)
    out.update(extra)
    return out


class Folder:
    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        return Path(self.tmp.name)

    def __exit__(self, *exc):
        self.tmp.cleanup()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


class PartialResultWriter(unittest.TestCase):
    def test_schema_shared_with_readers(self):
        self.assertEqual(partial_result.SCHEMA, run_result.SCHEMA)
        self.assertEqual(partial_result.NAME, run_result.PARTIAL_NAME)

    def test_strict_evaluation_propagates(self):
        with self.assertRaises(ZeroDivisionError):
            partial_result.evaluate_fields({'a': lambda: 1, 'b': lambda: 1 / 0}, strict=True)

    def test_fault_evaluation_records_each_failure(self):
        values, unavailable = partial_result.evaluate_fields({'a': lambda: 1, 'b': lambda: 1 / 0, 'c': lambda: 'x'}, strict=False)
        self.assertEqual(values, {'a': 1, 'c': 'x'})
        self.assertEqual(list(unavailable), ['b'])
        self.assertIn('ZeroDivisionError', unavailable['b'])

    def test_build_marks_incomplete(self):
        p = partial_record()
        self.assertIs(p['complete'], False)
        self.assertIs(p['component_expectation_met'], False)
        self.assertIs(p['whole_testbed_qualified'], False)
        self.assertNotIn('error', p)
        self.assertEqual(p['fault']['type'], 'ValueError')
        self.assertEqual((p['fault']['frame'], p['fault']['tick'], p['last_frame'], p['final_sim_s']), (12, 60, 12, .1))
        self.assertEqual(p['unavailable_fields'], {'robot': 'RuntimeError()'})

    def test_fault_path_writes_partial_and_never_result_json(self):
        with Folder() as f:
            path = partial_result.write_partial(f, partial_record())
            self.assertEqual(path.name, 'result_partial.json')
            self.assertFalse((f / 'result.json').exists())
            self.assertIs(json.loads(path.read_text())['complete'], False)

    def test_write_refusals(self):
        with Folder() as f:
            with self.assertRaises(ValueError):
                partial_result.write_partial(f, partial_record(), name='result.json')
            with self.assertRaises(ValueError):
                partial_result.write_partial(f, {**partial_record(), 'complete': True})
            with self.assertRaises(ValueError):
                partial_result.write_partial(f, {k: v for k, v in partial_record().items() if k != 'fault'})
            (f / 'result.json').write_text('{}')
            with self.assertRaises(ValueError):
                partial_result.write_partial(f, partial_record())
            self.assertFalse((f / 'result_partial.json').exists())


class DriverSource(unittest.TestCase):
    def setUp(self):
        self.source = (ROOT / 'sim/materialflow/native_robot_cycle.py').read_text(encoding='utf-8')

    def test_result_json_only_on_the_success_path(self):
        self.assertEqual(self.source.count("write('result.json'"), 1)
        success = self.source.index("write('result.json'")
        fault = self.source.index("result['error']=repr(exc);write('failure.json',result)")
        self.assertLess(success, fault)
        self.assertLess(self.source.index('evaluate_fields(result_fields(),strict=True)'), success)

    def test_fault_path_writes_partial_after_failure(self):
        fault = self.source.index("result['error']=repr(exc);write('failure.json',result)")
        end = self.source.index('finally:', fault)
        block = self.source[fault:end]
        self.assertIn('evaluate_fields(result_fields(),strict=False)', block)
        self.assertIn('partial_result.write_partial(args.output', block)
        self.assertIn('partial_result_error.txt', block)


class LoadRunResult(unittest.TestCase):
    def test_complete_run_unchanged(self):
        with Folder() as f:
            write(f / 'result.json', {'final_sim_s': 1.0})
            r, partial = run_result.load_run_result(f)
            self.assertEqual(r, {'final_sim_s': 1.0})
            self.assertIsNone(partial)

    def test_refuses_neither_and_names_failure(self):
        with Folder() as f:
            write(f / 'failure.json', {'error': ERROR})
            with self.assertRaises(run_result.RunRefused) as ctx:
                run_result.load_run_result(f)
            self.assertIn('no result.json and no result_partial.json', str(ctx.exception))
            self.assertIn('DryPLCDivergence', str(ctx.exception))

    def test_refuses_both(self):
        with Folder() as f:
            write(f / 'result.json', {})
            write(f / 'result_partial.json', partial_record())
            with self.assertRaises(run_result.RunRefused):
                run_result.load_run_result(f)

    def test_refuses_malformed_partial(self):
        with Folder() as f:
            write(f / 'result_partial.json', {**partial_record(), 'partial_result_schema': 'other'})
            with self.assertRaises(run_result.RunRefused):
                run_result.load_run_result(f)

    def test_partial_span_and_unavailable_fields(self):
        with Folder() as f:
            write(f / 'result_partial.json', partial_record())
            r, span = run_result.load_run_result(f)
            self.assertEqual(span['last_sim_s'], .1)
            self.assertFalse(span['reconstructed'])
            self.assertEqual(r['samples'], 3)
            with self.assertRaises(run_result.FieldUnavailable):
                r['robot']
            with self.assertRaises(run_result.FieldUnavailable):
                r.get('robot')
            self.assertIsNone(r.get('absent'))


class ThreeValued(unittest.TestCase):
    def missing(self):
        raise run_result.FieldUnavailable('x')

    def test_judge(self):
        self.assertIs(run_result.judge(lambda: 1), True)
        self.assertIs(run_result.judge(lambda: 0), False)
        self.assertIsNone(run_result.judge(self.missing))

    def test_both(self):
        self.assertIs(run_result.both(False, self.missing), False)
        self.assertIs(run_result.both(True, lambda: False), False)
        self.assertIsNone(run_result.both(True, self.missing))
        self.assertIsNone(run_result.both(None, lambda: True))
        self.assertIs(run_result.both(True, lambda: True), True)

    def test_stream_end(self):
        dt = 1 / 120
        self.assertTrue(run_result.stream_end_ok(120, {'final_sim_s': 1.0}, dt, None))
        self.assertFalse(run_result.stream_end_ok(119, {'final_sim_s': 1.0}, dt, None))
        self.assertTrue(run_result.stream_end_ok(119, {'final_sim_s': 1.0}, dt, {}))
        self.assertFalse(run_result.stream_end_ok(118, {'final_sim_s': 1.0}, dt, {}))

    def test_nested_verdict(self):
        self.assertIs(run_result.nested_verdict({'passed': True}), True)
        self.assertIs(run_result.nested_verdict({'complete': False, 'span_checks_passed': False, 'passed': False}), False)
        self.assertIsNone(run_result.nested_verdict({'complete': False, 'span_checks_passed': True, 'not_judged': ['x'], 'passed': False}))
        self.assertIs(run_result.nested_verdict({'complete': False, 'span_checks_passed': True, 'not_judged': [], 'passed': False}), True)

    def test_finish_complete_unchanged(self):
        report = {'checks': {'a': True}, 'passed': True}
        self.assertEqual(run_result.finish(dict(report), None, endpoint=('a',)), report)

    def test_finish_partial(self):
        span = {'fault': {'error': 'e'}, 'last_sim_s': 5.0, 'unavailable_fields': {'robot': 'x'}, 'reconstructed': True}
        out = run_result.finish({'checks': {'a': True, 'b': None, 'end': False}, 'passed': True}, span, endpoint=('end',))
        self.assertEqual(out['checks'], {'a': True, 'b': None})
        self.assertEqual(out['endpoint_checks'], {'end': False})
        self.assertEqual(out['not_judged'], ['b'])
        self.assertIs(out['span_checks_passed'], True)
        self.assertIs(out['passed'], False)
        self.assertIs(out['complete'], False)
        self.assertEqual(out['overall'], 'FAIL')
        self.assertEqual(out['judged_span_s'], [0., 5.0])
        self.assertEqual(out['unavailable_fields'], ['robot'])
        self.assertIs(out['reconstructed_partial'], True)


class ReaderRefusals(unittest.TestCase):
    """Every revised reader refuses a run with neither result file and reports no criteria."""

    def folder(self, f):
        write(f / 'manifest.json', {})
        write(f / 'native_recording.json', {})
        write(f / 'failure.json', {'error': ERROR})
        return f

    def test_dry_plc(self):
        with Folder() as f:
            out = dry_reader.audit(self.folder(f))
            self.assertEqual((out['passed'], out['complete']), (False, False))
            self.assertIn('no result.json and no result_partial.json', out['reason'])

    def test_boundary_cycle_recording_raise(self):
        with Folder() as f:
            self.folder(f)
            for reader in (boundary_reader, cycle_reader, recording_reader):
                with self.subTest(reader=reader.__name__), self.assertRaises(run_result.RunRefused):
                    reader.audit(f)

    def test_filled_grip(self):
        with Folder() as f:
            out = grip_reader.audit(self.folder(f))
            self.assertEqual((out['passed'], out['complete'], out['checks']), (False, False, {}))

    def test_dose_writes_refusal(self):
        with Folder() as f:
            self.folder(f)
            proc = subprocess.run([sys.executable, str(ROOT / 'setup/audit_dose_coupling.py'), str(f), '--output', str(f / 'dose.json')],
                                  capture_output=True, text=True, cwd=ROOT, env={**__import__('os').environ, 'PYTHONPATH': str(ROOT)})
            self.assertEqual(proc.returncode, 1, proc.stderr)
            out = json.loads((f / 'dose.json').read_text())
            self.assertEqual((out['passed'], out['complete'], out['checks']), (False, False, {}))

    def test_gate_c_refuses_old_incomplete_evidence(self):
        with Folder() as f:
            write(f / 'case/manifest.json', {'plan': {'native_line': {'program': 'p', 'start_s': 0}}})
            write(f / 'evidence/evidence.json', {'complete': False, 'reason': 'incomplete run'})
            (f / 'client.jsonl').write_text('')
            proc = subprocess.run([sys.executable, str(ROOT / 'setup/audit_gate_c.py'), str(f / 'case'), '--client-trace', str(f / 'client.jsonl'),
                                   '--evidence', str(f / 'evidence'), '--output', str(f / 'out.json')], capture_output=True, text=True, cwd=ROOT,
                                  env={**__import__('os').environ, 'PYTHONPATH': str(ROOT)})
            self.assertEqual(proc.returncode, 1, proc.stderr)
            out = json.loads((f / 'out.json').read_text())
            self.assertEqual((out['passed'], out['complete'], out['reason']), (False, False, 'incomplete run'))

    def test_gate_c_reads_partial_evidence(self):
        source = (ROOT / 'setup/audit_gate_c.py').read_text(encoding='utf-8')
        self.assertIn("meta.get('complete') is False and not meta.get('partial_result')", source)
        evidence = (ROOT / 'setup/gate_c_evidence.py').read_text(encoding='utf-8')
        self.assertIn('complete=False, partial_result=True', evidence)


class ReReadAmendments(unittest.TestCase):
    """Two reader reads found unguarded by the complete_v1 re-read (process doc, amendment 1)."""

    def test_filling_sink_exits_need_physical_items(self):
        source = (ROOT / 'setup/audit_native_filling.py').read_text(encoding='utf-8')
        self.assertIn("try:physical=result['physical_items']", source)
        self.assertIn('except FieldUnavailable:physical={}', source)
        self.assertIn("judge(lambda:witness_ok and custody.items==result['physical_items'])", source)

    def test_q502_exchanges_from_partial_result_field(self):
        source = (ROOT / 'setup/audit_cycle_q502.py').read_text(encoding='utf-8')
        self.assertIn("else r['scrap_tray_exchanges']) if m.get('scrap_tray_exchange') else None", source)

    def test_driver_writes_side_files_on_the_fault_path(self):
        source = (ROOT / 'sim/materialflow/native_robot_cycle.py').read_text(encoding='utf-8')
        fault = source.index("result['error']=repr(exc);write('failure.json',result)")
        self.assertIn('try:write_side_files()', source[fault:source.index('finally:', fault)])


class DryDivergence(unittest.TestCase):
    fault = {'error': ERROR, 'frame': 396306}

    def test_matching_divergence(self):
        self.assertTrue(dry_reader.divergence_is_fault(DIVERGENCE, self.fault, 396306))
        self.assertTrue(dry_reader.divergence_is_fault(json.loads(DIVERGENCE), self.fault, 396306))

    def test_mismatches(self):
        self.assertFalse(dry_reader.divergence_is_fault(None, self.fault, 396306))
        self.assertFalse(dry_reader.divergence_is_fault(DIVERGENCE, self.fault, 396305))
        self.assertFalse(dry_reader.divergence_is_fault(DIVERGENCE.replace('2010', '2011'), self.fault, 396306))
        self.assertFalse(dry_reader.divergence_is_fault(DIVERGENCE, {'error': 'no record', 'frame': 396306}, 396306))
        self.assertFalse(dry_reader.divergence_is_fault(DIVERGENCE, {**self.fault, 'frame': 1}, 396306))


class Launcher(unittest.TestCase):
    def test_order_count_parameter(self):
        source = (ROOT / 'setup/launch_m1ea_20261204.ps1').read_text(encoding='utf-8')
        self.assertIn('[int]$OrderCount=20', source)
        self.assertIn("'--order-count',[string]$OrderCount", source)
        self.assertNotIn("'--order-count','20'", source)
        self.assertIn('$Sfx=if($OrderCount -ne 20)', source)

    def test_verdict_reads_the_files_the_audit_step_writes(self):
        source = (ROOT / 'setup/launch_m1ea_20261204.ps1').read_text(encoding='utf-8')
        for name, file, kind in short.READERS + (('d3', 'diag_d3_feedforward.json', 'output'),):
            stem = file.split('/')[0]
            with self.subTest(file=file):
                self.assertIn('"$R/' + stem + '"', source)
        frozen = (ROOT / 'setup/run_frozen_audit.py').read_text(encoding='utf-8')
        self.assertIn("output/'readback.json'", frozen)
        self.assertIn("output/'receipt.json'", frozen)

    def test_short_check_defaults(self):
        source = (ROOT / 'setup/short_check_m1ea.ps1').read_text(encoding='utf-8')
        self.assertIn('[int]$OrderCount=2', source)
        self.assertIn('setup/short_check_verdict.py', source)


class ShortCheckVerdict(unittest.TestCase):
    def readers(self, r, **override):
        for name, file, kind in short.READERS:
            data = {'checks': {'a': True}, 'passed': True}
            if name == 'cycle':
                data = {'checks': {'a': True, 'admitted_not_development_run': False}, 'passed': False}
            if kind == 'output':
                data = {}
            if kind == 'evidence':
                data = {'complete': True}
            write(r / file, override.get(name, data))

    def test_pass(self):
        with Folder() as f:
            write(f / 'attempt/result.json', {'component_expectation_met': True, 'component_endpoint': True, 'final_sim_s': 900.0})
            self.readers(f / 'readers')
            v = short.verdict(f / 'attempt', f / 'readers')
            self.assertTrue(v['passed'], v['lines'])
            self.assertFalse(v['whole_testbed_qualified'])

    def test_partial_run_fails(self):
        with Folder() as f:
            write(f / 'attempt/result_partial.json', partial_record())
            write(f / 'attempt/failure.json', {'error': 'x'})
            self.readers(f / 'readers')
            v = short.verdict(f / 'attempt', f / 'readers')
            self.assertFalse(v['passed'])
            self.assertIn('partial result', v['lines'][0]['detail'])

    def test_failed_check_and_missing_reader(self):
        with Folder() as f:
            write(f / 'attempt/result.json', {'component_expectation_met': True, 'component_endpoint': True, 'final_sim_s': 900.0})
            self.readers(f / 'readers', dose={'checks': {'D4': False}, 'passed': False})
            (f / 'readers/boundary_readback.json').unlink()
            v = {row['name']: row for row in short.verdict(f / 'attempt', f / 'readers')['lines']}
            self.assertFalse(v['dose']['passed'])
            self.assertFalse(v['boundary']['passed'])
            self.assertTrue(v['cycle']['passed'])

    def test_exception_only_for_declared_check(self):
        with Folder() as f:
            write(f / 'attempt/result.json', {'component_expectation_met': True, 'component_endpoint': True, 'final_sim_s': 900.0})
            self.readers(f / 'readers', wet={'checks': {'admitted_not_development_run': False}, 'passed': False})
            v = {row['name']: row for row in short.verdict(f / 'attempt', f / 'readers')['lines']}
            self.assertFalse(v['wet']['passed'])

    def test_incomplete_reader_output_fails(self):
        with Folder() as f:
            write(f / 'attempt/result.json', {'component_expectation_met': True, 'component_endpoint': True, 'final_sim_s': 900.0})
            self.readers(f / 'readers', ros2={'complete': False, 'reason': 'x', 'checks': {'a': True}, 'passed': True})
            v = {row['name']: row for row in short.verdict(f / 'attempt', f / 'readers')['lines']}
            self.assertFalse(v['ros2']['passed'])


class Reconstruction(unittest.TestCase):
    def setUp(self):
        from setup import reconstruct_partial_result as recon
        self.recon = recon

    def test_retainer_replay_is_the_driver_record_format(self):
        events = {'A': [{'event': 'physical_retention_engaged', 'frame': 5, 'body_id': 'A000', 'lid_id': 'LA000', 'joint_path': 'j', 'compression_frames': 49, 'unload_N': .1},
                        {'event': 'native_joint_break', 'frame': 9, 'lid_id': 'LA000', 'body_id': 'A000', 'joint_path': 'j'}]}
        self.assertEqual(self.recon.replay_retainers(events),
                         {'A': {'LA000': {'body_id': 'A000', 'joint_path': 'j', 'formed_frame': 5, 'broken': True, 'broken_frame': 9}}})

    def test_fillers_from_state_events(self):
        events = {'A': [{'tick': 1, 'event': 'state', 'from': 'IDLE', 'to': 'CLAMP', 'item_id': 'A000'},
                        {'tick': 2, 'event': 'state', 'from': 'UNCLAMP', 'to': 'DONE', 'item_id': 'A000'},
                        {'tick': 3, 'event': 'state', 'from': 'DONE', 'to': 'IDLE', 'item_id': None},
                        {'tick': 4, 'event': 'state', 'from': 'IDLE', 'to': 'CLAMP', 'item_id': 'A001'}]}
        self.assertEqual(self.recon.fillers_from_events(events),
                         {'A': {'state': 'CLAMP', 'completed': {'A000': {'tick': 2, 'reported_load_kg': None}}}})

    def test_mirror_links_and_refuses_a_top_level_result(self):
        with Folder() as f:
            write(f / 'src/native_line/result.json', {})
            write(f / 'src/trace.json', {})
            self.assertEqual(sum(self.recon.mirror(f / 'src', f / 'dst')), 2)
            self.assertTrue((f / 'dst/native_line/result.json').exists())
            write(f / 'src/result.json', {})
            with self.assertRaises(ValueError):
                self.recon.mirror(f / 'src', f / 'dst2')

    def test_unavailable_list_matches_declaration(self):
        doc = (ROOT / 'docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md').read_text(encoding='utf-8')
        declared = set(doc[doc.index('Declared unavailable'):doc.index('**Reporting caveats:**')].replace('`', ' ').replace(',', ' ').split())
        undeclared = {k for k in self.recon.UNAVAILABLE if k not in declared}
        self.assertEqual(undeclared, {'actual_robot_handling_observed', 'boundary_first_dock_full_tick'})


if __name__ == '__main__':
    unittest.main()
