"""Scope, clock arithmetic, release isolation and readback for scheduled local studies."""
from copy import deepcopy
from decimal import Decimal
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from sim.profile_demo import scheduled as app

BASE = app.BASE.ROOT/'outputs/plantarena_schedule_20261222/user01'
BRIEF = 'Monitor robot handoff of 3 packages. First due at 75 seconds. One package every 72.45 seconds.'


class CalendarStudy(unittest.TestCase):
    def test_program_does_not_receive_deadline_options(self):
        planned=app.plan(dict(brief=BRIEF))
        self.assertEqual(planned['study'],app.bridge.plan(dict(brief='Monitor robot handoff of 3 packages.')))
        self.assertEqual(planned['calendar']['fixed_due_ticks'],[4500,8847,13194])
        alt=app.plan(dict(brief=BRIEF.replace('72.45','75')))
        self.assertEqual(alt['study'],planned['study'])
        self.assertNotEqual(alt['plan_id'],planned['plan_id'])
        self.assertNotIn('calendar',planned['study']['executable']['handoff']['base']['profile'])
        self.assertEqual(planned['calendar_text']['origins']['cadence_s'],'brief')
        self.assertEqual(app.approve(planned),planned)

    def test_ambiguity_and_unsupported_inference(self):
        for cfg in (
            dict(brief=BRIEF,first_due_s=80),
            dict(brief=BRIEF.replace('72.45','72.451')),
            dict(brief='Robot handoff of 3 packages.',first_due_s=100,cadence_s=115),
            dict(brief='Robot handoff of 3 packages.',cadence_s=True),
            dict(brief='Robot handoff.',propagation_tolerance_s=0),
            dict(brief='Water delivery.',cadence_s=72),
        ):
            with self.subTest(cfg=cfg):
                self.assertIn(app.plan(cfg)['status'],('needs_input','unsupported'))

    def test_edit_and_ledger_integrity(self):
        a=app.plan(dict(brief=BRIEF))
        for key in ('due','span','quantity','protocol'):
            with self.subTest(key=key):
                z=deepcopy(a)
                if key=='due':
                    z['calendar']['fixed_due_ticks'][0]+=1
                elif key=='span':
                    z['calendar_text']['rewrites'][0]['start']+=1
                elif key=='quantity':
                    z['calendar_text']['rewrites'][1]['seconds']='72.45000001'
                else:
                    z['study']['per_pair_budget']['episodes']=4
                z['plan_id']=app.identity({k:v for k,v in z.items() if k!='plan_id'})
                with self.assertRaises(ValueError):
                    app.approve(z)
                if key in ('span','quantity'):
                    with self.assertRaises(ValueError):
                        app.check_spans(z['calendar_text'])

    def test_exact_decimal_file_and_override(self):
        with tempfile.TemporaryDirectory() as td:
            file=Path(td)/'a.json'
            app.put(file,app.plan(dict(brief='Robot handoff.',cadence_s=Decimal('72.45'))))
            pin=app.digest(file)
            self.assertEqual(app.read_plan(file,pin)['calendar']['cadence_ticks'],4347)
            with self.assertRaises(ValueError):
                app.command(['evaluate','--plan',str(file),'--plan-sha256',pin,'--cadence-s','75',
                             '--detector','invalid.py','--output','unused'],True)
            text=file.read_text(encoding='utf8').replace('"cadence_s": 72.45','"cadence_s": 72.45000000000000001',1)
            self.assertIn('72.45000000000000001',text)
            file.write_text(text,encoding='utf8')
            self.assertNotEqual(pin,app.digest(file))
            with self.assertRaises(ValueError):
                app.read_plan(file,app.digest(file))

    def test_ties_and_early_exports(self):
        self.assertEqual(app.schedule.backlog([10,20,30],[10,28,30],50),
                         dict(area_package_ticks=8,peak_packages=1,end_packages=0,last_clear_tick=28))
        self.assertEqual(app.schedule.backlog([10,20],[9,20],22)['area_package_ticks'],0)
        self.assertEqual(app.schedule.backlog([10,20,30],[10,29],60)['end_packages'],1)
        self.assertIsNone(app.seconds(app.schedule.backlog([10,20,30],[10,29],60))['last_clear_s'])
        self.assertEqual(app.schedule.compare([10,20,30],[10,25,27],[11,20,30],50)['new_misses'],[1])

    def test_temp_state_is_restored_on_error(self):
        with tempfile.TemporaryDirectory() as td:
            prev=tempfile.tempdir
            before={k:os.environ.get(k) for k in ('TEMP','TMP','TMPDIR')}
            with self.assertRaisesRegex(RuntimeError,'bad module'):
                with app.scratch(Path(td)/'study'):
                    here=Path(tempfile.gettempdir())
                    self.assertEqual(here.parent,Path(td))
                    raise RuntimeError('bad module')
            self.assertEqual(tempfile.tempdir,prev)
            self.assertEqual({k:os.environ.get(k) for k in before},before)
            self.assertFalse(here.exists())


@unittest.skipUnless((BASE/'fresh01_recording/results.json').is_file(),'Host study unavailable')
class HostChecks(unittest.TestCase):
    def test_raw_and_primary_are_unchanged_under_new_cadence(self):
        original,alt=[app.read(BASE/k/'results.json') for k in ('fresh01_recording','fresh01_looser')]
        self.assertEqual(original['cells'],alt['cells'])
        self.assertEqual(original['source'],'archived_isaac_ros2')
        self.assertEqual(original['calendar']['primary_new_misses'],[2])
        self.assertEqual(original['calendar']['fixed_new_misses'],[2,3])
        self.assertEqual(original['calendar']['propagated_generations'],[3])
        self.assertEqual(original['calendar']['calendar_case']['end_packages'],0)
        self.assertEqual(original['calendar']['missing_at_last_due_delta'],1)
        self.assertAlmostEqual(original['calendar']['extra_package_seconds'],1283/60)
        self.assertAlmostEqual(alt['calendar']['extra_package_seconds'],824/60)
        self.assertFalse(original['all_eligible'])

    def test_ledger_disagreement_prohibits_a_result(self):
        root=BASE/'fresh01_recording'
        record=app.read(root/'plan.json')
        data=app.read(root/'study/results.json')
        ledger=app.read(root/'calendar-ledger.json')
        ledger['reference']['jobs'][0]['birth_tick']+=1
        with patch.object(app.calendar_review,'inspect',return_value=ledger):
            with self.assertRaisesRegex(ValueError,'Independent calendar readback'):
                app.adjudicate(root/'study',record['study'],data,record['calendar'])

    def test_no_unavailable_score_substituted(self):
        failed=app.read(BASE/'failed_detector/results.json')
        self.assertEqual((failed['status'],failed['scheduled'],failed['completed']),('incomplete',1,0))
        self.assertFalse(failed['comparison_available'])
        withheld=app.read(BASE/'water_withheld/results.json')
        self.assertEqual((withheld['status'],withheld['scheduled'],withheld['completed']),('withheld',3,2))
        self.assertIsNone(withheld['calendar'])
        self.assertEqual([v['key'] for v in withheld['cells'] if v['status']=='withheld'],['capacity_m3_8'])


if __name__=='__main__':
    unittest.main()
