"""Check the two domains against native archives and the exact guest wording."""
import json
from pathlib import Path
import os
import runpy
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]
TOOL=runpy.run_path(str(ROOT/'setup/plantarena.py'))
OWNER=ROOT/'docs/evidence/plantarena-guided-20261222'
POOL=ROOT/'outputs/plantarena_guided_20261222'
guest=OWNER/'first-use'
read=TOOL['read']
detector=read(guest/'detector.json')
req=read(guest/'water-plan.json')['request']
request=read(guest/'robot-plan.json')['request']
PIN='69c4ef72da3ce73323502ab778ac0d45f24295d948a95dff576545b355fb7628'


class Entry(unittest.TestCase):
    def test_one_candidate_two_domains(self):
        water=TOOL['prepare'](req,detector)
        robot=TOOL['prepare'](request,detector,TOOL['robot'].REPLAY,PIN)
        self.assertEqual(water['detector_ids'],robot['detector_ids'])
        self.assertEqual(water['detector_ids']['candidate'],
                         '5fdf0a1d544c966c7549e7f6b7ed834c625f154d2ebe2c62345bf113947ec480')
        self.assertEqual(robot['plan']['prehold_clock'],'native_60_Hz')
        self.assertIn('Recorded',robot['assumptions']['values']['backend'])
        self.assertEqual(water['assumptions']['original'],req['brief'])
        labels={x['field']:x for x in water['assumptions']['values']}
        self.assertTrue(labels['filters']['uncertain'])
        self.assertIn('assumed',labels['filters']['origin'])
        self.assertTrue(labels['reserve_join']['uncertain'])
        self.assertFalse(labels['outlets']['uncertain'])

    def test_no_implicit_source_or_mixed_options(self):
        for task,mode,record in [(request,None,None),(req,TOOL['robot'].REPLAY,PIN),
              (dict(req,jobs=4),None,None),(dict(brief='robot and pump'),None,None)]:
            with self.assertRaises(ValueError):
                TOOL['prepare'](task,detector,mode,record)

    def test_explicit_filter_count(self):
        value=TOOL['prepare'](dict(req,filters=2),detector)
        label=value['assumptions']['values'][0]
        self.assertEqual(label['origin'],'explicit count option')
        self.assertFalse(label['uncertain'])

    def test_runtime_identity(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            h={'pixi.lock':'a'*64,'pixi.toml':'b'*64}
            pins={'configs/robot/runtime/'+k:v for k,v in h.items()}
            meta=dict(runtime_file_hashes=h,gpu=['one'],ros_packages=['two'],packages=['three'])
            for role in ['reference','case']:
                name=folder/role/'native/runtime_inventory.json'
                name.parent.mkdir(parents=True)
                name.write_text(json.dumps(meta))
            TOOL['robot'].check_runtime(folder,pins)
            name.write_text(json.dumps(dict(meta,gpu=['other'])))
            with self.assertRaisesRegex(ValueError,'Unmatched'):
                TOOL['robot'].check_runtime(folder,pins)

    @unittest.skipUnless(os.environ.get('PLANTARENA_GUIDED_CHECK')=='1','Optional archive reread')
    def test_outer_readbacks(self):
        for trial,section,file in [('restoredGuest01','first-use','evidence.json'),
                                   ('restoredRevised01','revised','verification.json')]:
            runs=read(OWNER/section/file)['runs']
            for name,n in [('water',42480),('robot',1854)]:
                details=runs[name]
                result=TOOL['portable'](POOL/trial/name,details['receipt_sha256'],details['plan_sha256'])
                self.assertTrue(result['verified'])
                self.assertEqual(result['scored_decisions'],n)
                self.assertFalse(result['admitted'])
                if name=='robot':
                    self.assertFalse(result['prehold_identical'])
                    self.assertEqual(result['fixed_calendar_new_misses'],[2,3])
                with self.assertRaisesRegex(ValueError,'receipt'):
                    TOOL['portable'](POOL/trial/name,'a'*64,details['plan_sha256'])


if __name__=='__main__':
    unittest.main()
