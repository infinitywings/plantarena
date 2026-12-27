"""Joint profile, topology, user interface and salience checks. No new solve."""
from copy import deepcopy
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
script=runpy.run_path(str(ROOT/'setup/service_study.py'))
from sim.profile_demo import gravity_study as gs, gravity_engine as ge, gravity_compare as compare
from sim.profile_demo import gravity_profile as gp, gravity_report as viewer, boundary_worker

BRIEF='Monitor water delivery from an elevated tank to two taps.'
PROOF=ROOT/'docs/evidence/plantarena-gravity-20261222'


class Gravity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan=gs.make(dict(brief=BRIEF,alternatives=True))
        cls.cell=cls.plan['panels'][0]['cells'][1]

    def test_router_legacy_and_new(self):
        for text in [BRIEF,'监测高位水箱供水','Monitor water delivery from a water tower.']:
            self.assertEqual(script['mode'](['run','--brief',text]),'gravity')
        for text in ['Monitor robot handoff of 3 packages.','Water delivery.']:
            self.assertEqual(script['mode'](['run','--brief',text]),'guided')
        self.assertEqual(script['mode'](['plan','--brief','Water delivery.','--layout','trunk']),'gravity')

    def test_strict_changes(self):
        gs.check_plan(self.plan)
        for name in ('policy','calendar','source','curve','tap','edges','slots'):
            cell=deepcopy(self.cell)
            obj=cell['profile']['objects']
            graph=cell['graph']
            if name=='policy':
                obj['threat']['feedback']='labels'
            if name=='calendar':
                obj['protocol']['budget']['wall_s']=301
            if name=='source':
                graph['nodes'][0]['parameters']['head']['value']=1
            if name=='curve':
                graph['links'][0]['parameters']['curve'][1]['head']['value']=10
            if name=='tap':
                graph['links'][-1]['parameters']['length']['value']=17.
            if name=='edges':
                obj['testbed']['edges'].pop()
            if name=='slots':
                graph['control']['case_off_s'][0]=361
            with self.subTest(field=name),self.assertRaises(ValueError):
                gs.contract(cell)

    def test_structure_break(self):
        graph=deepcopy(self.cell['graph'])
        self.assertTrue(compare.topology(graph)['tank_required'])
        self.assertTrue(ge.structure(self.cell['spec'],graph)['storage_required'])
        graph['links'][1]['to']='HEADER'
        self.assertFalse(compare.topology(graph)['tank_required'])
        with self.assertRaises(ValueError):
            ge.structure(self.cell['spec'],graph)

    def test_registration_and_cardinality(self):
        plan=gs.make(registered=True)
        gs.check_plan(plan)
        self.assertEqual((plan['primary'],len(plan['order'])),(24,27))
        copy=deepcopy(plan)
        copy['order'][-2:]=reversed(copy['order'][-2:])
        with self.assertRaises(ValueError):
            gs.check_plan(copy)
        copy=deepcopy(plan)
        copy['rules']['candidate']=copy['rules']['quiet']
        with self.assertRaises(ValueError):
            gs.check_plan(copy)

    def test_no_fabricated_flow_or_false_timing(self):
        curve=[10.]*3600
        self.assertIsNone(compare.mechanism(curve,16.,200)['first_alarm_s'])
        curve[500:]=[7.5]*3100
        self.assertEqual(compare.mechanism(curve,16.,200)['delay_after_onset_s'],300)
        v=json.loads((PROOF/'contrast.json').read_bytes())
        self.assertEqual([x['delay_after_onset_s'] for x in v['guest_mechanism'][6:9]],[190,170,466])
        self.assertEqual([x['matched'] for x in v['controls']],[True,True,False])

    def test_report_is_local_and_escapes_user_text(self):
        summary=json.loads((PROOF/'summary.json').read_bytes())
        self.assertEqual(viewer.render(summary).encode(),(PROOF/'report.html').read_bytes())
        summary['brief']='<script>unexpected()</script>'
        html=viewer.render(summary)
        self.assertNotIn('<script>',html)
        self.assertIn('&lt;script&gt;',html)
        self.assertNotIn('case_025',html)
        self.assertIn('Unconfirmed by horizon',html)

    def test_recorded_failure_keeps_both_arms(self):
        with TemporaryDirectory() as tmp, patch.object(ge,'solve',side_effect=ValueError('test')) as solve, \
             patch.object(boundary_worker,'evaluate') as expose:
            target=Path(tmp)/'failed'
            row=gs.capture(target,self.cell,self.plan['rules'])
            self.assertEqual(solve.call_count,2)
            self.assertFalse(expose.called)
            self.assertEqual(row['status'],'failed')
            self.assertEqual(row,gs.reconstruction(target,self.cell,self.plan['rules']))

    def test_bad_native_ledger_rejects_before_monitor(self):
        with TemporaryDirectory() as tmp, patch.object(gs,'raw_arm',return_value={
                'metrics':{},'reasons':['BUFFER_LEVEL']}),patch.object(boundary_worker,'evaluate') as expose:
            row=gs.evaluate(Path(tmp),self.cell,self.plan['rules'],True)
            self.assertFalse(expose.called)
            self.assertEqual(row['status'],'withheld')
            self.assertFalse(row['monitors'])


if __name__=='__main__':
    unittest.main()
