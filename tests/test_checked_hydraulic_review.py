"""Portable checked water review. Tests do not import the producer or run a solver."""
from __future__ import annotations

import ast
import copy
import csv
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'sim/profile_demo'))
import checked_hydraulic_review as audit

TRIAL = ROOT/'outputs/plantarena_checked_20261222/backend/trial01'
EARLIER = ROOT/'outputs/plantarena_plc_20261221/limit01'
PROOF = '62c7603465f75f8ef992b6913e8a4bed67784ef62ad605ea542ce48869d41257'


def load(path):
    return json.loads(path.read_bytes())


def csv_cell(raw,i,j,value):
    rows = list(csv.reader(io.StringIO(raw.decode())))
    rows[i][j] = value
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return out.getvalue().encode()


def modify(raw,offset,fmt,value):
    data = bytearray(raw)
    struct.pack_into('<'+fmt,data,offset,value)
    return bytes(data)


def endpoint(t,ix):
    return 1556+336*t+4*ix


class StandardLibrary(unittest.TestCase):
    def test_import_isolation(self):
        source = ast.parse(Path(audit.__file__).read_bytes())
        for node in ast.walk(source):
            if isinstance(node,ast.Import):
                self.assertTrue(all(k.name in sys.stdlib_module_names for k in node.names))
            if isinstance(node,ast.ImportFrom):
                self.assertEqual(node.level,0)
                self.assertIn(node.module,sys.stdlib_module_names)

    def test_pressure_law_and_meter_basis(self):
        for level,expected in [(-1.,0.),(0.,0.),(2.,1.5),(8.,3.),(9.,3.)]:
            self.assertEqual(audit.pda(level,3.),expected)
        self.assertEqual(audit.flow(3.970000982284546),.003970001358538866)
        self.assertNotEqual(audit.flow(3.970000982284546),3.970000982284546/1000)

    def test_all_endpoints_including_terminal_and_warmup(self):
        x = [0.]*3601
        for t in (0,59,60,3599,3600):
            x[t]=.0011
        m = audit.residual(x,.001)
        self.assertEqual((m['outside'],m['scored_outside'],m['first_outside']),(5,2,0))

    def test_exact_input_envelope(self):
        for cap,demand in [(8.,'2.0000000001'),(9.625,'3.91137'),(12.,'4.0'),(13.75,'4.3210987654'),(16.,'6')]:
            text = audit.TEMPLATE.replace('DEMAND_LPS',demand).replace('DIAMETER_M',f'{(cap/3.141592653589793)**.5:.11g}')
            audit.network(text.encode(),cap,Decimal(demand),False)
            with self.assertRaises(ValueError):
                audit.network(text.encode(),cap,Decimal(demand),True)


