"""Closed S1 reader controls. Never call a plant service."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'setup'))
import review_collector_campaign as review


class ClosedRun(unittest.TestCase):
    def setUp(self):
        root=review.EVIDENCE
        a=review.read(root/'review07.json')
        receipts=review.read(root.parent.parent/'plantarena-qa-20261221/custody.json')['receipts']
        doses=a['receipts']['measured_after_station_exit']
        counts=a['intervals']
        # Synthetic layer join for negative controls. It does not certify a prefix.
        articles=[dict(uid=uid,closure='REJECT' if uid=='A000' else 'PASS',
                        route=r['route'],removal_s=r['removed_tick']/600,
                        stock_share=doses[uid]['share'],mass_kg=doses[uid]['kg'],first_liquid_s=1.)
                  for uid,r in receipts.items()]
        self.controls=dict(
            physical=a,
            qa=dict(passed=True,samples=counts,physical_grants=3,dry_transactions=5*counts,
                ledger=dict(collector_rows=150,package_rows=2*counts-150),receipts=receipts,mechanical_exits=2,
                customer_released=[],grade_certified=False,assay_performed=False,
                evaluator_only_packet_grades=doses,movement=dict(velocity_consistent=False),controller_restart={}),
            clock=dict(credited=counts*12,controller_updates=counts*12),
            twin=dict(through_s_scans=counts,dry_transactions=counts*5,verified=True,prefix_only=False,customer_release=False),
            hold=dict(coupled=counts,held_wet=100,held_dry=200,stop={}),
            product=dict(filled=3,products=articles))

    def test_no_prefix_as_closed_run(self):
        with self.assertRaises(ValueError):
            review.crosscheck(self.controls)

    def test_distinct_accounting(self):
        self.controls['physical']['scope']='closed interval'
        result=review.crosscheck(self.controls)
        self.assertEqual(result['customer_released'],[])
        self.assertFalse(result['candidate_motion_ok'])
        self.assertEqual(result['first_articles']['B000']['terminal'],'QA')
        self.assertEqual(result['stock_in_process'],1)

    def test_mutants(self):
        mutations=[('qa','grade_certified',True),('qa','customer_released',['B000']),
                   ('qa','mechanical_exits',3),('twin','prefix_only',True),('twin','verified',False),
                   ('clock','credited',1),('hold','held_wet',99),('product','filled',4)]
        for layer,key,value in mutations:
            fake=deepcopy(self.controls)
            fake['physical']['scope']='closed interval'
            fake[layer][key]=value
            with self.subTest(layer=layer,key=key), self.assertRaises(ValueError):
                review.crosscheck(fake)

    def test_reject_wrong_id_or_disposition(self):
        for key,value in [('route','REJECT'),('closure','REJECT'),('mass_kg',0.),
                          ('stock_share',.555),('removal_s',600.)]:
            fake=deepcopy(self.controls)
            fake['physical']['scope']='closed interval'
            next(r for r in fake['product']['products'] if r['uid']=='B000')[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                review.crosscheck(fake)


if __name__=='__main__':
    unittest.main()
