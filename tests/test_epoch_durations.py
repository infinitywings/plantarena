"""No acquisition. Optional PLANTARENA_EPOCH_TRIAL must contain the first two closed arms."""
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1]/'setup/review_epoch_durations.py'
spec = importlib.util.spec_from_file_location('duration_reader', SCRIPT)
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)
ROOT = os.getenv('PLANTARENA_EPOCH_TRIAL')


class Arithmetic(unittest.TestCase):
    def test_strict_time_and_inventory(self):
        self.assertEqual(d.tick(721/60), 721)
        for value in (True, -1, .001, float('inf')):
            with self.assertRaises(ValueError):
                d.tick(value)
        for raw in ('{"x":0,"x":1}', '[1e700]', '[NaN]'):
            with self.assertRaises(ValueError):
                d.decode(raw)

    def test_backlog_and_ties(self):
        self.assertEqual(d.backlog([5,8,11],[5,8,11]),
                         dict(area_package_ticks=0, peak_packages=0, end_packages=0, last_clear_tick=None))
        self.assertEqual(d.backlog([5,8,11],[10,11,16]),
                         dict(area_package_ticks=13, peak_packages=2, end_packages=0, last_clear_tick=16))
        for delivered in ([10,8,16],[5,5,10],[5,8,d.HORIZON],[10,11]):
            with self.assertRaises(ValueError):
                d.backlog([5,8,11],delivered)

    def test_clear_and_propagate(self):
        def sample(births, exports):
            return dict(exports=exports, jobs=[dict(born=b,cycle=t-b) for b,t in zip(births,exports)])
        a = sample([0,7,12],[6,11,18])
        b = sample([0,6,16],[5,15,22])
        calendar, parts = d.calendar([5,12,20],a,b)
        self.assertEqual(calendar['new_misses'], [2,3])
        self.assertEqual([r['delta_area_package_ticks'] for r in parts], [-1,3,2])
        self.assertEqual([r['inherited_birth_shift'] for r in parts], [0,-1,4])
        self.assertEqual([r['own_cycle_shift'] for r in parts], [-1,5,0])

    def test_observed_stability_resets(self):
        cfg = dict(output_position_tolerance_m=.035, output_speed_tolerance_m_s=.03, stable_output_s=.5)
        def pose(v=0,held=False):
            return dict(held_objects=['body'] if held else [], process_complete=True, part_position=[0,0,0],
                        part_velocity=[v,0,0])
        stream = [(0,pose()),(29,pose(.03)),(30,pose()),(45,pose(held=True)),(46,pose()),(75,pose())]
        with self.assertRaises(ValueError):
            d.stable(stream, [0,0,0], cfg)
        self.assertEqual(d.stable(stream+[(78,pose())], [0,0,0], cfg), (46,78))

    def test_no_lookahead(self):
        series = [(1, dict(job_id='first', held_objects=[], part_position=[0,0,0])),
                  (61, dict(job_id='first', held_objects=['part'], part_position=[0,0,0]))]
        self.assertEqual(d.exposure(series, [1,61], [0,0,0], .035)[:3], [0,1,0])
        left, right = {1:[0.],3:[.4]}, {1:[0.],2:[.4]}
        self.assertIsNone(d.divergence(left,right,1,2))
        self.assertEqual(d.divergence(left,right,1,4),
                         dict(tick=2,ref_sample=1,case_sample=2,max_abs_rad=.4))
        with self.assertRaises(ValueError):
            d.divergence(left,right,0,2)

    def test_do_not_cross_gate_modes(self):
        with self.assertRaisesRegex(ValueError,'Mixed gate'):
            d.decompose((dict(gate=True), [], {}), (dict(gate=False), [], {}))

    def test_final_pin_required(self):
        for count in (0,1,8,True,None):
            with self.assertRaises(ValueError):
                d.review(SCRIPT.parent, count=count)
        for bad in ('xyz','1'*63, '0'*64+'\n'):
            with self.assertRaises(ValueError):
                d.review(SCRIPT.parent,receipt=bad)


@unittest.skipUnless(ROOT, 'Set PLANTARENA_EPOCH_TRIAL to the native root')
class NativePrefix(unittest.TestCase):
    def test_closed_pair(self):
        root = Path(ROOT)
        real = Path.open
        def checked(file, *args, **kwargs):
            if file.is_relative_to(root):
                self.assertFalse(any(file.relative_to(root).parts[0].startswith(n) for n in d.ORDER[2:]))
            return real(file,*args,**kwargs)
        with patch.object(Path,'open', checked):
            record = d.review(root,count=2)
        self.assertEqual(record['status'], 'preview')
        self.assertFalse(record['verified'])
        self.assertIsNone(record['preliminary_improvement'])
        self.assertEqual(list(record['pairs']), ['a_sync'])
        pair = record['pairs']['a_sync']
        self.assertEqual(pair['first_changed_motion']['runtime']['index'], 6)
        self.assertEqual(pair['first_changed_motion']['runtime']['name'], 'machine_place')
        self.assertEqual(pair['first_exact_control_difference']['command']['tick'], 1042)
        self.assertEqual(pair['first_exact_control_difference']['applied']['tick'], 1043)
        r = pair['registered']
        self.assertEqual((r['inspection'],r['hold'],r['remaining']), (-12,361,0))
        self.assertEqual(r['prehold_occupancy_differences'], [])
        self.assertEqual(r['export_shift'], [4,349,345])
        self.assertEqual([x['new_misses'] for x in r['fixed_calendars']], [[2,3],[2]])
        self.assertEqual([x['case_backlog']['area_package_ticks'] for x in r['fixed_calendars']], [364,35])
        self.assertEqual(pair['calendar_decomposition'][0][2]['own_cycle_shift'], 0)
        self.assertEqual(pair['calendar_decomposition'][0][2]['inherited_birth_shift'], 345)
        self.assertEqual(sum(x['duration_delta'] for x in pair['segments']),345)

    def test_tampered_arm(self):
        root = Path(ROOT)
        original = d.sha
        def changed(path):
            return '0'*64 if path.name=='part_trace.jsonl' else original(path)
        with patch.object(d,'sha',changed), self.assertRaisesRegex(ValueError,'inventory'):
            d.review(root,count=2)

    def test_missing_arm_or_pin(self):
        root = Path(ROOT)
        original = Path.is_file
        def missing(file):
            return False if file.name=='a_sync_hold-audit.json' else original(file)
        with patch.object(Path,'is_file',missing), self.assertRaisesRegex(ValueError,'closed'):
            d.review(root,count=2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
