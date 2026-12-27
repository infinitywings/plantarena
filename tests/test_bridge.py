"""Cross-domain assembly, parameter provenance, evidence and comparison invariants."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from sim.profile_demo import bridge as b

CHECKED = b.base.ROOT/'docs/evidence/plantarena-checked-20261222'
DATA = b.base.ROOT/'outputs/plantarena_bridge_20261222/comparison01'
MONITOR = b.base.HERE/'rolling_monitor.py'
PROTOCOL = 'df9dab37d6e4170fe9728c2bfcaa727b47c94380f7ddecb09f08cc55cdb21d0a'


class Assembly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chinese = b.read(CHECKED/'check_user/plan01.json')['brief']
        cls.candidate = b.plan(dict(brief=cls.chinese, alternatives=True, threshold=Decimal('.63')))

    def test_original_writing_and_exact_flow_at_all_boundaries(self):
        record = self.candidate
        self.assertEqual(record['scheduled'], 6)
        self.assertEqual(record['request']['brief'], self.chinese)
        rewrite, = record['conversion']['rewrites']
        self.assertEqual(self.chinese[rewrite['start']:rewrite['end']], '每秒 4.137 升')
        for branch, cells in record['executable'].items():
            self.assertEqual(set(cells), {'base', 'capacity_m3_8', 'capacity_m3_16'})
            for item in cells.values():
                self.assertEqual(item['profile']['objects']['manifest']['backend'], b.base.water.BACKEND)
                nodes = {n['id']: n for n in item['typed_graph']['nodes']}
                self.assertEqual(nodes['CUSTOMER']['parameters']['demand'], {'value': .004137, 'unit': 'm3/s'})
                self.assertEqual(item['profile']['objects']['defense']['threshold'], .63)
                self.assertEqual(item['typed_graph']['reserve_join'], branch)
        a = record['executable']['downstream']['base']['typed_graph']
        z = record['executable']['upstream']['base']['typed_graph']
        self.assertEqual(a['nodes'], z['nodes'])
        self.assertEqual([k['id'] for k, j in zip(a['links'], z['links']) if k != j], ['RESERVE_PIPE'])
        self.assertEqual(a['control'], z['control'])

    def test_unambiguous_placement_survives_normalization(self):
        for phrase, value in [('The reserve joins upstream of the filter.', 'upstream'),
                              ('Backup enters after the filter.', 'downstream'),
                              ('备用水源接在过滤器前。', 'upstream')]:
            with self.subTest(phrase=phrase):
                a = b.plan(dict(brief='Water delivery. '+phrase))
                self.assertEqual(a['joins'], [value])
                self.assertEqual(a['placement_origin'], 'brief')
        for brief in ('Water delivery. The reserve joins before the filter.',
                      'Water delivery. Where should the backup connect?',
                      'Water delivery. The reserve joins before the filter or after it.'):
            self.assertEqual(b.plan(dict(brief=brief, reserve_join='downstream'))['status'], 'needs_input')

    def test_refusals_preserve_the_intent(self):
        for text, expected in [('Water treatment anomaly detection', 'needs_input'),
                               ('Water quality monitoring', 'unsupported'),
                               ('Water delivery. No supply pump.', 'unsupported'),
                               ('Water delivery. Approximate customer demand of 4 liters per second.', 'needs_input'),
                               ('Water delivery. Estimated demand is 4 L/s.', 'needs_input'),
                               ('Water delivery. I think demand is 3.7 L/s.', 'needs_input'),
                               ('Water delivery. The reserve joins before the filter and after it.', 'needs_input')]:
            with self.subTest(text=text):
                self.assertEqual(b.plan(dict(brief=text))['status'], expected)

    def test_rewrites_and_graph_cannot_be_resealed(self):
        for key in ('span', 'rate', 'edge', 'candidate'):
            with self.subTest(key=key):
                record = deepcopy(self.candidate)
                entry = record['conversion']['rewrites'][0]
                if key == 'span':
                    entry['start'] -= 1
                elif key == 'rate':
                    entry['proof']['decimal_m3_s'] = '0.004'
                elif key == 'edge':
                    record['executable']['upstream']['base']['typed_graph']['links'][3]['to'] = 'MANIFOLD'
                else:
                    record['executable']['downstream'].pop('capacity_m3_8')
                record['plan_id'] = b.identity({k: v for k, v in record.items() if k != 'plan_id'})
                with self.assertRaises(ValueError):
                    b.approve(record)

    def test_archived_handoff_needs_its_original_manifest(self):
        a = b.plan(dict(brief='Robot handoff of 3 packages', delay_generation=2, hold_s=15, seed=207))
        self.assertEqual(a['joins'], ['handoff'])
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            b.put(path/'manifest.json', {})
            for kw in ({}, dict(live_robot=True, portable=True), dict(recorded=path, recorded_sha256='0'*64)):
                with self.assertRaises(ValueError):
                    b.evaluate(a, MONITOR, path/'unused', **kw)
            self.assertFalse((path/'unused').exists())

    def test_failure_counts_both_structures(self):
        record = b.plan(dict(brief='Water delivery', reserve_join='both'))
        with tempfile.TemporaryDirectory() as root, \
             patch.object(b.base, 'node_runtime', return_value=(str(MONITOR), {'sha256': b.digest(MONITOR)})), \
             patch.object(b.base.water, 'run_arm', side_effect=RuntimeError('acquisition failed')), \
             patch.object(b.reserve_study, 'run_arm', side_effect=RuntimeError('acquisition failed')), \
             patch.object(b.base.gateway, 'evaluate') as detector:
            path = Path(root)/'negative'
            result = b.evaluate(record, MONITOR, path)
            self.assertEqual(result['status'], 'incomplete', result)
            self.assertEqual(result['scheduled'], 2)
            self.assertEqual(result['completed'], 0)
            self.assertFalse(result['structural_contrasts'][0]['available'])
            self.assertFalse(result['comparison_available'])
            self.assertEqual(b.verify(path, result['receipt_sha256']), result)
            detector.assert_not_called()

    def test_detector_mismatch_blocks_structural_claim(self):
        a = dict(status='verified', key='base', comparison_available=True, detector_sha256='1'*64)
        z = dict(a, detector_sha256='2'*64)
        with self.assertRaises(ValueError):
            b.structural_comparison(a, z)
        z['comparison_available'] = False
        self.assertFalse(b.structural_comparison(a, z)['available'])

    def test_decimal_plan_and_overrides(self):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root)/'plan.json'
            b.put(file, self.candidate)
            a = b.read_plan(file, b.digest(file))
            self.assertEqual(a, self.candidate)
            with self.assertRaises(ValueError):
                b.command(['evaluate', '--plan', str(file), '--plan-sha256', b.digest(file),
                           '--reserve-join', 'downstream', '--detector', str(MONITOR), '--output', 'never'], True)
            text = file.read_text(encoding='utf-8').replace('0.004137,', '0.004137000000000000001,')
            self.assertIn('0.004137000000000000001', text)
            file.write_text(text, encoding='utf-8')
            with self.assertRaises(ValueError):
                b.read_plan(file, b.digest(file))


@unittest.skipUnless((DATA.parent/'comparison02/middle-outcome.json').exists(), 'Optional research evidence')
class HostEvidence(unittest.TestCase):
    def test_recheck_without_producer(self):
        self.assertEqual(b.digest(DATA/'protocol.json'), PROTOCOL)
        current = DATA.parent/'comparison02'
        self.assertEqual(b.sources(), b.read(current/'protocol.json')['sources'])
        pin = b.read(current/'middle-outcome.json')['receipt_sha256']
        with patch.object(b.base.subprocess, 'Popen', side_effect=AssertionError('process')), \
             patch.object(b.base.water, 'engine_path', side_effect=AssertionError('engine')):
            report = b.verify(current/'middle', pin)
        self.assertTrue(report['verified'] and report['comparison_available'])
        self.assertEqual(report['completed'], 2)
        self.assertTrue(report['structural_contrasts'][0]['available'])
        self.assertFalse(report['admitted'])

    def test_both_readers_veto_backflow(self):
        folder = DATA.parent/'comparison02/translated'
        row, = [row for row in b.read(folder/'results.json')['cells'] if row['status'] == 'withheld']
        self.assertEqual((row['join'], row['key']), ('upstream', 'capacity_m3_8'))
        self.assertEqual(row['reasons']['case'], dict(producer=['BACKFLOW'], reader=['BACKFLOW']))
        self.assertFalse(list((folder/'upstream/capacity_m3_8').rglob('scores.json')))


if __name__ == '__main__':
    unittest.main()
