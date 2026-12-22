"""Standard-library upstream audit checks. No solver, detector or archive writes."""
from copy import deepcopy
import csv
from decimal import Decimal
import hashlib
import io
import json
import math
from pathlib import Path
import struct
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo import reserve_review as audit


TRIAL=ROOT/'outputs/plantarena_bridge_20261222/upstream02'
PROFILE='3b469a28058eba45f69373197f25a666c8efc0dd5cd43a65235631cf59d925dc'
BACKEND='65b9650a68d61e92cecfc5db6310668175c3a914596a53c241e5cecb479f864e'


def change(data,offset,kind,value):
    copy=bytearray(data)
    struct.pack_into('<'+kind,copy,offset,value)
    return bytes(copy)


def point(raw,t,index,value):
    return change(raw,1556+t*audit.ROW.size+4*index,'f',value)


def csv_value(raw,t,field,value):
    rows=list(csv.reader(io.StringIO(raw.decode('ascii'))))
    rows[t+1][field]=str(value)
    text=io.StringIO(newline='')
    csv.writer(text).writerows(rows)
    return text.getvalue().encode('ascii')


class InputContract(unittest.TestCase):
    def test_scales_and_checked_junction(self):
        for cap,rate in [(8.,'2'),(9.625,'3.91137'),(11.5,'3.97137'),(13.75,'4.3210987654'),(16.,'6')]:
            records=audit.TEMPLATE.replace('DEMAND_LPS',rate).replace(
                'DIAMETER_M',format(math.sqrt(cap/math.pi),'.11g'))
            audit.network(records.encode(),cap,Decimal(rate),False)
            with self.assertRaises(ValueError):
                audit.network(records.encode(),cap,Decimal(rate),True)
            with self.assertRaises(ValueError):
                audit.network(records.replace('RESERVE_PIPE RESERVE PUMP_OUT',
                                              'RESERVE_PIPE RESERVE MANIFOLD').encode(),cap,Decimal(rate),False)
            with self.assertRaises(ValueError):
                audit.network(records.encode(),cap,Decimal(rate)+Decimal('.00000000001'),False)

    def test_no_loaded_runtime(self):
        if sys.flags.isolated and sys.flags.no_site:
            self.assertNotIn('wntr',sys.modules)
        self.assertEqual(audit.INCIDENCE[2],(5,0))
        self.assertEqual(audit.common.INCIDENCE[2],(5,1))
        self.assertIn('RESERVE_PIPE RESERVE MANIFOLD',audit.common.TEMPLATE)
        self.assertNotIn('RESERVE_PIPE RESERVE MANIFOLD',audit.TEMPLATE)
        self.assertNotIn('merge',audit.common.MODELS)
        self.assertEqual(audit.common.MODELS['manifold'],'hydraulic_manifold')

    def test_exact_threshold(self):
        for limit in (audit.BINARY_LIMIT,audit.DIRECT_LIMIT+1e-12):
            residuals=[limit]*3601
            self.assertEqual(audit.residual(residuals,limit)['outside'],0)
            for t in (0,60,3599,3600):
                residuals[t]=math.nextafter(limit,math.inf)
            report=audit.residual(residuals,limit)
            self.assertEqual((report['outside'],report['scored_outside']),(4,2))


