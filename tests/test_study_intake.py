"""Run with the study pilot interpreter. No native robot launch in this suite."""
from copy import deepcopy
from decimal import Decimal
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from sim.profile_demo import intake, study, study_fairness as reader

WATER='Monitor customer water delivery from one pump, a filter and a tank'
ROBOT='Monitor robot handoff of 3 packages at the inspection station'
ROOT=Path(__file__).resolve().parents[1]
PAIR=ROOT/'outputs/plantarena_diag_20261221/robot01/base/pair'
DETECTOR=ROOT/'sim/profile_demo/rolling_monitor.py'
READY=bool(importlib.util.find_spec('wntr') and (os.getenv('PLANTARENA_NODE') or shutil.which('node')))


class Request(unittest.TestCase):
    def test_number_identity_and_preservation(self):
        for layout in ('original','level-guard'):
            a=intake.resolve(WATER,capacity_m3=12,demand_lps=4,layout=layout)
            b=intake.resolve(WATER,capacity_m3=12.,demand_lps=4.,layout=layout)
            self.assertEqual(a['status'],'ready')
            self.assertEqual(reader.identity(a),reader.identity(b))
            self.assertEqual(a['plan_id'],reader.identity(study.plan(a['request'])))
            self.assertIs(type(a['request']['capacity_m3']),float)
            self.assertIs(type(a['request']['demand_lps']),float)
            self.assertEqual(a['request']['threshold'],.5)
            self.assertEqual(a['sensitivity'],{})
        p=intake.resolve(ROBOT,seed=207,delay_generation=2,hold_s=15)
        q=intake.resolve(ROBOT,seed=207,delay_generation=2,hold_s=15.)
        self.assertEqual(reader.identity(p),reader.identity(q))
        self.assertEqual(p['origins']['jobs'],'brief')
        self.assertEqual(p['request']['service'],'handoff')

    def test_free_text_and_choices(self):
        brief='一台泵和一个12立方米清水池，想做异常检测。\r\n'
        question=intake.resolve(brief)
        self.assertEqual(question['status'],'needs_input')
        self.assertEqual(question['brief'],brief)
        self.assertEqual([q['service'] for q in question['choices'] if q['supported']],['delivery'])
        verified=intake.resolve(brief,service='delivery',alternatives=True,layout='level-guard')
        self.assertEqual(verified['status'],'ready')
        self.assertEqual(verified['request']['brief'],brief)
        self.assertEqual(verified['origins']['service'],'option')
        self.assertEqual(verified['origins']['capacity_m3'],'brief')
        self.assertEqual(verified['sensitivity'],{'demand_lps':[2.,4.,6.]})
        self.assertEqual(len(verified['plan']['candidates']),3)
        self.assertTrue(all(c['profile']['brief']==brief for c in verified['plan']['candidates']))
        self.assertEqual(intake.approved(verified),verified)
        words=intake.resolve('一台泵，清水池，供水需求大约 4 升/秒，我想检查断供预警，罐子容量不清楚。',
                             demand_lps=4,alternatives=True)
        self.assertEqual(words['origins']['demand_lps'],'brief_and_option')
        self.assertEqual(words['sensitivity'],{'capacity_m3':[8.,12.,16.]})
        self.assertEqual(intake.resolve('A robot work cell')['choices'][0]['service'],'handoff')

    def test_equipment_and_hidden_constraints(self):
        for text in ('Water supply through 2 pumps','Water supply through two pumps','Water delivery with two 12 m3 tanks',
                     'Water delivery without a backup source','Water distribution with no filter',
                     'Pump rated at 4 L/s for water delivery','Water delivery via a 4 L/s pump',
                     'Water supply at 5 bar','Water delivery from a 12 m3 tank at 40% fill',
                     'Water delivery with zero pumps','Water supply with one tank plus one tank',
                     'Water supply from a diesel pump','Water supply via parallel branches',
                     'Water supply via one pump and one standby','Water delivery from a reserve pump',
                     'Water delivery with a two-hour shutdown','供水中断半小时',
                     'Check water treatment via disinfection','Monitor chlorine in the water supply',
                     'Water delivery from one tank with a one-hour outage','Water supply with a second station',
                     'Use two downstream customers for water delivery','Monitor water delivery at 4 L per minute',
                     'Water supply from 15 gallons of water','water delivery from twelve litres',
                     '机器人交接3件工件','机器人交接，2台机械臂','两台水泵和一个清水池供水','供水，没有水池',
                     'Robot handoff with a 10 kg payload','Robot handoff at 5 Hz','Robot handoff without an inspection',
                     'Robot handoff, 3 jobs in 30 seconds','Robot handoff of 3 packages with the last delayed',
                     'Monitor handoff of three parts at a robot dock','Robot handoff at 2 work stations',
                     'Robot handoff with several boxes','Robot handoff of 15 jobs per minute'):
            with self.subTest(brief=text):
                self.assertNotEqual(intake.resolve(text)['status'],'ready')

    def test_domain_and_options(self):
        for text,kw in [('Water delivery and robot handoff',{}),('Water tank',dict(service='handoff')),
                        ('Water delivery',dict(jobs=1)),(ROBOT,dict(demand_lps=3)),
                        (ROBOT,dict(layout='level-guard')),(ROBOT,dict(alternatives=True)),
                        ('Water treatment',dict(service='quality')),('Water supply',dict(temperature=60)),
                        ('Wind turbine monitoring',dict(service='delivery')),('Monitoring',{}),
                        ('Monitor robot supply',{}),('Water handoff',{}),('Water pump',dict(service='')),
                        ('Monitor empty tank',dict(layout='parallel')),('Water delivery',dict(service='port'))]:
            with self.subTest(brief=text,kw=kw):
                self.assertNotEqual(intake.resolve(text,**kw)['status'],'ready')

    def test_precision(self):
        for value in (3.97,3.99,3.911,4.00000000001,Decimal('4.12345678998765432')):
            with self.subTest(value=value):
                for data in (intake.resolve(WATER,demand_lps=value),intake.resolve(WATER+f' at {value} L/s')):
                    self.assertEqual(data['status'],'needs_input')
                    self.assertNotIn('plan',data)
        self.assertEqual(intake.resolve(WATER,demand_lps=4.01)['status'],'ready')
        self.assertEqual(intake.resolve(WATER+' at 4.01 L/s')['status'],'ready')

    def test_ranges_and_signed_counts(self):
        for text in ('Robot handoff of -2 packages','Robot handoff of −3 jobs','Robot handoff of 3.5 jobs',
                     'Robot handoff of two or three packages','Robot handoff of 2 to 4 jobs',
                     'Robot handoff between 2 and 5 jobs','Robot handoff of 1/2 jobs','Robot handoff of 1.5 packages',
                     'Robot handoff of .5 packages','Robot handoff of 1e2 packages','Robot handoff of 3+ packages',
                     'Robot handoff of 0 jobs','Water delivery from 10–15 m3 tank','Water delivery above 3 L/s',
                     'Water delivery at 3.5 to 4 L/s','Water supply from 10 m3 or 14 m3 tank',
                     'Water delivery at 4.3 ± 0.2 L/s','Water delivery from a 12 m³ tank at -2 L/s',
                     'Water delivery from 10,1 litres','机器人交接负三个订单','供水2至4升/秒'):
            with self.subTest(text=text):
                self.assertNotEqual(intake.resolve(text)['status'],'ready')
        self.assertEqual(intake.resolve('UR10 robot handoff via ROS2 of three packages')['status'],'ready')
        self.assertEqual(intake.resolve('机器人交接三个包裹')['status'],'ready')

    def test_invalid_types(self):
        for key in (*intake.FLOATS,*intake.INTEGERS):
            for value in (True,False,float('inf'),float('nan'),'4'):
                with self.subTest(field=key,value=value):
                    self.assertNotEqual(intake.resolve(ROBOT if key in study.ROBOT_FIELDS else WATER,
                                                       **{key:value})['status'],'ready')
        for key in intake.INTEGERS:
            for value in (-1, 3.0, 2.5, 2**55):
                self.assertNotEqual(intake.resolve(ROBOT,**{key:value})['status'],'ready')
        self.assertEqual(intake.resolve(WATER,alternatives=1)['status'],'needs_input')
        self.assertEqual(intake.resolve(WATER,threshold=1e-6)['status'],'needs_input')
        self.assertEqual(intake.resolve(WATER,threshold=0)['status'],'ready')

    def test_frozen_plan(self):
        base=intake.resolve(WATER,capacity_m3=12,demand_lps=4.,layout='level-guard')
        for key,value in [('origins',{}),('plan_id','changed'),('brief','another case')]:
            with self.subTest(k=key),self.assertRaises(ValueError):
                intake.approved(dict(base,**{key:value}))
        drift=deepcopy(base)
        drift['request']['demand_lps']=4
        with self.assertRaises(ValueError):
            intake.approved(drift)
        self.assertEqual(intake.resolve(WATER+' at 6 L/s',demand_lps=4)['status'],'needs_input')
        self.assertEqual(intake.resolve(ROBOT,jobs=4)['status'],'needs_input')

    def test_no_execution_while_unresolved(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(study,'evaluate') as runner:
            root=Path(temp)
            r=intake.evaluate({'brief':'A pump and tank'},'absent.py',root/'intake')
            self.assertEqual(r['status'],'needs_input')
            runner.assert_not_called()
            self.assertEqual([f.name for f in (root/'intake').iterdir()],['intake.json'])
            source=root/'brief.txt'
            message='检测供水系统的断供情况。\r\n'
            source.write_bytes(message.encode('utf-8-sig'))
            result=intake.cli(['plan','--brief-file',str(source),'--output',str(root/'plan.json')])
            self.assertEqual(result['brief'],message)
            with self.assertRaisesRegex(ValueError,'override'):
                intake.cli(['evaluate','--plan',str(root/'plan.json'),'--service','delivery',
                            '--detector','absent.py','--output',str(root/'unused')])
            precise=intake.cli(['plan','--brief',WATER,'--demand-lps','4.00000000000000001',
                                '--output',str(root/'precise.json')])
            self.assertEqual(precise['status'],'needs_input')
            runner.assert_not_called()


@unittest.skipUnless(READY,'Requires the pilot environment and configured Node.')
class Evidence(unittest.TestCase):
    def test_water_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'water'
            plan=intake.resolve(WATER,capacity_m3=12,demand_lps=4,layout='level-guard')
            r=intake.evaluate(plan,DETECTOR,path)
            self.assertEqual(r['status'],'verified')
            self.assertEqual(r['source'],'fresh_epanet')
            self.assertEqual(r['cells'][0]['decisions'],7080)
            self.assertIsNone(r['formal_rank'])
            pin=reader.digest(path/'receipt.json')
            self.assertEqual(r,intake.verify(path,pin))
            with self.assertRaisesRegex(ValueError,'External'):
                intake.verify(path,'f'*64)
            offender=reader.read(path/'independent.json')
            offender['summary']['rank']=1
            (path/'independent.json').write_text(json.dumps(offender),encoding='utf8')
            with self.assertRaisesRegex(ValueError,'receipt'):
                intake.verify(path)
            envelope=reader.read(path/'receipt.json')
            envelope['independent.json']=reader.digest(path/'independent.json')
            (path/'receipt.json').write_text(json.dumps(envelope),encoding='utf8')
            with self.assertRaisesRegex(ValueError,'readback'):
                intake.verify(path)

    @unittest.skipUnless((PAIR/'manifest.json').is_file(),'Requires archived Isaac/ROS2 pair.')
    def test_robot_recording(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'robot'
            plan=intake.resolve(ROBOT,hold_s=15,delay_generation=2,seed=207)
            with patch('sim.profile_demo.native_handoff.capture',side_effect=AssertionError('unexpected live robot')):
                result=intake.evaluate(plan,DETECTOR,path,recorded=PAIR)
            self.assertEqual(result['status'],'verified')
            self.assertEqual(result['source'],'archived_isaac_ros2')
            self.assertEqual(result['cells'][0]['decisions'],618)
            self.assertEqual(result['cells'][0]['pair_id'],reader.read(PAIR.parent.parent/'study.json')['rows'][0]['pair_id'])
            self.assertEqual(result,intake.verify(path))
            self.assertFalse(result['admitted'])


if __name__=='__main__':
    unittest.main()
