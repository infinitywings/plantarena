"""Read-only checks for the Windows guest pilot. Never launches DLLs or a detector."""
from pathlib import Path
import csv
import math
import unittest

from sim.profile_demo import converged_water as c
from sim.profile_demo.study_fairness import design_ids

TRIAL=c.OUT/'trial03'
PIN='29d192e83352b5bfa582d539543969b95a4e386172360e1ffddfb00f546588ed'
FREEZE='11c5da8802af61d1ce63f8cef06b55b4e786fb793dd0655d6bfc2cdf78203b69'


class SafetyChecks(unittest.TestCase):
    def test_pressure_and_guard(self):
        for p,d in [(-1.,0.),(0.,0.),(2.,1.985),(8.,3.97),(11.,3.97)]:
            self.assertEqual(c.law(p),d)
        c.guard_peak(c.DIRECT_LIMIT,c.LAW_LIMIT)
        for a,b in [(-1.,0.),(0.,-1.),(math.nan,0.),(0.,math.nan),
                    (c.DIRECT_LIMIT+1e-10,0.),(0.,math.nextafter(c.LAW_LIMIT,math.inf))]:
            with self.assertRaises(ValueError):
                c.guard_peak(a,b)
        with self.assertRaises(ValueError):
            c.law(math.inf)

    def test_no_unknown_binary(self):
        p=Path(__file__)
        with self.assertRaises(ValueError):
            c.pinned(p,c.LIBRARY)
        with self.assertRaises(ValueError):
            c.pinned(p.with_name('not-here.dll'),c.LIBRARY)
        with self.assertRaises(ValueError):
            c.profile({'profile':{'objects':{'manifest':{'backend':'other'}}}})


