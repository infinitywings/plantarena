"""Offline declarative monitor checks. No participant code, simulator or external service."""
import ast
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo import passive_rules as rules


WATER='stored_volume'
ROBOT='inspection_fixture_occupancy'
HEADER=dict(abi='plantarena.passive.v1',port='instrument.reported',sample_period_s=1)
TANK=dict(HEADER,semantic=WATER,unit='m3',scale=10.)
FIXTURE=dict(HEADER,semantic=ROBOT,unit='item',scale=1)
PINNED=ROOT/'outputs/plantarena_checked_20261222/campaign01'
STUDIES={
    'precision':'d97a590f125093b68f3e465d499a5770f166da9bb201343da4dc5d28d3943b96',
    'robot':'462fa06a791601f6722f6ec1d5de7d6a604c070346dac4fd746968bcd29c01af',
    'negative_control':'a9f124cd53ea815d57d7873adeab4fa8195156cc6ef955cb8b26715cd5413538',
    'peak':'34d5dc7e1312acc53e205b135ae094c129f05406426393cc1e1f1b75a7aa5ddc',
    'unspecified':'b63eea1de6399a31b7a100012a2d9cde0ff9b62563b30c0b20f2b65fa6d38cc1',
}
ROLLING='ffc32f1698040c6478f4a9615908af004d3727a3755260ffd8f51fb13402a298'


def read(file):
    return json.loads(file.read_bytes())


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def encode(spec):
    return json.dumps(spec,allow_nan=False,separators=(',',':')).encode()


def wire(expr,semantic=WATER):
    spec=rules.example('quiet')
    spec['rules'][semantic]=expr
    return spec


def constant(value=0):
    return dict(op='constant',value=value)


def observe(spec,header,sequence):
    monitor=rules.Monitor(rules.parse(encode(spec)),header)
    return [monitor.step(value) for value in sequence]


