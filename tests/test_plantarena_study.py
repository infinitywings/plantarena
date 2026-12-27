"""Run with the pilot interpreter and Python unittest."""
import json
from pathlib import Path
import tempfile
import unittest

from sim.profile_demo.study import options, aggregate, evaluate, verify
from sim.profile_demo.pilot_profile import load, sha
from sim.profile_demo import guarded_water, guarded_readback


class Requirements(unittest.TestCase):
    def test_unsupported_equipment(self):
        for text in ('Water delivery from 2 pumps','Water delivery from two tanks',
                     '一套装有两台泵的系统供水','供水，2个清水池','Handoff with 2 robot arms',
                     'Robot handoff with 2 arms','Water delivery from 2 filters',
                     'Water delivery without a pump','Monitor chlorine in a delivery tank'):
            with self.subTest(text=text):
                self.assertNotEqual(options(text)['status'],'ready')

    def test_keep_numbers(self):
        for text in ('Monitor supply from a 12 m³ water tank at 4 L/s',
                     '一台泵和一个12立方米清水池，供水4升每秒','Water delivery with 12,000 L at 4 L/s'):
            with self.subTest(text=text):
                cell,=options(text,alternatives=True)['candidates']
                self.assertEqual(cell['profile']['brief'],text)
                self.assertEqual(cell['assumptions']['capacity_m3'][0],12)
                self.assertEqual(cell['assumptions']['demand_lps'][0],4)
                self.assertTrue(all(a['source_kind']=='brief' for a in cell['profile']['objects']['testbed']['assumptions']))

    def test_clarify(self):
        self.assertEqual(options('水处理系统，想要做异常检测')['status'],'needs_input')
        self.assertEqual(options('Monitor water delivery at 4 L/s',demand_lps=6.)['status'],'needs_input')
        self.assertEqual(options('Evaluate robot handoff of 3 packages',jobs=5)['status'],'needs_input')
        self.assertEqual(options('Check robot handoff of 3 parts')['status'],'needs_input')
        self.assertEqual(options('Robot handoff with a water pump')['status'],'needs_input')

    def test_alternatives(self):
        for text,n in [('Monitor water delivery',5),('Water delivery at 4 L/s',3),
                       ('Pump supply from a 12 m3 tank at 4 L/s',1)]:
            rows=options(text,alternatives=True,layout='level-guard')['candidates']
            self.assertEqual(len(rows),n)
            self.assertEqual(len({r['profile']['id'] for r in rows}),n)
            self.assertEqual(len({json.dumps(r['budget']) for r in rows}),1)
            for c in rows:
                self.assertLessEqual(len(c['variation']),1)
                self.assertEqual(c['profile']['objects']['defense']['input_ports'],['instrument.reported'])

    def test_robot_binding(self):
        for text in ('Robot handoff of 3 packages','Robot handoff of three jobs','机器人交接三个包裹'):
            r,=options(text,seed=201,delay_generation=2,hold_s=13.)['candidates']
            self.assertEqual(r['assumptions']['jobs_per_arm'],3)
            self.assertEqual(r['origins']['jobs'],'brief')
            self.assertEqual(r['profile']['objects']['manifest']['backend'],'robot.isaac_ros2@0.2.1')
        self.assertNotEqual(options('Robot handoff of 0 packages')['status'],'ready')
        self.assertNotEqual(options('Robot handoff of 20 jobs')['status'],'ready')
        self.assertNotEqual(options('Robot handoff',layout='level-guard')['status'],'ready')

    def test_aggregate(self):
        rec=dict(key='a',domain='water',unit='m3',source='fresh_epanet',detector_sha256='d',
                 threshold=.5,incremental=False,physical={'excess':0.},timely=0,sim_ticks=7200,ineligibility=['NO_EVENTS'])
        self.assertIsNone(aggregate([rec],2)['effect_stable'])
        case=dict(rec,key='b',incremental=True,physical={'excess':.3},ineligibility=[])
        self.assertFalse(aggregate([rec,case],2)['effect_stable'])
        with self.assertRaises(ValueError):
            aggregate([rec,dict(case,threshold=0.)],2)

    def test_guarded_connectivity(self):
        import wntr
        profile=options('Monitor water delivery',layout='level-guard')['candidates'][0]['profile']
        plant=guarded_water.network(profile,False)
        # The reader consumes the serialized EPANET rules, including ABOVE and BELOW.
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/'model.inp')
            wntr.network.write_inpfile(plant,path,units='LPS',version=2.2)
            plant=wntr.network.WaterNetworkModel(path)
        guarded_readback.network_checks(plant,12.,.004,False)
        plant.get_link('RETURN').check_valve=False
        with self.assertRaisesRegex(ValueError,'Check valve'):
            guarded_readback.network_checks(plant,12.,.004,False)

    def test_null_and_tampered_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'study'
            detector=Path(tmp)/'never.py'
            detector.write_text('def initialize(header):return None\ndef score(frame,state):return 0.\n')
            result=evaluate(dict(brief='Monitor water delivery at 2 L/s',layout='level-guard'),detector,out,normal=True)
            self.assertEqual(result['summary']['incremental_cells'],0)
            self.assertEqual(result['rows'][0]['ineligibility'],['NO_EVENTS'])
            self.assertIsNone(result['formal_rank'])
            self.assertTrue(result['rows'][0]['physical_checks']['reference']['switches'])
            path=out/'base/pair/reference/observations.json'
            saved=path.read_bytes()
            path.write_text('[]')
            with self.assertRaisesRegex(ValueError,'receipt'):
                verify(out)
            path.write_bytes(saved)
            result['summary']['eligible_cells']=999
            (out/'study.json').write_text(json.dumps(result))
            receipt=load(out/'receipt.json')
            receipt['study.json']=sha(out/'study.json')
            (out/'receipt.json').write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError,'recomputation'):
                verify(out)

    def test_incomplete_no_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'case'
            result=evaluate(dict(brief='A pump, clean water and a tank'),Path('absent.py'),output)
            self.assertEqual(result['status'],'needs_input')
            self.assertEqual([p.name for p in output.iterdir()],['plan.json'])


if __name__=='__main__':
    unittest.main()
