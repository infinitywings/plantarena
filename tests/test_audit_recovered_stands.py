"""Reference controller controls for the independent stand reader. No process launch."""
from copy import deepcopy
import csv
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.materialflow.dose_grant import DoseTwin


def module(name):
    spec = importlib.util.spec_from_file_location(name,ROOT/'setup'/(name+'.py'))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


source = module('recovered_stands')
audit = module('audit_recovered_stands')
PLAN = json.loads((ROOT/'configs/design/recovery_wet_control_v1.json').read_bytes())
NATIVE = os.getenv('PLANTARENA_RECOVERY_NATIVE')


def fixture():
    """Two short scripted releases, a 0.1 s observation delay and real grant logic.

    All non-instrument channels here are test scaffolding. The artificial readings
    exercise attribution only and make no claim of recipe or physical validity.
    """
    row = {'time':0.}
    for lane in ('A','B'):
        row.update(dict.fromkeys(audit.columns(lane).values(),0.))
    for i in (1,2):
        for node in audit.HOLDUPS:
            for j in (1,2):
                row[f'wet.line[{i}].{node}.originMass[{j}]'] = 0.
                row[f'wet.line[{i}].waterFeed.transferredOrigin[{j}]'] = 0.
    row.update({'dummy'+str(i):0. for i in range(618-len(row))})
    seen = dict.fromkeys(source.PUBLIC,0.)
    recipe = SimpleNamespace(lines=[SimpleNamespace(line=i,phase='wait',released=0) for i in (1,2)],
                             release_mode=True,discharge={i:dict(open=False) for i in (1,2)})
    stage = [[],[]]
    bank = source.StandBank(PLAN)
    dose = DoseTwin(source.HEADS)
    witness = audit.StandWitness(PLAN)
    for t in range(115001):
        row['time'] = t*.1
        for lane,i,cmd,bcmd in [('A',1,25,7),('B',2,28,13)]:
            p = f'wet.line[{i}].'
            head = p+'fill'+lane+'.'
            x = 1. if lane=='A' else .25
            k = t-616
            n = t-60615
            first = 0. if k<=0 else x*.5 if k==1 else x if k==2 else x+.001 if k<14 else x+.003
            second = 0. if n<=0 else .50 if n==1 else 1. if n==2 else 1.002 if n<15 else 1.006
            row[head+'transferredMass'] = first+second
            row[head+'transferredTracer'] = 1e-6*(first+second)
            row[head+'transferredEnthalpy'] = 1e5*(first+second)
            row[p+'measuredReceiverMass'] = 6. if 615<=t<=617 or 60615<=t<=60617 else 1.
            row[p+'measuredReactorMass'] = 8. if 610<=t<615 or 60610<=t<60615 else 1.
            row[f'wet.measuredReactorTemperature[{i}]'] = 307.
            row[p+'toBuffer.transferredMass'] = min(5.,max(0,t-610))+min(5.,max(0,t-60610))
            for j in (1,2):
                inline = 3e-5 if n>0 else 0.
                outlet = 0. if n<=0 else 2e-5 if n<15 else 2.1e-5
                row[head+f'transferredOrigin[{j}]'] = outlet
                row[p+f'stockFeed.transferredOrigin[{j}]'] = inline
                row[p+f'buffer.originMass[{j}]'] = inline-outlet
                row[f'wet.admittedOrigin[{j}]'] = 2*inline
            row[f'applied[{cmd}]'] = dose.lanes[lane].fill
            row[f'applied[{bcmd}]'] = float(recipe.lines[i-1].phase=='release')
            row[p+'effectiveFill'+lane] = row[head+'drive.position'] = dose.lanes[lane].fill
            seen[f'line[{i}].measuredReceiverMass'] = row[p+'measuredReceiverMass']
            seen[f'line[{i}].fill{lane}.transferredMass'] = first+second
        witness.add(row)
        if not t:
            continue
        if t==115000:
            bank.finish(t,seen)
            break
        demand = bank.begin(t,seen,recipe,dose)
        if t in (610,615,60610,60615):
            for i,line in enumerate(recipe.lines):
                second = t>=60610
                entering = t in (610,60610)
                rank = 2*int(second)+int(not entering)
                step = None if rank==3 else PLAN['program'][i]['sequence'].split(',')[rank]
                line.phase = 'release' if entering else ('done' if second else 'wait')
                if not entering:
                    line.released += 1
                stage[i].append({'time_s':t/10,'line':i+1,'step':rank,'program_step':step,
                                 'from':'cool' if entering else 'release','to':line.phase})
        dose.scan(t,recipe,seen,demand)
        bank.end(t,seen,recipe,dose)
    return witness,dict(stages=stage,stands=bank.report())


