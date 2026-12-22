"""Terminal clock and public-input tests. No solver, PLC, network or user code."""
from pathlib import Path
import csv
import io
import json
import sys
import unittest
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import run_recovered_plant as run
import audit_recovered_plant as check

DATA=ROOT/'docs/evidence/plantarena-recovery-20261222/joint'


class Stub:
    def __init__(self,mode='ok',end=1200.):
        self.mode=mode
        self.calls=[]
        self.snapshot=dict(time=end,consumedAt=1054.3,consumedEpoch=23.,requestedEpoch=23.,
                           commitRequest=True,rejectedCommits=0)
        self.snapshot.update({f'applied[{j}]':0. for j in range(1,29)})

    async def _step(self,target,phase):
        self.calls.append((target,phase))
        reply=dict(self.snapshot,time=1200.0000000001357)
        if self.mode=='next':
            reply['time']=1200.1
        if self.mode=='unchanged':
            reply['time']=1200.
        if self.mode=='command':
            reply['applied[7]']=1.
        return reply


class Endpoint(unittest.IsolatedAsyncioTestCase):
    async def test_no_excess_request(self):
        stub=Stub(end=300.)
        r=await run.terminal(stub,3000,.2)
        self.assertFalse(r['requested'])
        self.assertEqual(stub.calls,[])

    async def test_clock_edges(self):
        s=Stub()
        r=await run.terminal(s,12000,.2)
        self.assertEqual(s.calls,[(1200.,'terminal_phase_event')])
        self.assertTrue(r['requested'])
        self.assertFalse(r['scored'])
        self.assertEqual(r['controller_invocations'],0)
        self.assertEqual(r['observed_s'],r['predicted_s'])
        self.assertLess(abs(r['observed_s']-r['public_s']),1e-8)

    async def test_next_step_refused(self):
        with self.assertRaisesRegex(ValueError,'terminal observation'):
            await run.terminal(Stub('next'),12000,.2)

    async def test_no_update_refused(self):
        with self.assertRaisesRegex(ValueError,'terminal observation'):
            await run.terminal(Stub('unchanged'),12000,.2)

    async def test_new_command_refused(self):
        with self.assertRaisesRegex(ValueError,'Controller command'):
            await run.terminal(Stub('command'),12000,.2)


class Projection(unittest.TestCase):
    def test_public_control_matched(self):
        policy=run.read(run.PLAN)
        native=run.read(run.PRIOR)['native_line']
        cfg=run.read(DATA/'build/contract.json')
        ctrl=run.Supervisor(policy,native,cfg,production=True)
        cmd={k:0. for k in cfg['spec']['payload']}
        writes=0
        with ZipFile(DATA/'connection.zip') as z:
            raw=io.TextIOWrapper(z.open('native.csv'))
            for i,row in enumerate(csv.DictReader(raw)):
                self.assertTrue(all(float(row[cfg['spec']['receipt'][k]])==v for k,v in cmd.items()))
                obs={k:float(row[cfg['aliases'][k]]) for k in cfg['public']}
                if 0<i<3000:
                    req=ctrl.scan(i,obs,cmd)
                    if req!=cmd:
                        writes+=1
                    cmd=req
                if i==3000:
                    ctrl.bank.finish(i,obs)
        self.assertEqual((i,writes),(3000,11))
        self.assertEqual(ctrl.history()['stages'],run.read(DATA/'live02/history.json')['stages'])
        self.assertFalse(ctrl.history()['stands']['trip'])
        self.assertIsNone(ctrl.history()['stands']['join'])

    def test_no_origin_or_raw_pressure_for_controller(self):
        cfg=run.read(DATA/'build/contract.json')
        ctrl=run.Supervisor(run.read(run.PLAN),run.read(run.PRIOR)['native_line'],cfg,production=True)
        for channel in ('wet.stock.raw.originMass[1]','rec.evapP','junctionKg'):
            seen=dict.fromkeys(ctrl.public,0.)
            seen[channel]=0.
            with self.assertRaisesRegex(ValueError,'Unpermitted'):
                ctrl.scan(1,seen,{})

    def test_cannot_promote_earlier_failed_shared_run(self):
        with self.assertRaisesRegex(ValueError,'release evidence'):
            run.require_production(run.read(DATA/'live03/rejected.json'))

    def test_earlier_failure_retained(self):
        data=run.read(DATA/'live03/rejected.json')
        self.assertFalse(data['verified'])
        self.assertIn('phase horizon',data['error'])
        self.assertTrue(data['thermal_overlap']['passed'])
        self.assertEqual(data['coverage']['credited'],12001)


if __name__=='__main__':
    unittest.main()