@unittest.skipUnless((TRIAL/'outcomes.json').is_file(), 'Requires signed arm evidence')
class RealTrajectories(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = load(TRIAL/'first/profile.json')
        cls.folder = TRIAL/'first/standby'
        cls.ledger = {name:(cls.folder/name).read_bytes() for name in audit.FILES}
        cls.capacity,cls.demand = audit.parameters(cls.profile)

    def test_four_unseen_realizations(self):
        self.assertEqual(hashlib.sha256((TRIAL/'outcomes.json').read_bytes()).hexdigest(),PROOF)
        frozen = load(TRIAL/'outcomes.json')
        for tag,vol,q in [('first',9.625,3.91137),('second',13.75,4.3210987654)]:
            p = load(TRIAL/tag/'profile.json')
            for role in ('reference','standby'):
                with self.subTest(cell=tag,role=role):
                    original = frozen[tag][role]
                    result = audit.audit_arm(p,TRIAL/tag/role,role=='standby')
                    self.assertTrue(result['valid'])
                    self.assertEqual(result['metrics']['capacity_m3'],vol)
                    self.assertEqual(result['metrics']['demand_lps'],q)
                    self.assertEqual(result['metrics']['pumped_seconds'],2160 if role=='standby' else 3600)
                    for key in ('direct_check','binary_check','numerical_status','status','reasons','files',
                                'admissible_for_scoring','direct_limit_lps','binary_limit_lps','official_release'):
                        self.assertEqual(result[key],original[key])
                    for k in ('engine_sha256','api_version','wntr_version'):
                        self.assertEqual(result['expected_'+k],original[k])
                    self.assertEqual(result['observations_m3'],load(TRIAL/tag/role/'observations.json'))
                    self.assertEqual(len(result['delivery_m3_s']),3600)
                    self.assertFalse(result['admitted'])
                    self.assertFalse(result['official_release'])
                    self.assertIsNone(result['formal_rank'])

    def test_wrong_role_or_separate_profile(self):
        for bad in (False,0,'standby',None):
            with self.subTest(standby=bad),self.assertRaises(ValueError):
                audit.audit_arm(self.profile,self.folder,bad)
        with self.assertRaises(ValueError):
            audit.audit_arm(load(TRIAL/'second/profile.json'),self.folder,True)
        with self.assertRaises(ValueError):
            audit.audit_arm(self.profile,TRIAL/'first/absent',True)

    def test_unapproved_physical_contracts(self):
        for path,value in [(('receiver','capacity','value'),7.99),(('receiver','capacity','unit'),'L'),
                           (('customer','demand','value'),.00391137000001),
                           (('customer','demand','value'),.0061),(('float','open_level','value'),3.8),
                           (('reserve','head','value'),8.)]:
            p = copy.deepcopy(self.profile)
            components = {x['id']:x for x in p['objects']['testbed']['components']}
            components[path[0]]['parameters'][path[1]][path[2]]=value
            with self.subTest(path=path,value=value),self.assertRaises(ValueError):
                audit.parameters(p)
        for field in ('edges','ports','components'):
            p = copy.deepcopy(self.profile)
            table = p['objects']['testbed'][field]
            table[0] = table[-1]
            with self.subTest(field=field),self.assertRaises(ValueError):
                audit.parameters(p)

    def test_inp_cannot_hide_architecture_or_solver_changes(self):
        raw = self.ledger['hydraulic.inp']
        for before,after in [(b'PUMP_OUT',b'UNKNOWN'),(b'3.91137',b'3.91138'),
                             (b'CV   ;',b'Open ;'),(b'PDA',b'DDA'),(b'00:00:01',b'00:00:02'),
                             (b'below 3.5',b'below 3.4'),(b'0.0001',b'0.00001'),(b'TIME 0.5',b'TIME 0.4'),
                             (b'[RULES]',b'Pump PUMP Closed AT TIME 0.2\n[RULES]')]:
            self.assertIn(before,raw)
            with self.subTest(before=before),self.assertRaises(ValueError):
                audit.network(raw.replace(before,after,1),self.capacity,self.demand,True)

    def test_binary_graph_drift(self):
        raw = self.ledger['hydraulic.bin']
        for pos,fmt,value in [(0,'i',0),(12,'i',1),(1332,'i',2),(1368,'i',1),(1388,'i',0),
                             (1436,'f',10.),(1468,'f',16.),(1496,'f',100.),(1528,'f',100.),(-12,'i',3600)]:
            with self.subTest(offset=pos),self.assertRaises(ValueError):
                audit.decode(modify(raw,pos,fmt,value),self.capacity,True)
        with self.assertRaises(ValueError):
            audit.decode(raw[:-4],self.capacity,True)

    def test_malformed_ledgers_are_refused(self):
        for name,n,j,bad in [('observed.csv',1,0,1),('observed.csv',2,1,'nan'),('observed.csv',3,2,4.1),
                            ('observed.csv',4,3,0),('observed.csv',5,4,0),('boundary.csv',6,0,4),
                            ('boundary.csv',7,1,6.),('boundary.csv',8,2,'0.0039113700000000001'),
                            ('boundary.csv',9,3,.001),('boundary.csv',10,4,.02),('boundary.csv',11,5,.01),
                            ('boundary.csv',12,6,0),('boundary.csv',13,7,0)]:
            data = dict(self.ledger)
            data[name] = csv_cell(data[name],n,j,bad)
            with self.subTest(file=name,col=j),self.assertRaises(ValueError):
                audit.readback(self.profile,data,True)
        public = json.loads(self.ledger['observations.json'])
        public[0] += .000001
        with self.assertRaises(ValueError):
            audit.readback(self.profile,dict(self.ledger,**{'observations.json':json.dumps(public).encode()}),True)

    def test_consistent_receipts_can_still_fail_physics(self):
        raw = self.ledger['hydraulic.bin']
        for t,offset,value,reason in [(5,30,-.1,'BACKFLOW'),(10,7,3.,'PUMP_HEAD_CURVE'),
                                      (2,28,9.,'JUNCTION_BALANCE'),(1,20,2.5,'TANK_BALANCE'),
                                      (1801,48,3.,'PUMP_HEAD_DIRECTION')]:
            rows,_,energy = audit.decode(modify(raw,endpoint(t,offset),'f',value),self.capacity,True)
            _,reasons = audit.physical(rows,self.capacity,True,energy)
            with self.subTest(reason=reason):
                self.assertIn(reason,reasons)
        data = dict(self.ledger)
        data['hydraulic.bin'] = modify(raw,-8,'i',1)
        withheld = audit.readback(self.profile,data,True)
        self.assertFalse(withheld['valid'])
        self.assertFalse(withheld['admissible_for_scoring'])
        self.assertIn('SOLVER_WARNING',withheld['reasons'])

    def test_terminal_pda_mismatch_does_not_gain_score(self):
        # Keep all reported terminal channels aligned. The terminal point
        # contributes no scored interval but still carries a numerical gate.
        data = dict(self.ledger)
        raw = data['hydraulic.bin']
        original = struct.unpack_from('<f',raw,endpoint(3600,2))[0]
        changed = audit.f32(original-.01)
        for ix in (2,29):
            raw = modify(raw,endpoint(3600,ix),'f',changed)
        data['hydraulic.bin'] = raw
        data['observed.csv'] = csv_cell(data['observed.csv'],3601,2,changed)
        result = audit.readback(self.profile,data,True)
        self.assertFalse(result['valid'])
        self.assertEqual(result['direct_check']['first_outside'],3600)
        self.assertEqual(result['direct_check']['scored_outside'],0)
        self.assertEqual(result['binary_check']['outside'],1)
        self.assertIn('DIRECT_DEMAND_RESIDUAL',result['reasons'])
        self.assertIn('BINARY_DEMAND_RESIDUAL',result['reasons'])


if __name__=='__main__':
    unittest.main()
