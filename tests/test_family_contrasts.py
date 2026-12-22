"""Pure fixture-only checks of registered water contrast arithmetic."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sim.profile_demo.family_contrasts import analyze


RULES = ('rolling','inventory','candidate')


def experiment():
    rows = []
    for demand, tank in [('4',12.),('3.97137',11.5),('5',8.),('3',16.)]:
        for join,filters,outlets in product(('downstream','upstream'),(1,2),(1,2)):
            ident = f'case_{len(rows)+1:03}'
            delta = 12+(join=='upstream')*4-2*filters
            monitors = {k:dict(eligible=True,timely=True,false_starts=0,clean_s=5000,occupied_clean_s=0,
                               silent_s=20,lead_s=25,reasons=[]) for k in RULES}
            rows.append(dict(id=ident,spec=dict(demand_lps=demand,capacity_m3=tank,join=join,filters=filters,
                        outlets=outlets,split='equal'),status='verified',reference_l=2.,case_l=2.+delta,
                        excess_l=float(delta),onset_s=900,recovery_s=1900,qualifying_s=100,monitors=monitors,
                        public_group=ident,reasons=[]))
    for source in rows[:8][::-1]:
        rows.append(dict(deepcopy(source),id=f'case_{len(rows)+1:03}'))
    return dict(version='plantarena.water_family.report.v1',plan_sha256='f'*64,roster=list(RULES),rows=rows,
                coverage={},brief='A water delivery study',assumptions=[],admitted=False,formal_rank=None)


def veto(r,status='withheld'):
    for k in ('reference_l','case_l','excess_l','onset_s','recovery_s','qualifying_s','public_group'):
        r[k]=None
    r.update(status=status,monitors={},reasons=['GUARD'])


class Registered(unittest.TestCase):
    def test_order_directions_and_native_units(self):
        s = experiment()
        backup = deepcopy(s)
        report = analyze(s)
        self.assertEqual(s,backup)
        self.assertEqual(report['primary_coverage']['planned'],32)
        self.assertEqual(report['repeats']['matches'],8)
        self.assertEqual(report['repeats']['rows'][0]['initial'],'case_008')
        self.assertEqual(report['repeats']['rows'][-1]['initial'],'case_001')
        self.assertIsNone(report['formal_rank'])
        self.assertFalse(report['admitted'])
        names = ('join','filters','outlets')
        for name,sign in zip(names,('positive','negative','zero')):
            result = report['pooled'][name]
            self.assertEqual((result['planned'],result['matched']),(16,16))
            self.assertEqual(result['physical']['excess_l']['layout_signs'][sign],16)
            self.assertEqual(result['physical']['excess_l']['ordered_public_pairs'],16)
        specs = {r['id']:r['spec'] for r in s['rows']}
        for panel in report['panels']:
            self.assertEqual(len(panel['contrasts']),12)
            for edge in panel['contrasts']:
                x,y = specs[edge['left']],specs[edge['right']]
                self.assertEqual([k for k in x if x[k]!=y[k]],[edge['factor']])
                self.assertEqual(edge['delta']['excess_l'],dict(join=4,filters=-2,outlets=0)[edge['factor']])
        json.dumps(report,allow_nan=False)

    def test_repeats_change_only_controls(self):
        s = experiment()
        baseline = analyze(s)
        s['rows'][32]['public_group']='drift'
        s['rows'][33].update(case_l=55.,excess_l=53.)
        s['rows'][34]['monitors']['candidate'].update(lead_s=-10,timely=False)
        veto(s['rows'][35],'failed')
        a = analyze(s)
        self.assertEqual(a['pooled'],baseline['pooled'])
        self.assertEqual(a['panels'],baseline['panels'])
        checks = a['repeats']
        self.assertEqual((checks['matches'],checks['disagreements'],checks['unavailable']),(4,3,1))
        self.assertFalse(checks['rows'][0]['public_group_match'])
        self.assertFalse(checks['rows'][1]['outcome_fields_match']['case_l'])
        self.assertIn('timely',checks['rows'][2]['changed_monitor_fields']['candidate'])
        self.assertFalse(checks['rows'][3]['status_match'])
        self.assertIsNone(checks['rows'][3]['observed_match'])

    def test_public_duplicate_and_mixed_signs(self):
        s = experiment()
        s['rows'][1]['public_group']='case_001'
        s['rows'][5]['public_group']='case_005'
        s['rows'][5].update(case_l=8.,excess_l=6.)
        result = analyze(s)
        pooled = result['pooled']
        self.assertEqual(result['primary_coverage']['public_groups'],30)
        self.assertEqual(pooled['join']['physical']['excess_l']['ordered_public_pairs'],15)
        self.assertEqual(pooled['join']['physical']['excess_l']['public_pair_signs']['mixed'],1)
        self.assertEqual(pooled['outlets']['equal_public_input'],2)
        self.assertEqual(pooled['outlets']['monitors']['rolling']['eligible_distinct_input_edges'],14)

    def test_no_event_censoring_and_vetoes(self):
        s = experiment()
        a = s['rows'][0]
        a.update(onset_s=None, recovery_s=None, qualifying_s=0,reference_l=2.,case_l=2.,excess_l=0.)
        for m in a['monitors'].values():
            m.update(timely=None,eligible=False,silent_s=0,lead_s=None,reasons=['NO_EVENTS'])
        s['rows'][1]['recovery_s']=None
        veto(s['rows'][2])
        veto(s['rows'][3],'failed')
        result = analyze(s)
        cov = result['primary_coverage']
        self.assertEqual(cov['status'],{'verified':30,'withheld':1,'failed':1})
        self.assertEqual(cov['recovery'],dict(no_event=1,right_censored=1,confirmed=28))
        join = result['pooled']['join']
        self.assertEqual((join['planned'],join['matched'],join['unavailable']),(16,14,2))
        self.assertEqual(join['physical']['onset_s']['observed'],13)
        self.assertEqual(join['physical']['recovery_s']['observed'],12)
        self.assertEqual(join['physical']['onset_to_recovery_s']['missing'],4)
        self.assertEqual(join['monitors']['inventory']['joint_eligible'],13)
        self.assertIsNone(result['panels'][0]['contrasts'][0]['delta']['recovery_s'])

    def test_early_but_ineligible_and_post_onset(self):
        s = experiment()
        rule = 'candidate'
        s['rows'][0]['monitors'][rule].update(eligible=False,reasons=['OCCUPANCY'],occupied_clean_s=200)
        for i,lead in enumerate((None,0,-1),1):
            s['rows'][i]['monitors'][rule].update(timely=False,lead_s=lead)
        result = analyze(s)
        row = result['primary_coverage']['monitors'][rule]
        self.assertEqual(row['warning'],dict(early=29,no_matched_alarm=1,at_onset=1,late=1))
        self.assertEqual(row['early_but_ineligible'],1)
        self.assertEqual(row['early_with_silent_seconds'],29)
        joint = result['pooled']['join']['monitors'][rule]
        self.assertEqual(joint['joint_eligible'],15)
        self.assertEqual(joint['timely_right_only'],3)
        self.assertEqual(joint['exact_signs']['lead_s']['observed'],14)

    def test_empty_evidence(self):
        s = experiment()
        for r in s['rows']:
            veto(r)
        result = analyze(s)
        self.assertEqual(result['repeats']['matches'],0)
        self.assertEqual(result['repeats']['status_matches'],8)
        self.assertEqual(result['repeats']['unavailable'],8)
        self.assertEqual(result['pooled']['filters']['physical']['excess_l']['missing'],16)
        self.assertEqual(result['pooled']['filters']['monitors']['rolling']['timely_both'],0)

    def test_reject_drift_and_impossible_metrics(self):
        for i in range(10):
            s = experiment()
            r = s['rows'][0]
            if i==0:
                s['rows'].pop()
            elif i==1:
                s['roster'].reverse()
            elif i==2:
                s['rows'][32]['spec']['join']='downstream'
            elif i==3:
                r['spec']['filters']=True
            elif i==4:
                r['spec']['demand_lps']='4.001'
            elif i==5:
                r['excess_l']=float('nan')
            elif i==6:
                r['monitors']['rolling']['lead_s']=-1
            elif i==7:
                r['monitors']['rolling']['eligible']=False
            elif i==8:
                r['status']='failed'
            elif i==9:
                s['rows'][39]['id']='case_001'
            with self.subTest(i=i),self.assertRaises(ValueError):
                analyze(s)


if __name__=='__main__':
    unittest.main(verbosity=2)
