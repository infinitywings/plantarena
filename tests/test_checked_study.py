"""Public checked entry point, offline regressions and negative controls."""
import contextlib
from copy import deepcopy
from decimal import Decimal
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from sim.profile_demo import checked_study as cli


ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN = ROOT/'outputs/plantarena_checked_20261222/campaign01'
PROTOCOL = ROOT/'docs/evidence/plantarena-checked-20261222/protocol.json'
CHECKED = 'e7d535f1c39038db6ee4c1a4d754acbc5a95f59bf7a1514e0f46cc4c0e9d4f63'
RECEIPT = 'd97a590f125093b68f3e465d499a5770f166da9bb201343da4dc5d28d3943b96'
DETECTOR = cli.HERE/'rolling_monitor.py'
BRIEF = 'Water delivery through a filter. Tank capacity is unknown. Customer demand is unknown.'


class Checked(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def command(self, expected, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = cli.main([str(a) for a in args], portable=True)
        self.assertEqual(code, expected, stream.getvalue())
        return json.loads(stream.getvalue())

    def test_five_assumptions_and_source(self):
        request = self.root/'brief.txt'
        request.write_text(BRIEF, encoding='utf-8-sig')
        p = self.root/'review.json'
        m = self.command(0, 'plan', '--brief-file', request, '--alternatives', '--output', p)
        record = cli.read_plan(p, m['plan_sha256'])
        self.assertEqual(len(record['profiles']), 5)
        self.assertEqual(len(record['intake']['explicit_unknowns']), 2)
        self.assertEqual(record['intake']['brief'], BRIEF)
        for profile in record['profiles'].values():
            self.assertEqual(profile['objects']['manifest']['backend'], cli.service.BACKEND)
        self.assertEqual(cli.digest(p), m['plan_sha256'])
        self.command(2, 'plan', '--brief', 'Water delivery', '--output', p)
        self.assertEqual(cli.digest(p), m['plan_sha256'])

    def test_ambiguity_or_unmodeled_service_never_starts_a_run(self):
        with patch.object(cli, 'evaluate', side_effect=AssertionError('launched')) as launch:
            for brief, code in [('Water treatment monitoring', 3), ('Water quality and chlorine', 4),
                                ('Water and robot handoff monitoring', 3)]:
                self.command(code, 'evaluate', '--brief', brief, '--detector', DETECTOR,
                             '--output', self.root/'unused')
            launch.assert_not_called()

    def test_byte_override_and_sub_float_edits(self):
        file = self.root/'frozen.json'
        record = cli.plan(dict(brief='Water delivery', demand_lps=Decimal('3.91137')))
        cli.put(file, record)
        h = cli.digest(file)
        self.command(2, 'evaluate', '--plan', file, '--plan-sha256', h, '--threshold', '.4',
                     '--detector', DETECTOR, '--output', self.root/'unused')
        with self.assertRaises(ValueError):
            cli.read_plan(file, '0'*64)
        text = file.read_text(encoding='utf-8')
        self.assertIn('0.00391137', text)
        file.write_text(text.replace('0.00391137,', '0.00391137000000000001,'), encoding='utf-8')
        self.assertNotEqual(cli.digest(file), h)
        with self.assertRaises(ValueError):
            cli.read_plan(file, cli.digest(file))

    def test_robot_requires_source_opt_in(self):
        record = cli.plan(dict(brief='Robot handoff of 3 packages', hold_s=15, delay_generation=2, seed=207))
        self.assertEqual(cli.approved(record)['domain'], 'robot')
        target = self.root/'unused'
        for kw in ({}, dict(live_robot=True, portable=True), dict(recorded=self.root),
                   dict(recorded_sha256='0'*64)):
            with self.assertRaises(ValueError):
                cli.evaluate(record, DETECTOR, target, **kw)
        cli.put(self.root/'manifest.json', {})
        with self.assertRaisesRegex(ValueError, 'manifest'):
            cli.evaluate(record, DETECTOR, target, recorded=self.root, recorded_sha256='0'*64)
        self.assertFalse(target.exists())

    def test_example_is_exclusive(self):
        dest = self.root/'own.py'
        self.command(0, 'example', '--output', dest)
        self.assertEqual(cli.digest(dest), cli.digest(DETECTOR))
        self.command(2, 'example', '--output', dest)

    def test_partial_acquisition_remains_in_denominator(self):
        record = cli.plan(dict(brief=BRIEF, alternatives=True))
        out = self.root/'partial'
        with patch.object(cli, 'node_runtime', return_value=(str(DETECTOR), {'sha256': cli.digest(DETECTOR)})), \
             patch.object(cli.water, 'run_arm', side_effect=RuntimeError('test failure')) as run, \
             patch.object(cli.gateway, 'evaluate') as detector:
            result = cli.evaluate(record, DETECTOR, out)
        self.assertEqual((run.call_count, result['scheduled'], result['completed']), (5, 5, 0))
        detector.assert_not_called()
        self.assertEqual(cli.verify(out, result['receipt_sha256'])['status'], 'incomplete')
        self.assertFalse(result['verified'] or result['comparison_available'] or result['all_eligible'])

    def test_invalid_second_arm_blocks_both_participants(self):
        record = cli.plan(dict(brief='Water delivery'))
        cell, = record['intake']['candidates']
        pair = self.root/'pair'
        with patch.object(cli.water, 'run_arm', return_value={}), \
             patch.object(cli, 'hydraulics', return_value={'reference': {'valid': True}, 'case': {'valid': False}}), \
             patch.object(cli.gateway, 'evaluate') as score:
            cli.acquire(self.root, cell, record['profiles']['base'], {'normal_control': False}, DETECTOR, None)
        score.assert_not_called()
        self.assertTrue((pair/'backend.json').exists())
        self.assertFalse((pair/'judge-input.json').exists())


@unittest.skipUnless((CAMPAIGN/'precision/receipt.json').is_file(), 'Optional native study on research host')
class OriginalEvidence(unittest.TestCase):
    def test_offline_review_only(self):
        self.assertEqual(cli.digest(cli.HERE/'checked_study.py'), CHECKED)
        self.assertEqual(cli.sources(), cli.read(PROTOCOL)['sources'])
        with patch.object(cli.subprocess, 'Popen', side_effect=AssertionError('subprocess')), \
             patch.object(cli.water, 'engine_path', side_effect=AssertionError('engine')), \
             patch.object(cli.gateway, 'evaluate', side_effect=AssertionError('detector')):
            result = cli.verify(CAMPAIGN/'precision', RECEIPT)
        row, = result['cells']
        self.assertEqual(row['decisions'], 7080)
        self.assertEqual(row['service']['silent_s'], 1033)
        self.assertFalse(result['admitted'])
        self.assertIsNone(result['formal_rank'])

    def test_modified_evidence_fails_after_resealing(self):
        for path, edit in (
            ('base/pair/reference/scores.json', lambda x: x[300].__setitem__(2, 1.)),
            ('base/pair/backend.json', lambda x: x['reference'].update(engine_sha256='0'*64)),
            ('execution.json', lambda x: x.update(source=cli.REPLAY)),
            ('results.json', lambda x: x.update(admitted=True)),
        ):
            with self.subTest(path=path), tempfile.TemporaryDirectory() as scratch:
                root = Path(scratch)/'copy'
                shutil.copytree(CAMPAIGN/'precision', root)
                obj = deepcopy(cli.read(root/path))
                edit(obj)
                (root/path).write_text(json.dumps(obj), encoding='utf-8')
                with self.assertRaises(ValueError):
                    cli.verify(root, RECEIPT)
                receipt = root/'receipt.json'
                receipt.write_text(json.dumps(cli.inventory(root, 'receipt.json')), encoding='utf-8')
                with self.assertRaises(ValueError):
                    cli.verify(root, cli.digest(receipt))

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)/'copy'
            shutil.copytree(CAMPAIGN/'precision', root, ignore=shutil.ignore_patterns('hydraulic.bin'))
            with self.assertRaises(ValueError):
                cli.verify(root, RECEIPT)


if __name__ == '__main__':
    unittest.main()
