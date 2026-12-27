"""Independent reader mutations. No hydraulic or detector process is started."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'setup'))
import audit_converged_water as check

TRIAL=check.ROOT/'outputs/plantarena_converged_20261221/trial03'
PINS=check.EVIDENCE/'converged/trial03'


class Readback(unittest.TestCase):
    def test_study_receipt(self):
        self.assertEqual(check.sha(PINS/'receipt.json'),'29d192e83352b5bfa582d539543969b95a4e386172360e1ffddfb00f546588ed')
        with self.assertRaises(ValueError):
            check.verify(PINS,'0'*64)

    def test_known_draw(self):
        base=[10.]*3600
        for t in range(10,16):
            base[t]=base[t-1]-.002
        base[16:]=[base[15]]*3584
        self.assertEqual(check.hydraulic.cold(base),set(range(15,20)))

    @unittest.skipUnless((TRIAL/'receipt.json').is_file(),'Raw hydraulic trial required')
    def test_original(self):
        answer=check.verify(TRIAL,check.sha(PINS/'receipt.json'))
        self.assertEqual(answer,check.read(check.EVIDENCE/'converged_check01/check02.json'))
        self.assertFalse(answer['admitted'])
        self.assertEqual(answer['unique_hydraulic_binaries'],6)
        for name,cell in answer['cells'].items():
            self.assertEqual(cell['normal']['classification'],['NO_EVENTS'])
            self.assertIsNone(cell['normal']['coverage'])
            self.assertEqual(cell['arms']['case']['first'],366)
            self.assertTrue(cell['standby']['eligible'])
            self.assertEqual(cell['standby']['active_s'],{'base':635,'capacity_m3_8':735,'capacity_m3_16':385}[name])

    @unittest.skipUnless((TRIAL/'receipt.json').is_file(),'Raw hydraulic trial required')
    def test_preserve_original_budget_and_model(self):
        old=check.read(check.EVIDENCE/'guest_dev5/review.json')['candidates'][0]['profile']
        pair=TRIAL/'base/pair'
        approved=check.read(pair/'approved-profile.json')
        bound=check.read(pair/'profile.json')
        detector=check.read(pair/'detector.json')
        check.validate_profile(old,approved,bound,detector)
        for key in ['knowledge','budget','layout','engine','release']:
            with self.subTest(key=key),self.assertRaises(ValueError):
                modified=copy.deepcopy(approved)
                objects=modified['objects']
                if key=='knowledge':
                    objects['threat']['knowledge']=[]
                if key=='budget':
                    objects['scenario']['end_tick']=3540
                if key=='layout':
                    objects['testbed']['edges'].pop()
                if key=='engine':
                    objects['manifest']['backend']='water.epanet_level_guard@0.3.0'
                if key=='release':
                    objects['defense']['input_ports'].append('judge.private')
                check.validate_profile(old,modified,bound,detector)


if __name__=='__main__':
    unittest.main()
