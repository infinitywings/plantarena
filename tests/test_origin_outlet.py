"""Independent outlet window and mutation checks, including a checkout-only full replay."""
from copy import deepcopy
import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('outlet_reader',ROOT/'setup/audit_origin_outlet.py')
review=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review)
ARCHIVE=ROOT/'docs/evidence/plantarena-recovery-20261222/outlet/traces01.zip'
ZIP='459aac585d42120ab161100a11646f9fa64d0e61d747d0fca075216ac708699f'
SERIES='191066a4a6017f113f73eac3b34a803b35113436b55c7c4f73d59b2093f10fe4'


class Boundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan,cls.stock=review.plans()
        cls.edges={x['tick']:x for x in cls.plan['routes']}

    def test_prior_aperture_and_tail(self):
        for tick,head,expected in [(29336,'2B','pregrant'),(29338,'2B','CUP_B/grant'),
                                   (29428,'2B','CUP_B/tail'),(29463,'2B','idle'),
                                   (29686,'1A','A000/grant'),(29981,'2B','B000/grant'),
                                   (30035,'1A','A000/tail'),(30070,'1A','idle'),
                                   (30093,'1A','absent'),(30338,'2B','B000/tail'),
                                   (30348,'1A','pregrant'),(30373,'2B','idle')]:
            self.assertEqual(review.classify(tick,head,self.edges[tick]),expected)
        self.assertEqual(review.classify(100,'2B',None),'prejoin')
        self.assertEqual(review.classify(30035,'1B',self.edges[30035]),'unused')

    def test_double_or_missing_owner_refused(self):
        for change in (dict(aperture=None),dict(owner='A001'),dict(collector_grant=True),
                       dict(package_grant=True),dict(tail=1)):
            row=deepcopy(self.edges[30035])
            row['A'].update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):
                review.classify(30035,'1A',row)

    def test_signed_unmatched_does_not_cancel_absolute(self):
        s=review.new_state()
        def make(q):
            row={k+h:0. for h in review.HEADS for k in ('mass','chem')}
            row.update({f'head{h}[{j}]':0. for h in review.HEADS for j in (1,2)})
            row['mass1A']=q
            return row
        review.advance(s,make(0.),0,None)
        review.advance(s,make(1e-6),1,None)
        review.advance(s,make(0.),2,None)
        stats=s['unassigned'].summary()
        self.assertEqual(stats['signed']['mass_kg'],0.)
        self.assertEqual(stats['absolute']['mass_kg'],2e-6)
        with self.assertRaisesRegex(ValueError,'Unmatched transfer'):
            review.finish('sealed',s,2,self.plan['criteria'],{})

    def test_control_image_and_epoch_shift(self):
        row={'plant.applied['+str(j)+']':0. for j in range(1,29)}
        row.update({'plant.latch.applied['+str(j)+']':0. for j in range(1,29)})
        for tag in ('consumedAt','consumedEpoch','rejectedCommits'):
            for prefix in ('plant.','plant.latch.'):
                row[prefix+tag]=0.
        row['instruction']=0
        command=[0,0,[0.]*28]
        self.assertEqual(review.actuators(row,command),0)
        for field in ('instruction','plant.rejectedCommits','plant.latch.applied[25]','plant.applied[28]'):
            with self.subTest(field=field),self.assertRaises(ValueError):
                review.actuators(dict(row,**{field:1}),command)

    def test_archive_publication_filter(self):
        for path,raw in [('safe.log',b'path /home/researcher/model.mo'),
                         ('nested/protocol',b'C:\\Users\\local\\model.mo'),
                         ('trace.csv',b'authorization: bearer example'),('../escape',b'')]:
            with self.assertRaises(ValueError):
                review.safe(path,raw)
        review.safe('labelled/simulation.log',b'/mnt/d/CPS/outputs/test/ok')

    def test_wrong_output_scope(self):
        with self.assertRaises(ValueError):
            review.audit(zip_path=ARCHIVE,zip_sha256=ZIP,series_sha256=SERIES,through=1600)
        with self.assertRaises(ValueError):
            review.audit(folder=ROOT,through=30380)
        with self.assertRaises(ValueError):
            review.audit(folder=ROOT,selected=['sealed','sealed'],through=1)