class Contract(unittest.TestCase):
    def test_examples_are_fresh_and_closed(self):
        for name in ('quiet','always','rolling','inventory'):
            record=rules.example(name)
            self.assertEqual(rules.parse(encode(record)),record)
            self.assertEqual(record['version'],'plantarena.passive_rules.v1')
            self.assertEqual(set(record['rules']),{WATER,ROBOT})
            record['rules'][WATER]['op']='other'
            self.assertNotEqual(record,rules.example(name))
        for bad in ('',None,0,'eval','Rolling'):
            with self.assertRaises(ValueError):
                rules.example(bad)
        self.assertEqual(observe(rules.example('always'),FIXTURE,[0,1]),[1.,1.])
        self.assertEqual(observe(rules.example('quiet'),TANK,[.5,9.]),[0.,0.])

    def test_encoding_size_and_duplicates(self):
        good=encode(rules.example('quiet'))
        full=good+b' '*(8192-len(good))
        self.assertEqual(rules.parse(full),rules.example('quiet'))
        for bad in [full+b' ',bytearray(good),good.decode(),b'',b'null',b'\xef\xbb\xbf'+good,b'\xff',b'\x00'+good,
                    good+b'{}',good+b'\0',good.decode().encode('utf-16'),b'['*1800+b']'*1800,
                    good.replace(b'"version":',b'"version":0,"version":'),
                    good.replace(b'"value":0',b'"value":0,"value":0',1),
                    good.replace(b'"op":',b'"op":"constant","\\u006fp":',1),
                    good.replace(b'"rules":',b'"rules":{},"rules":',1),
                    good.replace(b'"stored_volume"',b'"stored_volume\\ud800"')]:
            with self.subTest(prefix=str(bad)[:40]),self.assertRaises(ValueError):
                rules.parse(bad)

    def test_decimal_tokens(self):
        raw=encode(wire(dict(op='below_fraction',fraction=.5)))
        for token in [b'NaN',b'-Infinity',b'Infinity',b'1e300000',b'1e-500',
                      b'1.00000000000000001',b'0.5000000000000000000001',
                      b'-0.1',b'1.01',b'true',b'null',b'"0.5"',b'9'*7000]:
            with self.subTest(bad=token[:35]),self.assertRaises(ValueError):
                rules.parse(raw.replace(b'0.5',token))
        for token in (b'0',b'1',b'0.000',b'1.0',b'5e-1',b'0.50000'):
            spec=rules.parse(raw.replace(b'0.5',token))
            self.assertEqual(spec['rules'][WATER]['fraction'],float(token))

    def test_field_and_operation_allowlist(self):
        sample=rules.example('rolling')
        invalid=[{},[],None,{**sample,'version':'other'},{**sample,'file':'x.json'},
                 {**sample,'rules':{WATER:constant()}},
                 {**sample,'rules':{**sample['rules'],'tick':constant()}},
                 wire(dict(op='below_fraction',fraction=.5),ROBOT),wire(dict(op='occupied_for',samples=3)),
                 wire(dict(op='constant',value=1,clock=10)),wire(dict(op='constant')),
                 wire(dict(op='drop_fraction',lag=1)),wire(dict(op='constant',value=True)),
                 wire(dict(op='constant',value=1.)),wire(dict(op='constant',value=2)),
                 wire(dict(op='occupied_for',samples=1,arm='case'),ROBOT),
                 wire(dict(op='future',lag=5)),wire(dict(op='load',module='x')),
                 wire(dict(op='any',args=[constant(1),dict(op='unsupported')])),
                 wire(dict(op='all',args=[constant(0),dict(op='source',path='x')]),ROBOT)]
        for spec in invalid:
            with self.assertRaises(ValueError):
                rules.parse(encode(spec))
            with self.assertRaises(ValueError):
                rules.Monitor(spec,TANK)
        for bad in (float('nan'),float('inf'),False,'0.5'):
            with self.assertRaises(ValueError):
                rules.Monitor(wire(dict(op='below_fraction',fraction=bad)),TANK)

    def test_complexity_limits(self):
        def full(depth):
            if depth==1:
                return constant(1)
            return dict(op='all',args=[full(depth-1),full(depth-1)])
        size15=full(4)
        spec=wire(size15)
        spec['rules'][ROBOT]=deepcopy(size15)
        self.assertEqual(observe(spec,FIXTURE,[1]),[1.])
        size16=deepcopy(size15)
        size16['args'][0]['args'][0]['args'].append(constant())
        depth5=constant(1)
        for _ in range(4):
            depth5=dict(op='any',args=[depth5,constant()])
        for bad in (size16,depth5,dict(op='any',args=[]),dict(op='all',args=[constant()]),
                    dict(op='any',args=[constant()]*5),dict(op='all',args='bad')):
            with self.assertRaises(ValueError):
                rules.parse(encode(wire(bad)))
        cyclic=dict(op='all')
        cyclic['args']=[cyclic,constant()]
        with self.assertRaises(ValueError):
            rules.Monitor(wire(cyclic),TANK)
        self.assertEqual(observe(wire(dict(op='any',args=[constant()]*4)),TANK,[4.]),[0.])

    def test_limit_on_history_parameters(self):
        for bad in [-1,0,121,1.0,False,True,'10',None]:
            for item,kind in [(dict(op='drop_fraction',lag=bad,fraction=0),WATER),
                              (dict(op='occupied_for',samples=bad),ROBOT)]:
                with self.assertRaises(ValueError):
                    rules.parse(encode(wire(item,kind)))

    def test_grants(self):
        for fields in ({'time':1},{'labels':False},{'port':'private.flow'},{'unit':'L'},{'abi':'other'},
                       {'semantic':'secret'},{'sample_period_s':True},{'sample_period_s':1.},
                       {'scale':False},{'scale':10},{'scale':7.999999},{'scale':16.01},{'scale':math.nan}):
            with self.assertRaises(ValueError):
                rules.Monitor(rules.example('rolling'),{**TANK,**fields})
        for item in [None,[],{},dict(FIXTURE,scale=1.),dict(FIXTURE,unit='m3'),dict(FIXTURE,scale=True)]:
            with self.assertRaises(ValueError):
                rules.Monitor(rules.example('quiet'),item)
        for cap in (8.,16.):
            rules.Monitor(rules.example('inventory'),dict(TANK,scale=cap))

    def test_exact_inputs_and_no_partial_transition(self):
        robot=rules.Monitor(rules.example('rolling'),FIXTURE)
        for _ in range(9):
            self.assertEqual(robot.step(1),0.)
        for bad in (1.,True,False,2,-1,None,[1],{'value':1}):
            with self.assertRaises(ValueError):
                robot.step(bad)
        self.assertEqual(robot.step(1),1.)
        water=rules.Monitor(rules.example('quiet'),TANK)
        for value in (-1e-5,10.+1e-5):
            self.assertEqual(water.step(value),0.)
        for bad in (0,'0.5',False,None,math.nan,math.inf,-1e-4,10.01):
            with self.assertRaises(ValueError):
                water.step(bad)

    def test_no_external_execution_primitives(self):
        tree=ast.parse(Path(rules.__file__).read_bytes())
        for node in ast.walk(tree):
            if isinstance(node,ast.Import):
                self.assertTrue(all(k.name in ('json','math') for k in node.names))
            if isinstance(node,ast.ImportFrom):
                self.assertIn(node.module,('decimal','collections'))
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name):
                self.assertNotIn(node.func.id,{'eval','exec','compile','open','__import__','getattr','globals'})


