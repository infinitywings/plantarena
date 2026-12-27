"""Standard-library recovery ledger tests and mutation controls. No native execution."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('recovery',ROOT/'setup/audit_recovery_bench.py')
r = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(r)
G = r.read(ROOT/'configs/design/recovery_gate_v1.json')['gates']
DATA = r.POOL/'bench04'
INTERRUPTED = r.POOL/'bench03'


class Controls(unittest.TestCase):
    def test_hysteresis_and_integer_start_vs_legacy(self):
        z = dict(mP=20000,mEv=1,mCond=1.16,mB=.025,analyzer=0,mBT=298,bAnalyzer=0,
                 pipeAnalyzer=0,mOutletT=298,levelSignal=94)
        prev = dict(state=0,lot=1,since=0,trip=False,entered=0,integral=0,extracting=False)
        legacy = r.control(z,199.999999999997,prev)
        revised = r.control(z,199.999999999997,prev,1000)
        self.assertEqual((legacy['state'],revised['state'],revised['since']),(0,1,200))
        self.assertTrue(revised['extracting'])
        self.assertTrue(r.control(dict(z,mCond=1.021),0,revised,1001)['extracting'])
        self.assertFalse(r.control(dict(z,mCond=1.02),0,revised,1001)['extracting'])
        self.assertFalse(r.control(dict(z,mCond=1.159),0,prev,1001)['extracting'])
        self.assertEqual(r.control(dict(z,mP=40000),0,revised,1001)['state'],9)

    def test_return_permission_uses_observed_signals(self):
        z = dict(mP=20000,mEv=.345,mCond=1,mB=.75,analyzer=2,mBT=306,bAnalyzer=2,
                 pipeAnalyzer=2,mOutletT=307,levelSignal=94)
        prev=dict(state=5,lot=1,entered=101,since=20.2,trip=False,integral=0,extracting=False)
        self.assertEqual(r.control(z,0,prev,140)['state'],5)
        open_state = r.control(z,0,prev,141)
        self.assertEqual((open_state['state'],open_state['divert']),(6,False))
        self.assertTrue(r.control(dict(z,levelSignal=99.8),0,open_state,142)['divert'])
        self.assertTrue(r.control(dict(z,pipeAnalyzer=1.95),0,open_state,142)['divert'])
        self.assertTrue(r.control(dict(z,mOutletT=308.16),0,open_state,142)['divert'])

    def test_refinement_delta_and_missing_transition(self):
        x=dict(end=dict(acceptedKg=1.2),accepted_origins_kg=[.6,.6],
               transitions=[dict(lot=1,state=1,entered_s=200)])
        self.assertTrue(r.refinement(x,x,G)['passed'])
        self.assertFalse(r.refinement(x,dict(x,end=dict(acceptedKg=1.23)),G)['passed'])
        self.assertFalse(r.refinement(x,dict(x,transitions=[]),G)['passed'])
        self.assertFalse(r.refinement(x,dict(x,transitions=[dict(x['transitions'][0],entered_s=202.2)]),G)['passed'])

    def test_account_each_lot_not_just_total_return(self):
        lot = dict(feed_kg=2.,accepted_kg=.6,measured_flow_rows=5,mean_return_ppm=2.)
        z = dict(arm='normal',maxima={},accepted_origins_kg=[.6,.6],drawn_origins_kg=[.01,.02],
                 end=dict(trip=False,condensateKg=2.8),lots=[lot,lot],
                 transitions=[dict(lot=i,state=k) for i in (1,2) for k in range(1,8)]+[dict(lot=2,state=8)])
        self.assertTrue(all(r.check_limits(z,G,True).values()))
        changed = dict(z,lots=[dict(lot,accepted_kg=.8),dict(lot,accepted_kg=.4)])
        self.assertFalse(r.check_limits(changed,G,True)['each_return'])
        self.assertFalse(r.check_limits(dict(z,drawn_origins_kg=[.02,0.]),G,True)['each_origin_drawn'])
        self.assertFalse(r.check_limits(dict(z,lots=[lot,dict(lot,feed_kg=1.49)]),G,True)['each_feed'])
        for name in ('full','unheated'):
            status=dict(z,arm=name,end=dict(trip=False,acceptedKg=1e-5,drawKg=0.,headroom=False))
            self.assertFalse(r.check_limits(status,G,True)['no_delivery'])


@unittest.skipUnless((DATA/'normal/trace.csv').is_file(),'Requires the bench04 archive')
class NativeEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=list(r.records(DATA/'normal/trace.csv',250,{},v2=True))
        cls.initial=cls.rows[0][1]

    def test_signs_and_double_counted_stock(self):
        z=self.initial
        opening=r.opening(z)
        self.assertAlmostEqual(opening['mass_kg'],110.01573063937936)
        self.assertAlmostEqual(opening['marker_kg'],.000208)
        self.assertAlmostEqual(opening['energy_J'],28412601.59152286)
        for key in ('shaftJ','ambientJ','mechanicalJ','utilityWork','sourceJ'):
            changed=dict(z)
            changed[key]+=123
            self.assertAlmostEqual(r.residuals(changed,opening)['energy_J'],-123)
        for key in ('lineJ','rejectJ','condensateJ','stockJ','hotE','coldE','drawJ','evapJ','condJ','bJ'):
            changed=dict(z)
            changed[key]+=123
            self.assertAlmostEqual(r.residuals(changed,opening)['energy_J'],123)
        bad=r.residuals(dict(z,acceptedKg=.1,acceptedJ=123.,acceptedT=1e-6),opening)
        self.assertAlmostEqual(bad['mass_kg'],0)
        self.assertAlmostEqual(bad['stock_mass_kg'],-.1)
        self.assertAlmostEqual(bad['stock_energy_J'],-123)
        self.assertAlmostEqual(bad['stock_marker_kg'],-1e-6)

    def test_origin_track_mixing_and_marker_tamper(self):
        z=dict(self.initial)
        origin = r.opening(z)
        for i in (1,2):
            for key,value in dict(pumped=.625,lineOrigin=.005,bOrigin=.01,rejectOrigin=.01,
                                  stockOrigin=.54,drawOrigin=.06,acceptedOrigin=.60).items():
                z[f'{key}[{i}]']=value
        res=r.residuals(z,origin)
        self.assertTrue(all(abs(v)<1e-12 for k,v in res.items() if k.startswith('origin_')))
        z['stockOrigin[1]']+=.001
        z['stockOrigin[2]']-=.001
        z['lineMarker']+=1e-9
        res=r.residuals(z,origin)
        self.assertGreater(res['origin_1_stock_kg'],G['origins_kg'])
        self.assertLess(res['origin_2_whole_kg'],-G['origins_kg'])
        self.assertGreater(res['marker_kg'],G['marker_kg'])

    def test_timestamped_state_and_physical_mutations(self):
        tick,row=self.rows[-1]
        self.assertEqual(tick,1250)
        for field,value in [('state',7),('scanNumber',1251),('entered',101),('extracting',1),
                            ('evapP',51000),('bKg',4),('rawKg',10),('accepted',.01),('drawKg',1)]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                changed=self.rows[:-1]+[(tick,dict(row,**{field:value}))]
                r.arm_trace(changed,'normal',G,False,True,{})
        for field,amount in [('lineJ',110.),('hotKg',.001),('evMarker',1e-9),('drawOrigin[1]',1e-5)]:
            with self.subTest(field=field):
                trial=self.rows[:-1]+[(tick,dict(row,**{field:row[field]+amount}))]
                if field=='evMarker':
                    with self.assertRaises(ValueError):
                        r.arm_trace(trial,'normal',G,False,True,{})
                else:
                    self.assertFalse(r.arm_trace(trial,'normal',G,False,True,{})['checks']['balances'])

    def test_interrupted_v1_cannot_pass(self):
        x=r.review(INTERRUPTED,'normal',1770.8)
        old=x['arms']['normal']
        self.assertTrue(x['verified'],x['failures'])
        self.assertFalse(x['bench_pass'])
        self.assertEqual((old['trace']['raw_rows'],old['trace']['unique_grid']),(9063,8855))
        self.assertEqual(old['exposure']['condensate_threshold_crossings'],1112)
        self.assertAlmostEqual(old['first_fill_offset_s'],.2)
        self.assertEqual(x['prior_failures']['bench03']['partial_bytes'],398)
        with self.assertRaises(ValueError):
            r.review(INTERRUPTED)

    def test_four_equal_prefixes_no_promotion(self):
        for arm in r.ARMS:
            with self.subTest(arm=arm),patch('subprocess.Popen',side_effect=AssertionError('Native launch')):
                result=r.review(DATA,arm,846.4)
                self.assertTrue(result['verified'],result['failures'])
                self.assertFalse(result['bench_pass'])
                trial=result['arms'][arm]
                self.assertEqual(trial['transitions'][0]['raw_scan'],1000)
                self.assertEqual(trial['trace']['extra_rows'],208)
                self.assertEqual(trial['scan_evidence']['missing'],[4232])
                self.assertEqual(len(trial['extraction_edges']),0 if arm=='unheated' else 4)
                self.assertAlmostEqual(trial['end']['drawKg'],0 if arm=='full' else 6)

    def test_reject_original_build_pin_on_updated_data(self):
        with self.assertRaisesRegex(ValueError,'Build pin'):
            r.bind(DATA,r.ORIGINAL)

    @unittest.skipUnless(all((DATA/k/'receipt.json').is_file() for k in r.ARMS),'Waiting for four native receipts')
    def test_closed_campaign_evidence_disposition(self):
        x=r.review(DATA)
        self.assertTrue(all(row['complete'] for row in x['arms'].values()),x['failures'])
        self.assertEqual(x['bench_pass'],not x['failures'])
        self.assertFalse(x['whole_plant_qualified'])
        self.assertFalse(x['admitted'])


if __name__=='__main__':
    unittest.main()
