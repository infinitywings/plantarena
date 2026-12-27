"""Independent offline timing checks. No simulation, detector import or judge execution."""
import ast
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import audit_handoff_epochs as epochs

EXPECTED='6bffbe5dd940a531f5cc7a86f362b3c3e97a9e0ab881dd25430c01853042a5dc'
NATIVE=ROOT/'outputs/profile_demo/handoff_one_factor_20261211/s203_n3_g2_h6/pair'


class Clock(unittest.TestCase):
    def test_standard_library_only(self):
        tree=ast.parse(Path(epochs.__file__).read_text(encoding='utf8'))
        for statement in ast.walk(tree):
            if isinstance(statement,ast.Import):
                modules=[x.name for x in statement.names]
            elif isinstance(statement,ast.ImportFrom):
                modules=[statement.module]
            else:
                continue
            for module in modules:
                self.assertIn(module.split('.')[0],sys.stdlib_module_names)
                self.assertNotIn(module,('subprocess','ctypes','importlib'))

    def test_tick_grid(self):
        self.assertEqual(epochs.tick(127.15),7629)
        for t in (False,-1,.0001,float('nan'),float('inf')):
            with self.assertRaises(ValueError):
                epochs.tick(t)

    def test_no_future_observation_and_gap(self):
        cfg=dict(stations=dict(machine=[1,2,3]),inspection=dict(position_tolerance_m=.02))
        rows=[dict(time_s=t/60,global_time_s=100+t/60,job_id='A',part_position=[1,2,3],
                    held_objects=[] if t>=61 else ['/World/Workpiece']) for t in range(181)]
        values,offset=epochs.public(rows,3,cfg)
        self.assertEqual((values,offset),([0,0,1],6000))
        with self.assertRaises(ValueError):
            epochs.public(rows[:40]+rows[45:],3,cfg)
        rows[60]['global_time_s']+=1
        with self.assertRaises(ValueError):
            epochs.public(rows,3,cfg)

    def test_half_open_hold_boundary(self):
        before=[0,0,0,1]
        later=[0,1,1,1]
        self.assertEqual(epochs.difference(before,later,60),dict(first_s=None,disagree_s=0,opportunities=1))
        self.assertEqual(epochs.difference(before,later,61),dict(first_s=1,disagree_s=1,opportunities=2))
        self.assertEqual(epochs.difference(before,later,120)['disagree_s'],1)
        self.assertEqual(epochs.difference(before,later,121)['disagree_s'],2)
        with self.assertRaises(ValueError):
            epochs.difference(before,later[1:],60)

    def test_different_monitor_thresholds(self):
        values=[1]*26+[0,1]
        first=list(epochs.reconstruct(values,epochs.DWELL))
        second=list(epochs.reconstruct(values,epochs.ROLLING))
        self.assertEqual([t for t,_,v in first if v>.5],[24,25])
        self.assertEqual([t for t,_,v in second if v>.5],list(range(9,26)))
        self.assertEqual(first[26],[26,26,0])
        self.assertEqual(second[26],[26,26,0])
        with self.assertRaises(ValueError):
            list(epochs.reconstruct(values,'other'))

    def test_signed_summaries(self):
        v=epochs.signed([-120,0,0,60,89])
        self.assertEqual((v['negative'],v['zero'],v['positive']),(1,2,2))
        self.assertEqual(v['over_one_second_abs'],2)
        self.assertEqual(v['median'],0)
        self.assertEqual(v['mean'],5.8)
        self.assertEqual(v['mean_abs'],53.8)

    def test_unsupported_identity(self):
        with self.assertRaises(ValueError):
            epochs.repeat(dict(repeat_key='x'),dict(repeat_key='y'))


@unittest.skipUnless((NATIVE/'manifest.json').is_file(),'Requires full historical panel')
class Archived(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=epochs.run()

    def test_original_panel(self):
        self.assertEqual(epochs.sha(epochs.PANEL),epochs.PIN)
        artifact=epochs.OUT/'review01.json'
        if artifact.is_file():
            self.assertEqual(epochs.sha(artifact),EXPECTED)
            self.assertEqual(epochs.key(epochs.read(artifact)),epochs.key(self.report))
        summary=self.report['aggregate']
        self.assertEqual((summary['pairs'],summary['generations'],summary['distinct_settings']),(33,135,29))
        self.assertEqual(summary['prefix_seconds'],4898)
        self.assertEqual(summary['reference_and_case_public_frames'],25748)
        self.assertEqual(summary['nonzero_timing_equal_public'],9)
        self.assertEqual(summary['opposite_command_home_sign'],8)
        self.assertEqual(summary['target_after_first'],26)
        self.assertEqual(summary['changed_earlier_export_pairs'],22)
        for key,n,s in [('sensor',24,94),('score',24,501),('alarm',2,6)]:
            value=summary['prefix'][key]
            self.assertEqual((value['divergent_pairs'],value['divergent_seconds']),(n,s))
        for name,pos,neg,zero in [('birth',0,0,33),('command',17,16,0),('inspect_done',13,19,1)]:
            d=self.report['signed_ticks'][name]
            self.assertEqual((d['positive'],d['negative'],d['zero']),(pos,neg,zero))

    def test_exact_decomposition(self):
        for pair in self.report['rows']:
            r,t=pair['reference'],pair['case']
            self.assertEqual(pair['delta'],[b-a for a,b in zip(r,t)])
            self.assertEqual(r[12],r[13])
            self.assertEqual(t[13]-t[12],pair['measured_hold'])
            self.assertEqual(pair['delta'][-1],pair['delta'][12]+pair['measured_hold']+pair['post_hold_delta'])
            self.assertEqual(t[-1]-4500*pair['generation'],pair['target_lateness_75'])
            self.assertEqual(pair['cut_tick'],min(t[12],r[12]))

    def test_repeated_settings_and_deadline_change(self):
        repeats=self.report['matched_repeats']
        self.assertEqual(len(repeats),4)
        self.assertEqual(self.report['aggregate']['fixed_repeat_reversals'],{'75':1,'72_45':0})
        r,=[x for x in repeats if x['seed']==203]
        self.assertEqual(r['indices'],[11,30])
        self.assertEqual(r['terms'],[15,42,-1,0])
        self.assertEqual(r['case_export_change'],56)
        self.assertEqual(r['miss_sets_75'],[[],[2]])
        self.assertEqual(r['miss_sets_72_45'],[[2,3],[2,3]])
        self.assertEqual(r['target_lateness_75'],[-10,46])
        a,b=[deepcopy(self.report['rows'][i]) for i in r['indices']]
        b['measured_hold']+=1
        with self.assertRaises(ValueError):
            epochs.repeat(a,b)


if __name__=='__main__':
    unittest.main(verbosity=2)