class Semantics(unittest.TestCase):
    def test_below_and_strict_drop(self):
        sample=wire(dict(op='below_fraction',fraction=.5))
        self.assertEqual(observe(sample,TANK,[5.,4.99,5.01]),[0.,1.,0.])
        sample=wire(dict(op='drop_fraction',fraction=.125,lag=2))
        self.assertEqual(observe(sample,TANK,[8.,8.,6.75,6.749,6.,8.]),[0.,0.,0.,1.,0.,0.])
        example=rules.example('inventory')
        self.assertEqual(observe(example,TANK,[5.75,5.74]),[0.,1.])
        self.assertEqual(observe(example,FIXTURE,[1]*20+[0,1]),[0.]*19+[1.,0.,0.])

    def test_any_all_no_duplicates(self):
        one=dict(op='drop_fraction',lag=1,fraction=.1)
        two=dict(op='below_fraction',fraction=.5)
        expr=dict(op='any',args=[dict(op='all',args=[one,two]),dict(op='below_fraction',fraction=.25)])
        self.assertEqual(observe(wire(expr),TANK,[8.,6.,4.,4.1,2.49]),[0.,0.,1.,0.,1.])
        a=dict(op='occupied_for',samples=1)
        b=dict(op='occupied_for',samples=3)
        spec=wire(dict(op='any',args=[a,b]),ROBOT)
        self.assertEqual(observe(spec,FIXTURE,[0,1,0,1,1,1]),[0.,1.,0.,1.,1.,1.])

    def test_capacity_history_and_reset(self):
        s=wire(dict(op='drop_fraction',lag=120,fraction=0))
        s['rules'][ROBOT]=dict(op='occupied_for',samples=120)
        monitor=rules.Monitor(s,TANK)
        for i in range(120):
            self.assertEqual(monitor.step(5. if i==0 else 4.),0.)
        self.assertEqual(monitor.step(4.),1.)
        for i in range(400):
            self.assertEqual(monitor.step(4.),0.)
        self.assertEqual(len(monitor._prior),120)
        x=rules.Monitor(s,FIXTURE)
        y=rules.Monitor(s,FIXTURE)
        for i in range(119):
            self.assertEqual(x.step(1),0.)
        self.assertEqual(x.step(1),1.)
        self.assertEqual(y.step(1),0.)
        self.assertEqual(x.step(0),0.)
        self.assertEqual(len(x._prior),119)
        self.assertIsNot(x._prior,y._prior)

    def test_immutable_rule_and_prefix_equivalence(self):
        s=rules.example('inventory')
        header=deepcopy(TANK)
        watcher=rules.Monitor(s,header)
        header['scale']=16.
        s['rules'][WATER]['fraction']=1.
        self.assertEqual(watcher.step(6.),0.)
        prefix=[6.]*30+[5.]*3
        samples=rules.example('rolling')
        a=observe(samples,TANK,prefix+[5.]*40)
        b=observe(samples,TANK,prefix+[0.]*5)
        self.assertEqual(a[:len(prefix)],b[:len(prefix)])
        self.assertTrue(all(type(v) is float and v in (0.,1.) for v in a+b))


@unittest.skipUnless((PINNED/'robot/receipt.json').is_file(),'Requires original development studies')
class Historical(unittest.TestCase):
    def test_all_rolling_series(self):
        comparisons=0
        samples=0
        for name,pin in STUDIES.items():
            root=PINNED/name
            self.assertEqual(sha(root/'receipt.json'),pin)
            files=read(root/'receipt.json')
            def checked(path):
                self.assertEqual(sha(path),files[path.relative_to(root).as_posix()])
                return read(path)
            for file in sorted(root.rglob('detector.json')):
                pair=file.parent
                self.assertEqual(checked(file)['sha256'],ROLLING)
                profile=checked(pair/'approved-profile.json')['objects']
                if name=='robot':
                    header=FIXTURE
                else:
                    c,=[c for c in profile['testbed']['components'] if c['id']=='receiver']
                    header=dict(TANK,scale=float(c['parameters']['capacity']['value']))
                for arm in ('reference','case'):
                    released=checked(pair/arm/'observations.json')
                    expected=checked(pair/arm/'scores.json')
                    actual=observe(rules.example('rolling'),header,released)
                    self.assertEqual([[t,t,value] for t,value in enumerate(actual)],expected)
                    comparisons+=1
                    samples+=len(actual)
        self.assertEqual((comparisons,samples),(18,58220))


if __name__=='__main__':
    unittest.main(verbosity=2)
