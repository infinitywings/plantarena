"""Controls for the release-to-dose reader and six-archive replay."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import math
import os
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import measure_dose_path as d


def packet(mass, concentration, *tags):
    return (mass, mass*concentration*2e-6, *(tags or (0.,0.)))


def example():
    # A measured 1 kg hose outlet combines 0.035 kg prior feed with 0.965 kg
    # incoming liquid. The retained mass stays constant while marker changes.
    trace = dict(bulk=packet(2.,.3),receiver=packet(1.,.3),buffer=packet(1.,.3),
                 line=packet(.025,.3), hose=packet(.035,.3),off=packet(.035,0.),
                 input=d.ZERO, inlet=d.ZERO, output=d.ZERO, inactive=d.ZERO,
                 delivered_J=0.,receiver_reading=1.,buffer_reading=1.)
    cfg = dict(batch_kg=18.,allowance_kg=2.,target=.6,prior=.3,planned=.6+.3*2/18.)
    released = dict(plan=cfg,entry=trace,delivered=packet(18.,cfg['planned']))
    grant = dict(trace,receiver=packet(19.,.6),buffer=packet(1.,.6),bulk=packet(20.,.6),
                 input=released['delivered'], receiver_reading=19.)
    out = packet(1.,.6-.035*.3)
    last = dict(grant,receiver=packet(18.,.6),hose=packet(.035,.6),output=out,delivered_J=100000.)
    close = dict(grant,output=packet(.997,.6-.035*.3/.997))
    return released,grant,close,last


class Composition(unittest.TestCase):
    def test_retention_effect_with_equal_hose_masses(self):
        r,a,b,c = example()
        val = d.dose(a,c,b,r,False)
        self.assertAlmostEqual(val['signed_share_terms']['hose_retention'],-.0105)
        self.assertAlmostEqual(val['historical_comparison']['difference'],-.0105)
        self.assertAlmostEqual(val['included_tail']['mass_kg'],.003)
        self.assertAlmostEqual(val['share_residual'],0.)
        self.assertAlmostEqual(val['inlet_from_receiver']['marker_equivalent_share'],.6)
        self.assertIsNone(d.dose(a,c,b,r,True)['historical_comparison'])

    def test_nonconstant_feed_and_separate_origin_effects(self):
        out = packet(1.,.40, .004, .003)
        hose_change = (.002,.001*2e-6,.0003,-.0005)
        parts = d.signed(out,hose_change,packet(5.,.41,.01,.02))
        for x in parts.values():
            self.assertAlmostEqual(x['through_quiet']-x['receiver_at_grant'],
                                   x['feed_minus_receiver'] + x['retention_effect'])
        self.assertGreater(parts['origin_2']['retention_effect'],0.)
        self.assertLess(parts['origin_1']['retention_effect'],0.)

    def test_reject_missing_hose_or_upstream_inventory(self):
        r,a,b,c = example()
        c['off'] = packet(.036,0.)
        with self.assertRaisesRegex(ValueError,'inlet ledger'):
            d.dose(a,c,b,r,False)
        r,a,b,c = example()
        a['line'] = packet(.025,.4)
        with self.assertRaisesRegex(ValueError,'Release to receiver'):
            d.dose(a,c,b,r,False)
        with self.assertRaises(ValueError):
            d.signed(d.ZERO,d.ZERO,packet(1.,0.))

    def test_actual_heel_and_prior_pot_effects(self):
        r,a,_,_ = example()
        r = deepcopy(r)
        r['entry']['bulk'] = packet(2.1,.28)
        a['output'] = packet(.1,.18)
        a['receiver'] = packet(19.,(19.*.6+.28*2.1-.6-.018)/19.)
        p = d.release_partition(r,a)
        self.assertAlmostEqual(p['contributions']['bulk_mass'],-.03/19.)
        self.assertAlmostEqual(p['contributions']['bulk_marker'],-.042/19.)
        self.assertAlmostEqual(p['contributions']['prior_hose_feeds'],.042/19.)
        self.assertAlmostEqual(p['signed_residual'],0.)

    def test_preserved_checkpoint_anchor(self):
        with self.assertRaisesRegex(ValueError,'Checkpoint digest'):
            d.evaluate(iter(()),b'{}',d.inv.CHECKPOINT)
        with self.assertRaisesRegex(ValueError,'header'):
            d.evaluate(iter([b'time,mass\r\n']),(d.inv.OBSERVED/'live05-prefix10.json').read_bytes(),
                       d.inv.CHECKPOINT)

    @unittest.skipUnless(os.getenv('PLANTARENA_WET_OBSERVE')=='1','Full six-archive check')
    def test_first_cycle(self):
        data = d.audit()
        self.assertEqual(data['rows'],64301)
        self.assertEqual([f['sample'] for f in data['failures']],[28787,28791,34199])
        self.assertFalse(data['admitted'])
        for lane,n in zip(data['lines'],(18,17)):
            self.assertEqual(len(lane['slots']),n)
            self.assertEqual(lane['settled_second_pots'],0)
            self.assertFalse(lane['settled_second_origins_over_1mg'])
            self.assertIsNone(lane['pending'])
            self.assertEqual(len(lane['releases']),1)
            self.assertEqual(lane['slots'][0]['kind'],'prime' if lane['head']=='B' else 'pot')
            for shot in lane['slots']:
                before = shot['receiver']['marker_equivalent_share']
                now = shot['through_quiet']['marker_equivalent_share']
                terms = shot['partition']['marker_equivalent']
                self.assertAlmostEqual(now-before,terms['feed_minus_receiver']+terms['retention_effect'])
                self.assertAlmostEqual(now-lane['releases'][0]['plan']['target'],
                     math.fsum(shot['signed_share_terms'].values()) + shot['share_residual'])

    def test_second_batch_pending_without_completed_credit(self):
        from unittest.mock import patch
        lane = SimpleNamespace(index=1, head='A', p='wet.line[1].', expected=[], phase='done')
        path = d.PathWitness(lane)
        r,grant,close,final = example()
        r.update(batch=1,start_tick=100,first_command_tick=100,stop_tick=120,
                 entry_to_stop=r['delivered'])
        second = dict(r,batch=2,start_tick=850,first_command_tick=850,stop_tick=985)
        path.releases = [r,second]
        active = lane.p+'fillA.transferredMass'
        inactive = lane.p+'fillB.transferredMass'
        opening = {active:0.,inactive:0.,'applied[25]':0.,'applied[8]':0.,'stamp':grant}
        cmd = dict(opening)
        cmd['applied[25]'] = 1.
        stop = dict(cmd,stamp=close)
        stop[active] = .997
        quiet = dict(opening,stamp=final)
        quiet[active] = 1.
        with patch.object(d,'frame',side_effect=lambda row,l:row['stamp']):
            path.edge(1000,opening,cmd,500)
            path.edge(1001,stop,quiet,500)
            for t in range(1002,1007):
                path.edge(t,quiet,quiet,500)
            self.assertIsNotNone(path.pending)
            pending = deepcopy(path).report(1007,quiet,
                dict(releases_completed=2,phase='done'),dict(kg=1.,source_kg=[0.,0.],openings=1))
            self.assertEqual(pending['pending']['batch'],2)
            self.assertEqual(pending['settled_second_pots'],0)
            self.assertFalse(pending['settled_second_origins_over_1mg'])
            self.assertEqual(pending['dispositions']['pending']['mass_kg'],1.)
            path.edge(1007,quiet,quiet,500)
            self.assertEqual(path.shots[0]['quiet_tick'],1007)
            post = dict(final,output=packet(1.0000001,.5895))
            report = path.report(1008,dict(quiet,stamp=post),
                dict(releases_completed=2,phase='done'),dict(kg=1.0000001,source_kg=[0.,0.],openings=1))
            self.assertEqual(report['settled_second_pots'],1)
            self.assertEqual(report['dispositions']['batch2']['mass_kg'],1.)
            self.assertAlmostEqual(report['dispositions']['post_quiet']['mass_kg'],1.e-7)
            self.assertFalse(report['settled_second_origins_over_1mg'])
            self.assertIsNone(report['pending'])

    def test_dose_guard_uses_lagged_receiver(self):
        from unittest.mock import patch
        lane = SimpleNamespace(index=1, head='A', p='wet.line[1].', expected=[], phase='done')
        path = d.PathWitness(lane)
        r,a,_,_ = example()
        path.releases = [r]
        a['receiver_reading'] = 1.99774
        row = {lane.p+'fillA.transferredMass':0.,lane.p+'fillB.transferredMass':0.,
               'applied[25]':1.,'applied[8]':0.}
        with patch.object(d,'frame',return_value=a):
            with self.assertRaisesRegex(ValueError,'Public receiver'):
                path.edge(99,row,row,10)