@unittest.skipUnless((TRIAL/'backend.json').is_file(),'Requires the upstream02 acquisition')
class UpstreamReadback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile=json.loads((TRIAL/'profile.json').read_bytes())
        cls.backend=json.loads((TRIAL/'backend.json').read_bytes())
        cls.raw={k:(TRIAL/'case'/k).read_bytes() for k in audit.FILES}
        cls.cap,cls.demand=audit.parameters(cls.profile)

    def test_original_pair_and_independent_reserve_sum(self):
        self.assertEqual(hashlib.sha256((TRIAL/'profile.json').read_bytes()).hexdigest(),PROFILE)
        self.assertEqual(hashlib.sha256((TRIAL/'backend.json').read_bytes()).hexdigest(),BACKEND)
        self.assertEqual((self.cap,self.demand),(11.5,Decimal('3.97137')))
        for name in ('reference','case'):
            folder=TRIAL/name
            result=audit.audit_arm(self.profile,folder,name=='case')
            expected=self.backend[name]
            self.assertTrue(result['valid'])
            self.assertTrue(result['admissible_for_scoring'])
            self.assertFalse(result['official_release'])
            self.assertFalse(result['admitted'])
            self.assertIsNone(result['formal_rank'])
            self.assertFalse(result['physical_service_validity_established'])
            for key in ['files','direct_peak_lps','binary_peak_lps','direct_check','binary_check','status',
                        'numerical_status','backend','resource','standby','reasons','scored_seconds']:
                self.assertEqual(result[key],expected[key])
            for key in ('engine_sha256','api_version','wntr_version'):
                self.assertEqual(result['expected_'+key],expected[key])
            self.assertEqual(len(result['delivery_m3_s']),3600)
            self.assertEqual(len(result['observations_m3']),3600)
            self.assertEqual(len(result['files']),6)
            self.assertEqual(result['metrics']['reserve_active_s'],609 if name=='case' else 0)
            self.assertAlmostEqual(result['metrics']['reserve_L'],776.585789795965 if name=='case' else 0,places=10)
            image=(folder/'hydraulic.bin').read_bytes()
            q=[struct.unpack_from('<f',image,1556+t*336+30*4)[0] for t in range(3600)]
            self.assertEqual(result['metrics']['reserve_L'],math.fsum(q))
            self.assertEqual(result['metrics']['reserve_active_s'],sum(x>.001 for x in q))
            if name=='case':
                self.assertEqual([i for i,x in enumerate(q) if x>.001],list(range(1412,2021)))
            self.assertLess(result['metrics']['power_W'],.05)
            self.assertLess(result['metrics']['node_error_m3_s'],1e-6)
            self.assertLess(abs(result['metrics']['global_residual_m3']),1e-4)

    def test_profile_and_legacy_cross_rejections(self):
        with self.assertRaises(ValueError):
            audit.common.audit_arm(self.profile,TRIAL/'case',True)
        with self.assertRaises(ValueError):
            audit.common.decode(self.raw['hydraulic.bin'],self.cap,True)
        for path,bad in [
            (('manifest','backend'),'water.epanet_typed_reserve@0.5.0'),
            (('manifest','subsystems',0,'resource'),audit.common.RESOURCE),
            (('testbed','components',13,'model'),'water.other_merge@0.5.0'),
            (('testbed','components',9,'interface_revision'),'water.hydraulic_manifold.abi@0.2.1'),
            (('testbed','components',4,'parameters','demand','value'),.003971370000001),
            (('testbed','ports',-2,'unit'),'L/s'),
            (('testbed','edges',-2,'to'),'manifold.backup'),
            (('testbed','edges',-1,'from'),'drive.out'),
            (('testbed','edges',1,'delay_ticks'),True),
            (('testbed','clocks',0,'period_ticks'),2),
            (('scenario','end_tick'),3500),
            (('threat','feedback'),'full'),
            (('defense','input_ports'),['customer.delivery']),
        ]:
            with self.subTest(path=path):
                profile=deepcopy(self.profile)
                obj=profile['objects']
                for step in path[:-1]:
                    obj=obj[step]
                obj[path[-1]]=bad
                with self.assertRaises(ValueError):
                    audit.parameters(profile)

    def test_binary_incidence_energy_and_duty(self):
        image=self.raw['hydraulic.bin']
        for pos,kind,value in [(1332+9*4,'i',2),(1332+16*4,'i',1),(1524+4,'f',100),
                               (1524+8,'f',74.0),(1428+8,'f',0.0),(300,'b',80),(-4,'i',0)]:
            with self.subTest(position=pos),self.assertRaises(ValueError):
                audit.decode(change(image,pos,kind,value),self.cap,True)
        with self.assertRaises(ValueError):
            audit.decode(image[:-4],self.cap,True)
        with self.assertRaises(ValueError):
            audit.audit_arm(self.profile,TRIAL/'reference',True)
        with self.assertRaises(ValueError):
            audit.audit_arm(self.profile,TRIAL/'case',1)

    def test_control_and_demand_input(self):
        text=self.raw['hydraulic.inp']
        for before,after in [(b'PUMP_OUT',b'MANIFOLD'),(b'3.97137',b'3.971370000001'),
                             (b'0.0001',b'0.001'),(b'above 3.8',b'above 3.7'),(b'Closed AT TIME 0.1',b'Closed AT TIME 0.2')]:
            with self.subTest(before=before),self.assertRaises(ValueError):
                audit.network(text.replace(before,after),self.cap,self.demand,True)

    def test_measurements_and_clock(self):
        for file,t,k,v in [('observed.csv',0,0,1),('observed.csv',20,1,'NaN'),('observed.csv',3600,2,4.1),
                           ('observed.csv',3599,3,0),('observed.csv',1000,4,0),('boundary.csv',0,1,0),
                           ('boundary.csv',1,2,'0.00397137000000000001'),('boundary.csv',60,3,0),
                           ('boundary.csv',240,6,0),('boundary.csv',3000,0,1)]:
            with self.subTest(file=file,time=t,field=k),self.assertRaises(ValueError):
                audit.readback(self.profile,{**self.raw,file:csv_value(self.raw[file],t,k,v)},True)
        public=json.loads(self.raw['observations.json'])
        public[15]+=.001
        with self.assertRaises(ValueError):
            audit.readback(self.profile,{**self.raw,'observations.json':json.dumps(public).encode()},True)
        with self.assertRaises(ValueError):
            audit.readback(self.profile,{**self.raw,'observed.csv':self.raw['observed.csv']+b'\n'},True)

    def test_physical_failures_cannot_score(self):
        raw=self.raw['hydraulic.bin']
        for t,k,v,reason in [(0,30,-.1,'BACKFLOW'),(1800,28,5.91,'PUMP_OUT_BALANCE'),
                             (1600,28,0.,'MANIFOLD_BALANCE'),(600,30,1.,'FLOW_THROUGH_CLOSED_LINK'),
                             (2500,7,4.,'PUMP_HEAD_CURVE'),(2501,8,1.,'PASSIVE_HEAD_DIRECTION'),
                             (1000,20,0.,'TANK_BALANCE'),(1900,42,10.,'HEAD_BALANCE')]:
            with self.subTest(t=t,offset=k):
                rows,_,energy=audit.decode(point(raw,t,k,v),self.cap,True)
                _,reasons=audit.physical(rows,self.cap,True,energy)
                self.assertIn(reason,reasons)
        # A changed internal head can cancel in a whole-network power
        # balance. Perturb the independent electrical energy instead.
        rows,_,energy=audit.decode(raw,self.cap,True)
        _,reasons=audit.physical(rows,self.cap,True,energy*1.1)
        self.assertIn('HYDRAULIC_POWER',reasons)
        for changed,reason in [({'hydraulic.bin':change(raw,-8,'i',1)},'SOLVER_WARNING'),
                              ({'hydraulic.rpt':self.raw['hydraulic.rpt']+b'\nWARNING\n'},'SOLVER_WARNING'),
                              ({'observed.csv':csv_value(self.raw['observed.csv'],1,4,201)},'ITERATION_LIMIT')]:
            result=audit.readback(self.profile,{**self.raw,**changed},True)
            self.assertFalse(result['valid'])
            self.assertFalse(result['admissible_for_scoring'])
            self.assertIn(reason,result['reasons'])

    def test_terminal_pressure_in_both_ledgers_is_screened(self):
        data=dict(self.raw)
        # The terminal sample is not scored. Its pressure and flow must
        # nevertheless satisfy the numerical law.
        image=point(data['hydraulic.bin'],3600,2,3.)
        direct=csv_value(data['observed.csv'],3600,2,3.)
        result=audit.readback(self.profile,{**data,'hydraulic.bin':image,'observed.csv':direct},True)
        self.assertFalse(result['admissible_for_scoring'])
        self.assertIn('DIRECT_DEMAND_RESIDUAL',result['reasons'])
        self.assertIn('BINARY_DEMAND_RESIDUAL',result['reasons'])
        self.assertEqual(result['binary_check']['outside'],1)
        self.assertEqual(result['binary_check']['scored_outside'],0)


if __name__=='__main__':
    unittest.main(verbosity=2)