class Checkout(unittest.TestCase):
    def test_left_shift_route_or_wet_commands_refused(self):
        with ZipFile(ARCHIVE) as handle:
            raw=handle.read(review.HISTORY)
        self.assertEqual(review.sha(raw),review.PROJECTION)
        projected=review.parse(raw)
        plan,_=review.plans()
        details=review.history(projected,plan)
        self.assertEqual(details['epochs'],51)
        self.assertEqual(details['post_join_intervals'],1062)
        self.assertEqual(details['checkpoints'],14)
        projected['commands'][2][2][0]=0.
        with self.assertRaises(ValueError):
            review.history(projected,plan)
        projected=review.parse(raw)
        projected['routes'][20]['B']['owner']=None
        with self.assertRaises(ValueError):
            review.history(projected,plan)
        projected=review.parse(raw)
        projected['head_totals'][21][2]+=1e-6
        with self.assertRaisesRegex(ValueError,'packet'):
            review.history(projected,plan)

    def test_trace_boundary_mutations(self):
        with ZipFile(ARCHIVE) as handle:
            with handle.open('labelled/trace.csv') as f:
                chunk=b''.join(f.readline() for _ in range(4))
        rows=list(review.rows(io.BytesIO(chunk),2,{}))
        self.assertEqual([k for k,_ in rows],[0,1,2])
        for wrong in (chunk[:-1],chunk.replace(b'\n0.2,',b'\n0.3,'),chunk.replace(b'\n0.1,',b'\nnan,')):
            with self.assertRaises(ValueError):
                list(review.rows(io.BytesIO(wrong),2,{}))
        z=rows[-1][1]
        z['head1A[1]']=.01
        with self.assertRaisesRegex(ValueError,'Impossible'):
            review.origins(z,2,{},{},review.plans()[0]['criteria'])

    def test_reject_mismatched_zip(self):
        with self.assertRaisesRegex(ValueError,'ZIP digest'):
            review.archive(ARCHIVE,'0'*64)

    def test_no_original_worktree_or_launch(self):
        with patch.object(review,'project',side_effect=AssertionError('No historical filesystem')), \
             patch('subprocess.Popen',side_effect=AssertionError('No native process')):
            result=review.audit(zip_path=ARCHIVE,zip_sha256=ZIP,series_sha256=SERIES)
        self.assertTrue(result['verified'] and result['nozzle_gate'])
        for k in ('admitted','phase_recovery','package_delivery','customer_release','whole_testbed_qualified'):
            self.assertFalse(result[k])
        self.assertIsNone(result['formal_rank'])
        self.assertEqual(result['contrasts']['reference_marker_kg']['checked'],42)
        self.assertEqual(result['contrasts']['paired_mass_kg']['checked'],182286)
        for name,arm in result['arms'].items():
            self.assertEqual(arm['trace']['observations'],30381)
            self.assertEqual(len(arm['commit_samples']),51)
            self.assertEqual(arm['windows']['CUP_B']['intervals'],125)
            self.assertEqual(arm['interval_accounts']['1A/A000/tail']['intervals'],35)
            self.assertEqual(arm['interval_accounts']['2B/B000/tail']['intervals'],35)
            self.assertLess(arm['unmatched']['absolute']['mass_kg'],1e-7)
            for who in ('A000','B000'):
                m=arm['windows'][who]['signed']
                self.assertTrue(.98<=m['mass_kg']<=1.02)
                for k in ('origin1_kg','origin2_kg'):
                    self.assertEqual(m[k]>1e-6,name=='labelled')
        arm=result['arms']['labelled']
        self.assertAlmostEqual(arm['windows']['B000']['signed']['mass_kg'],1.0056366664233722)
        self.assertAlmostEqual(arm['windows']['CUP_B']['signed']['mass_kg'],.2557424920143916)
        self.assertAlmostEqual(arm['windows']['A000']['signed']['origin1_kg'],.0002852437841610261)
        self.assertAlmostEqual(arm['windows']['B000']['signed']['origin2_kg'],.00047017735007872264)
        self.assertLess(arm['interval_accounts']['2A/unused']['signed']['mass_kg'],0.)


if __name__=='__main__':
    unittest.main()