class Witness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader,cls.history = fixture()

    def test_parity_and_attribution(self):
        result = self.reader.report(self.history)
        self.assertTrue(result['passed'],result['failures'])
        self.assertEqual(result['join']['tick'],616)
        self.assertEqual(result['lanes']['A']['booked_pots'],2)
        self.assertEqual(result['lanes']['B']['booked_pots'],1)
        for k in ('A','B'):
            d = result['lanes'][k]['dispositions']
            self.assertAlmostEqual(d['second_batch']['mass_kg'],1.002)
            self.assertAlmostEqual(d['post_quiet']['mass_kg'],.006)
            self.assertAlmostEqual(d['second_batch']['origin_1_kg'],2e-5)
            self.assertAlmostEqual(d['post_quiet']['origin_2_kg'],1e-6)
        self.assertAlmostEqual(result['lanes']['B']['dispositions']['prime']['mass_kg'],.251)
        self.assertAlmostEqual(result['lanes']['B']['slots'][1]['settling_included']['mass_kg'],.002)
        self.assertAlmostEqual(result['lanes']['B']['slots'][1]['post_quiet_excluded']['origin_2_kg'],1e-6)
        self.assertAlmostEqual(result['lanes']['B']['retained_origins'][0]['downstream_kg'],9e-6)
        json.dumps(result,allow_nan=False)

    def test_batch_label_or_tail_mutation(self):
        for key in ('batch','quiet_readback_kg','open_tick','idle_residual_kg','settling_tail_kg'):
            history = deepcopy(self.history)
            history['stands']['receivers']['B']['completed'][1][key] += 1
            result = self.reader.report(history)
            self.assertFalse(result['passed'])
            self.assertTrue(any(x['check']=='stand_record' for x in result['failures']))

    def test_wrong_history_or_measured_commands(self):
        history = deepcopy(self.history)
        history['stages'][0][1]['step']=2
        with self.assertRaises(ValueError):
            self.reader.report(history)
        for key,t,v,reason in [('drain',616,1.,'join_record'),('inactive',616,1.,'wrong_head'),
                               ('effective',617,0.,'head_interlock'),('temp',610,320.,'hot_release')]:
            seen = self.reader.data['A'][key]
            old = seen[t]
            try:
                seen[t]=v
                result = self.reader.report(self.history)
                self.assertFalse(result['passed'])
                self.assertIn(reason,[x['check'] for x in result['failures']])
            finally:
                seen[t]=old

    def test_no_source_credit_for_late_residual(self):
        samples = self.reader.data['B']['Origin[1]']
        saved = samples[60616:60630]
        try:
            for i in range(60616,60630):
                samples[i]=0.
            data = self.reader.report(self.history)
            self.assertFalse(data['passed'])
            self.assertFalse(data['checks']['both_sources_in_each_second_batch'])
            self.assertAlmostEqual(data['lanes']['B']['dispositions']['post_quiet']['origin_1_kg'],2.1e-5)
        finally:
            samples[60616:60630]=saved

    def test_refuse_invalid_series(self):
        reader = audit.StandWitness(PLAN)
        with self.assertRaises(ValueError):
            reader.add(dict(time=0.))
        with self.assertRaises(ValueError):
            reader.report(self.history)

    def test_pending_cannot_earn_second_batch_credit(self):
        pending = deepcopy(self.reader)
        pending.n = 60619
        for lane in pending.data.values():
            for k in lane:
                del lane[k][pending.n:]
        result = pending.report(self.history)
        self.assertFalse(result['passed'])
        for lane in result['lanes'].values():
            self.assertAlmostEqual(lane['dispositions']['pending']['origin_1_kg'],2e-5)
            self.assertEqual(lane['dispositions']['second_batch']['origin_1_kg'],0.)
            self.assertIsNotNone(lane['pending'])

    def test_source_before_second_charge_does_not_count(self):
        seen = self.reader.data['B']['draw[1]']
        old = seen[60600]
        try:
            seen[60600] = 3e-5
            result = self.reader.report(self.history)
            self.assertFalse(result['checks']['both_sources_at_stock_meters'])
        finally:
            seen[60600] = old


@unittest.skipUnless(NATIVE,'Optional live01 prefix')
class Prefix(unittest.TestCase):
    def test_no_releases_before_join(self):
        reader = audit.StandWitness(PLAN)
        with Path(NATIVE).open(encoding='utf8',newline='') as f:
            for raw in csv.DictReader(f):
                reader.add({k:(v=='True' if v in ('True','False') else float(v)) for k,v in raw.items()})
        self.assertEqual(reader.n,3001)
        for lane in ('A','B'):
            measured = reader.data[lane]
            self.assertEqual(max(measured['cmd']),0.)
            self.assertEqual(max(measured['Mass']),0.)
        self.assertIsNone(reader._join({'A':[],'B':[]}))


if __name__ == '__main__':
    unittest.main(verbosity=2)