@unittest.skipUnless((TRIAL/'receipt.json').is_file(),'Requires acquisition-host evidence')
class Enrolled(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec=c.read(TRIAL/'freeze.json')
        cls.original=c.reviewed()
        cls.summary=c.read(TRIAL/'result.json')

    def test_provenance(self):
        self.assertEqual(c.digest(TRIAL/'freeze.json'),FREEZE)
        self.assertEqual(c.digest(TRIAL/'receipt.json'),PIN)
        self.assertEqual(c.inventory(TRIAL,'receipt.json'),c.read(TRIAL/'receipt.json'))
        self.assertEqual(c.digest(TRIAL/'review.json'),c.PLAN)
        self.assertEqual(c.digest(Path(c.__file__)),self.spec['sources']['sim/profile_demo/converged_water.py'])
        checked,panels=c.provenance()
        self.assertEqual(checked,self.spec['backend_provenance'])
        self.assertEqual(checked['diagnostic_dll'],c.LIBRARY)
        self.assertNotEqual(checked['diagnostic_dll'],checked['original_dll'])
        self.assertFalse(self.spec['official_release'])
        self.assertFalse(self.summary['physical_service_validity_established'])
        self.assertFalse(self.summary['admitted'])
        self.assertIsNone(self.summary['formal_rank'])
        self.assertEqual(self.summary['acquired'],self.summary['planned'])
        self.assertEqual(self.summary['freeze_sha256'],FREEZE)
        self.assertEqual(set(c.CAPACITY),set(self.summary['outcomes']))
        for key in c.CAPACITY:
            for arm,(role,alias) in c.ARM_MAP.items():
                native=panels['guest/'+role+'/'+key]['arms'][alias]
                pin=self.spec['cells'][key]['expected_native'][arm]
                self.assertEqual(pin,{k:native[k] for k in ['inp','binary','direct']})

    def test_identity_and_dual_judge(self):
        for cell in self.original['candidates']:
            key=cell['key']
            folder=TRIAL/key
            approved=c.profile(cell)
            pair=folder/'pair'
            clean=folder/'clean'
            self.assertEqual(c.read(folder/'profile.json'),approved)
            self.assertEqual(c.read(pair/'approved-profile.json'),approved)
            self.assertEqual(c.read(pair/'profile.json'),c.bind(approved))
            self.assertEqual(c.read(clean/'profile.json'),c.bind(approved))
            self.assertEqual(c.read(pair/'detector.json')['sha256'],c.MONITOR)
            old=c.read(c.GUEST/'study2'/key/'pair/evaluation.json')['identities']
            for case,maintenance in [(pair,True),(clean,False)]:
                profile=c.read(case/'profile.json')
                result=c.read(case/'evaluation.json')
                self.assertEqual(profile['brief'],self.original['brief'])
                self.assertEqual(profile['objects']['manifest']['backend'],c.BACKEND)
                self.assertEqual(profile['objects']['manifest']['subsystems'][0]['resource'],c.RESOURCE)
                self.assertEqual(result['identities'],design_ids(profile['objects'],maintenance))
                for field in ('family','observation','defense'):
                    self.assertEqual(old[field],result['identities'][field])
                for field in ('physical','cohort','run','pair'):
                    self.assertNotEqual(old[field],result['identities'][field])
                self.assertIsNone(result['formal_rank'])
                self.assertEqual(result['detector_digest'],c.MONITOR)
                self.assertEqual([a['valid'] for a in result['arms']],[3540,3540])
                if maintenance:
                    self.assertEqual(result['arms'][1]['starts'],[366])
                else:
                    self.assertEqual(result['events'],[])
                    self.assertIsNone(result['outcome']['first_incremental'])
                    self.assertIsNone(result['development']['rank_score'])
                    self.assertIn('NO_EVENTS',result['development']['reasons'])
            for side,physical in [('reference','reference'),('case','normal')]:
                for name in ['scores.json','observations.json']:
                    self.assertEqual(c.digest(clean/side/name),c.digest(pair/physical/name))

    def test_native_dossier(self):
        samples=0
        scored=0
        for cell in self.original['candidates']:
            key=cell['key']
            folder=TRIAL/key
            pair=folder/'pair'
            manifest=c.read(pair/'manifest.json')
            backend=c.read(pair/'backend.json')
            self.assertEqual(c.digest(pair/'manifest.json'),self.summary['outcomes'][key]['manifest_sha256'])
            self.assertEqual(manifest['outputs'],c.inventory(pair,'manifest.json'))
            self.assertEqual(manifest['sources'],self.spec['sources'])
            self.assertFalse(manifest['admitted'])
            for arm in c.ARM_MAP:
                data=pair/arm
                expected=self.spec['cells'][key]['expected_native'][arm]
                for name,field in [('hydraulic.inp','inp'),('hydraulic.bin','binary'),('observed.csv','direct')]:
                    self.assertEqual(c.digest(data/name),expected[field])
                with (data/'observed.csv').open(newline='') as f:
                    rows=list(csv.DictReader(f))
                self.assertEqual([int(r['tick']) for r in rows],list(range(3601)))
                self.assertEqual(backend[arm]['engine_sha256'],c.LIBRARY)
                self.assertEqual(backend[arm]['api_version'],20300)
                self.assertFalse(backend[arm]['official_release'])
                c.guard_peak(backend[arm]['direct_peak_lps'],backend[arm]['binary_peak_lps'])
                scores=c.read(data/'scores.json')
                self.assertEqual([r[:2] for r in scores],[[i,i] for i in range(3600)])
                self.assertEqual(c.read(data/'timing.json')['watchdog_s'],2.)
                self.assertEqual(c.read(data/'timing.json')['samples'],3600)
                samples+=len(scores)
                scored+=sum(t>=60 for t,_,_ in scores)
        self.assertEqual(samples,32400)
        self.assertEqual(scored,self.spec['budget']['unique_scored_opportunities'])
        self.assertEqual(scored,31860)

    def test_failures_and_no_reuse(self):
        for trial,pin,reason in [('trial01','ac85fe3205800574c0cdeda67cdeeb7e79bac290afed76764cf4afa6c8494dee','Fraction'),
                                 ('trial02','cd0c0744963173fb806633b061d079e8fe9ddd2454c0ba66ed02b7128fc5a26b','Metric mismatch')]:
            folder=c.OUT/trial
            self.assertEqual(c.digest(folder/'receipt.json'),pin)
            self.assertEqual(c.inventory(folder,'receipt.json'),c.read(folder/'receipt.json'))
            report=c.read(folder/'result.json')
            self.assertEqual(report['acquired'],0)
            for key,row in report['outcomes'].items():
                self.assertEqual(row['status'],'failed')
                self.assertIn(reason,row['detail'])
                self.assertFalse((folder/key/'pair/evaluation.json').exists())
        with self.assertRaises(ValueError):
            c.run(TRIAL,'0'*64)


if __name__=='__main__':
    unittest.main(verbosity=2)
