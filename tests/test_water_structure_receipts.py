"""Read-only integrity checks for the bounded graph acquisition.

This checks only identity, provenance and detector coverage. The independent
native reviewer owns hydraulic and alarm validation.
"""
from copy import deepcopy
import unittest

from sim.profile_demo import water_structure_pilot as pilot
from sim.profile_demo import study_fairness as reader

TRIAL=pilot.POOL/'trial01'
FREEZE='e56123ca6f61ef52053bfedb591812ff9b9f81ce6e5e238175616a00cc874578'
RECEIPT='1cd5ede1e286fb536a9ba4621f3c6b3a074a8d9f5273a89e7c6cc0778de2106e'


@unittest.skipUnless((TRIAL/'receipt.json').is_file(),'Requires acquisition host raw files')
class NativeAcquisition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec=pilot.read(TRIAL/'freeze.json')
        cls.index=pilot.read(TRIAL/'receipt.json')
        cls.acquired=pilot.read(TRIAL/'acquisition.json')

    def test_inventory_and_original_contract(self):
        self.assertEqual(pilot.digest(TRIAL/'freeze.json'),FREEZE)
        self.assertEqual(pilot.digest(TRIAL/'receipt.json'),RECEIPT)
        self.assertEqual(pilot.inventory(TRIAL,'receipt.json'),self.index)
        self.assertEqual(pilot.read(TRIAL/'started.json'),dict(freeze_sha256=FREEZE,planned=self.spec['order']))
        self.assertEqual(pilot.sources(),self.spec['source_pins'])
        self.assertEqual(pilot.digest(pilot.DETECTOR),self.spec['detector_sha256'])
        self.assertEqual(pilot.digest(pilot.BASELINE),self.spec['prior_decimal_acceptance_sha256'])
        self.assertEqual((self.acquired['freeze_sha256'],self.acquired['planned'],self.acquired['acquired']),
                         (FREEZE,6,6))
        self.assertEqual(set(self.acquired['outcomes']),set(self.spec['order']))
        self.assertFalse(self.acquired['admitted'])
        self.assertIsNone(self.acquired['formal_rank'])

    def test_cell_descriptors_and_binding(self):
        families=set()
        observations=set()
        defenses=set()
        for tag,c in self.spec['cells'].items():
            with self.subTest(tag=tag):
                root=TRIAL/tag
                for name,data in pilot.artifacts(c['case'],c['reserve_join']).items():
                    self.assertEqual(pilot.identity(data),c['descriptors'][name])
                    self.assertEqual(pilot.identity(pilot.read(root/name)),c['descriptors'][name])
                pair=root/'pair'
                manifest=pilot.read(pair/'manifest.json')
                receipt=pilot.read(root/'acquisition.json')
                self.assertEqual(receipt,self.acquired['outcomes'][tag])
                self.assertEqual(receipt['manifest_sha256'],pilot.digest(pair/'manifest.json'))
                self.assertEqual(manifest['outputs'],pilot.inventory(pair,'manifest.json'))
                self.assertEqual(manifest['sources'],self.spec['source_pins'])
                self.assertTrue(manifest['stored_pair'])
                self.assertIsNone(manifest['reused_pair'])
                self.assertLess(manifest['wall_s'],self.spec['controls']['wall_limit_s'])
                profile=pilot.read(root/'profile.json')
                self.assertEqual(profile,pilot.read(pair/'approved-profile.json'))
                participant=deepcopy(profile)
                defense=participant['objects']['defense']
                defense['artifact']='user.d'+self.spec['detector_sha256']+'@0.2.1'
                key=reader.identity({k:v for k,v in defense.items() if k!='id'})
                participant['uses']['defense']=defense['id']='user.monitor.d'+key+'@0.2.1'
                self.assertEqual(pilot.identity(participant),pilot.identity(pilot.read(pair/'profile.json')))
                ids=reader.design_ids(participant['objects'],True)
                self.assertEqual(ids,pilot.read(pair/'evaluation.json')['identities'])
                self.assertEqual(profile['objects']['testbed']['lineage_root'],'water.split_storage@0.3.0')
                families.add(ids['family'])
                observations.add(ids['observation'])
                defenses.add(ids['defense'])
        self.assertEqual((len(families),len(observations),len(defenses)),(2,1,1))

    def test_archived_replication_and_opportunities(self):
        opportunities=0
        exact=0
        for tag,c in self.spec['cells'].items():
            base=TRIAL/tag/'pair'
            old=pilot.OLD/c['case']/'evaluation'
            self.assertEqual(pilot.digest(old/'receipt.json'),c['parent_receipt_sha256'])
            self.assertEqual(pilot.inventory(old,'receipt.json'),pilot.read(old/'receipt.json'))
            for arm in ('reference','case'):
                f=base/arm
                timing=pilot.read(f/'timing.json')
                self.assertEqual((timing['samples'],timing['watchdog_s']),(3600,2.))
                scores=pilot.read(f/'scores.json')
                self.assertEqual([[t,d] for t,d,_ in scores],[[i,i] for i in range(3600)])
                opportunities+=sum(t>=60 for t,_,_ in scores)
                for name,pinned in c['baseline'][arm].items():
                    self.assertEqual(pinned,pilot.digest(old/'base/pair'/arm/name))
                    actual=pilot.digest(f/name)
                    if c['reserve_join']=='downstream':
                        self.assertEqual(actual,pinned)
                        exact+=1
                    elif name=='hydraulic.inp':
                        expected=(old/'base/pair'/arm/name).read_bytes().splitlines()
                        lines=(f/name).read_bytes().splitlines()
                        changed=[(x.split(),y.split()) for x,y in zip(expected,lines,strict=True) if x!=y]
                        self.assertEqual(len(changed),1)
                        a,b=changed[0]
                        self.assertEqual(a[:3],[b'RESERVE_PIPE',b'RESERVE',b'MANIFOLD'])
                        a[2]=b'PUMP_OUT'
                        self.assertEqual(a,b)
        self.assertEqual(exact,30)
        self.assertEqual(opportunities,self.spec['planned_opportunities'])


if __name__=='__main__':
    unittest.main(verbosity=2)
