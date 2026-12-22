"""Margin observer boundary conditions and optional historical prefix comparison."""
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

SCRIPT=Path(__file__).resolve().parents[1]/'setup/review_joint_margin.py'
spec=importlib.util.spec_from_file_location('margin',SCRIPT)
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class Tests(unittest.TestCase):
    def test_join_exactly_on_limit(self):
        self.assertEqual(m.join_state(39999,None)['remaining_s'],.1)
        self.assertEqual(m.join_state(40000,None)['state'],'awaiting_scan')
        self.assertEqual(m.join_state(40001,40000)['state'],'opportunity_observed')
        self.assertEqual(m.join_state(40001,40000)['observed_margin_s'],0)
        with self.assertRaises(ValueError):
            m.join_state(40000,40000)

    def test_late_opportunity_never_clears_latch(self):
        self.assertTrue(m.join_state(40001,None)['inferred_timeout'])
        late=m.join_state(46000,40001)
        self.assertTrue(late['inferred_timeout'])
        self.assertEqual(late['observed_margin_s'],-.1)
        self.assertEqual(m.join_state(46000,39999)['observed_margin_s'],.1)

    def test_temperature_and_receipt_boundaries(self):
        line=SimpleNamespace(index=1,step=0,phase='cool',discharging=True,batches=[],cip={})
        z={'wet.measuredReactorTemperature[1]':309.15,'wet.reactorTemperature[1]':309.1,
           'wet.cold.reservoirTemperature':308.,'wet.cold.heatToLoad[1]':-180,
           'wet.cold.branchFlow[1]':.27}
        for key in ('measuredReceiverMass','measuredReactorMass','measuredBufferMass','reactor.mass',
                    'waste.mass','toReceiver.transferredMass','stockFeed.transferredOrigin[1]',
                    'stockFeed.transferredOrigin[2]'):
            z['wet.line[1].'+key]=1.
        report=m.lane(z,line)
        self.assertEqual(report['first_join_mass_margin_kg'],-5.)
        self.assertEqual(report['sensor_minus_release_K'],0.)
        self.assertEqual(len(report['first_join_blockers']),3)
        line.step=1
        line.phase='cip_fill'
        line.discharging=False
        line.batches=[{'complete':True}]
        z['wet.line[1].measuredReceiverMass']=6.
        self.assertEqual(m.lane(z,line)['first_join_blockers'],[])
        self.assertIsNone(m.lane(z,line)['sensor_minus_release_K'])

    def test_no_cross_stage_extrapolation(self):
        def sample(t,temperature,phase='cool',index=0):
            return dict(second=t,cold_reservoir_K=300,lanes=[dict(measured_K=temperature,
                        phase=phase,program_index=index)])
        before=sample(100,314)
        self.assertIsNone(m.trend([before],sample(190,300)))
        self.assertEqual(m.trend([before],sample(200,310))['measured_cooling_K_per_s'],[-.04])
        for after in (sample(200,310,'release'),sample(200,310,index=2)):
            self.assertEqual(m.trend([before],after)['measured_cooling_K_per_s'],[None])

    def test_pre_scan_match(self):
        z={field:0. for field in m.CHECK_FIELDS.values()}
        z.update(time=10.,rejectedCommits=0.)
        entry={field:0. for field in m.CHECK_FIELDS}
        entry.update(tick=100,phase=['cool','wait'])
        lines=[SimpleNamespace(phase=p) for p in entry['phase']]
        m.row_check(100,z,entry,lines)
        for key in m.CHECK_FIELDS:
            with self.assertRaises(ValueError):
                m.row_check(100,z,dict(entry,**{key:2}),lines)
        with self.assertRaises(ValueError):
            m.row_check(100,z,dict(entry,phase=['cool','cool']),lines)
        with self.assertRaises(ValueError):
            m.row_check(99,z,None,lines)

    @unittest.skipUnless(os.getenv('PLANTARENA_WET_OBSERVE')=='1','Optional raw checkpoint')
    def test_prefix_agrees_with_owner_review(self):
        original=m.ROOT/'docs/evidence/plantarena-recovery-20261222/joint/live05/live05-prefix04.json'
        full=json.loads(original.read_bytes())
        check=m.observe(24000)
        self.assertFalse(check['verified'])
        self.assertEqual(check['issues'],[])
        self.assertEqual(check['join']['state'],'pending')
        self.assertEqual(check['through_s'],2400)
        for member in ('progress.jsonl','native.csv'):
            self.assertEqual(full['source_prefixes'][member],check['source_prefixes'][member])
        for key in m.THERMAL:
            self.assertEqual(check['energy'][key]['peak_J'],full['balance']['peaks'][key])
        for one,two in zip(check['track'][-1]['lanes'],full['lines'],strict=True):
            self.assertEqual(one['phase'],two['phase'])
            self.assertEqual(one['reactor_K'],two['reactor_K'])


if __name__=='__main__':
    unittest.main(verbosity=2)
