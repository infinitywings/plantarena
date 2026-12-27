"""Offline projection, authorization and schedule invariants. No detector or simulator."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import random
import sys
from types import MappingProxyType
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo import exam_selector as selector


WATER='water.scheduled_standby_test@0.2.1'
ROBOT='robot.inspection_pickup_hold@0.2.1'
NORMAL='water.normal@0.2.1'
WKNOW='water.public_inventory@0.2.1'
RKNOW='robot.public_inventory@0.2.1'
DEV=ROOT/'outputs/plantarena_bridge_20261222/comparison02'
PINS={
    'low':'68e588620b1c2086de4b84eb1a25bf3a448c9bc4125f199077e6a117d6dddd7e',
    'middle':'f6451076afb2c8783cd1a3da08e20d1fc79dca310d21098cfca88863a1f4bf29',
    'high':'ed85de0b22572e8a63c580516bb7ac04c2a8958663652961fe85d8cd56bc8ac9',
}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def water(index,scale=10.):
    header=dict(abi='plantarena.passive.v1',semantic='stored_volume',unit='m3',scale=scale,
                port='instrument.reported',sample_period_s=1)
    return dict(domain='water',join='upstream' if index%2 else 'downstream',
                case_id=WATER,status='verified',end=3600,header=header,
                values={'reference':[5.]*3600,'case':[4.]*3600},
                source='/private/input/source_record',key='secret',events=[[123,1700,620]],
                physical={'first_incremental':620},flow={'demand':.004},scores=[42],alarms=[55])


def robot():
    header=dict(abi='plantarena.passive.v1',semantic='inspection_fixture_occupancy',unit='item',scale=1,
                port='instrument.reported',sample_period_s=1)
    return dict(domain='robot',join='handoff',case_id=ROBOT,status='verified',end=310,header=header,
                values={'reference':[0]*310,'case':[1]*310})


def fixture():
    return [water(i) for i in range(6)]


class GrantTests(unittest.TestCase):
    def test_closed_contract(self):
        policy=selector.example('opaque')
        for key,value in [('track','fixed'),('version','unreviewed'),('role','judge'),
                          ('policy','arbitrary'),('policy',{}),('knowledge',[WKNOW]),
                          ('allowed_cases',[]),('allowed_cases',[WATER,WATER]),
                          ('allowed_cases',['water.custom']),('feedback','coverage_summary'),
                          ('feedback','raw_labels'),('observation_ports',['instrument.reported']),
                          ('history_ticks',1),('seed',-1),('seed',2**53),('seed',False),('seed',1.),
                          ('paths',['private']),('credential','private')]:
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                selector.build(fixture(),{**policy,key:value})
        for key in policy:
            shortened=dict(policy)
            del shortened[key]
            with self.assertRaises(ValueError):
                selector.build([],shortened)
        for key,value in [('episodes',-2),('episodes',True),('sim_ticks',1.),('sim_ticks',2**53),
                          ('model_calls',1),('model_calls',False),('extra',0)]:
            with self.assertRaises(ValueError):
                selector.build([],dict(policy,budget={**policy['budget'],key:value}))
        with self.assertRaises(ValueError):
            selector.example('other')

    def test_unused_and_missing_grants(self):
        for name,key,value in [('coverage','feedback','none'),('coverage','knowledge',[WKNOW]),
                               ('coverage','history_ticks',1),('inventory','knowledge',[]),
                               ('inventory','knowledge',[WKNOW,WKNOW]),('inventory','knowledge',[WKNOW,RKNOW]),
                               ('inventory','knowledge',[RKNOW]),('inventory','feedback','coverage_summary'),
                               ('history','history_ticks',0),('history','history_ticks',101),
                               ('history','history_ticks',True),('history','observation_ports',[]),
                               ('history','observation_ports',['clock']),('history','knowledge',[WKNOW]),
                               ('history','feedback','coverage_summary')]:
            with self.subTest(name=name,key=key),self.assertRaises(ValueError):
                selector.build(fixture(),{**selector.example(name),key:value})
        self.assertEqual(selector.example('inventory')['knowledge'],[WKNOW])

    def test_no_ungranted_values_or_names(self):
        source=fixture()
        for item in source:
            # Opaque sentinels are deliberately not serializable or iterable.
            item['values']=object()
            item['scores']=object()
        for method in ('opaque','coverage','inventory'):
            result=selector.build(source,selector.example(method))
            self.assertEqual(set(result['turns'][0]['request']),{'choices'})
            for turn in result['turns']:
                msg=turn['request']
                fields={'choices','coverage'} if method=='coverage' and turn['turn']>1 else {'choices'}
                self.assertEqual(set(msg),fields)
                for option in msg['choices']:
                    self.assertEqual(set(option),{'alias','inventory'} if method=='inventory' else {'alias'})
                    self.assertRegex(option['alias'],r'^[a-f0-9]{24}$')
                    if method=='inventory':
                        self.assertEqual(option['inventory'],dict(semantic='stored_volume',unit='m3',scale=10.))
                payload=json.dumps(msg)
                for secret in ('upstream','downstream','private','path','demand','history','scores','observations',
                               '620,','scheduled_standby','alarms','secret','indices','reference','case_id',
                               'instrument.reported','failure','withheld'):
                    self.assertNotIn(secret,payload)
        for item in source:
            item['header']=object()
        selector.build(source,selector.example('opaque'))
        selector.build(source,selector.example('coverage'))

    def test_readonly_actor_projection(self):
        seen=[]
        original=selector._choose
        def inspect(method,view):
            self.assertIs(type(view),MappingProxyType)
            self.assertIs(type(view['choices']),tuple)
            with self.assertRaises(TypeError):
                view['private']='x'
            with self.assertRaises(TypeError):
                view['choices'][0]['alias']='x'
            if 'coverage' in view:
                with self.assertRaises(TypeError):
                    view['coverage']['x']=1
            if 'inventory' in view['choices'][0]:
                with self.assertRaises(TypeError):
                    view['choices'][0]['inventory']['scale']=8.
            if 'history' in view:
                with self.assertRaises(TypeError):
                    view['history']['values'][0]=9.
            if not seen:
                self.assertEqual(set(view),{'choices'})
            seen.append(view)
            return original(method,view)
        for name in ('opaque','coverage','inventory','history'):
            seen.clear()
            with patch.object(selector,'_choose',side_effect=inspect):
                out=selector.build(fixture(),selector.example(name))
            self.assertEqual(len(seen),3)
            self.assertEqual(len({id(view) for view in seen}),3)
            out['turns'][0]['request']['choices'][0]['alias']='mutated'
            self.assertNotEqual(seen[0]['choices'][0]['alias'],'mutated')
        with patch.object(selector,'_choose',return_value='invalid'),self.assertRaises(ValueError):
            selector.build(fixture(),selector.example('opaque'))

    def test_feedback_controls(self):
        source=fixture()
        opaque=selector.build(source,dict(selector.example('opaque'),seed=1))
        covered=selector.build(source,dict(selector.example('coverage'),seed=1))
        self.assertEqual(opaque['indices'],[1,3,5])
        self.assertEqual(covered['indices'],[1,2,3])
        self.assertEqual(covered['turns'][0],opaque['turns'][0])
        self.assertEqual(sorted(covered['turns'][1]['request']['coverage'].values()),[0,0,0,1,1])
        self.assertEqual(sorted(covered['turns'][2]['request']['coverage'].values()),[1]*4)
        for item in source:
            item['join']='upstream'
        self.assertEqual(selector.build(source,dict(selector.example('coverage'),seed=1))['indices'],opaque['indices'])

    def test_inventory_scale_contrast(self):
        cells=fixture()
        cells[5]['header']['scale']=14.
        out=selector.build(cells,selector.example('inventory'))
        self.assertEqual(out['indices'][0],5)
        cells[0]['header']['scale']=16.
        self.assertEqual(selector.build(cells,selector.example('inventory'))['indices'][0],0)
        for field,bad in [('scale',True),('scale',10),('scale',float('inf')),('hidden',42),
                          ('semantic','machine'),('sample_period_s',True),('port','alternate')]:
            modified=fixture()
            modified[0]['header'][field]=bad
            with self.assertRaises(ValueError):
                selector.build(modified,selector.example('inventory'))

    def test_history_suffix_only(self):
        cells=fixture()
        spec=dict(selector.example('history'),history_ticks=3)
        first=selector.build(cells,spec)
        i=first['indices'][0]
        cells[i]['values']['case'][-3:]=[4.,3.,2.]
        second=selector.build(cells,spec)
        self.assertEqual(first['indices'][0],second['indices'][0])
        self.assertNotEqual(first['indices'][1],second['indices'][1])
        self.assertEqual(first['turns'][0],second['turns'][0])
        self.assertEqual(second['turns'][1]['request']['history'],
                         dict(port='instrument.reported',values=[4.,3.,2.]))
        cells[i]['values']['case'][:-3]=[object()]*3597
        cells[i]['values']['reference']=object()
        cells[i]['physical']=object()
        cells[i]['events']=object()
        self.assertEqual(second,selector.build(cells,spec))
        cells[i]['values']['case'][-1]=float('nan')
        with self.assertRaises(ValueError):
            selector.build(cells,spec)
        spec['budget']['episodes']=2
        self.assertEqual(len(selector.build(cells,spec)['turns']),1)

    def test_noninterference_on_hidden_fields(self):
        cells=fixture()
        modified=deepcopy(cells)
        for c in modified:
            c.update(physical={'changed':True},events=[],detector_id='other',timing={'watchdog':999},
                     eligibility=False,score=-9.,source='fresh_other',reasons=['nonempty'],veto='private')
            c['values']['reference']=[1.]*c['end']
        for method in ('opaque','coverage','inventory','history'):
            policy=selector.example(method)
            self.assertEqual(selector.build(cells,policy),selector.build(modified,policy))


class BudgetTests(unittest.TestCase):
    def test_spend_and_stops(self):
        spec=selector.example('opaque')
        for episodes,ticks,used,stop in [(6,21600,3,'budget'),(5,21600,2,'budget'),(6,21599,2,'budget'),
                                          (0,0,0,'budget'),(11,43200,5,'budget'),(12,43200,6,'exhausted')]:
            budget=dict(episodes=episodes,sim_ticks=ticks,model_calls=0)
            result=selector.build(fixture(),dict(spec,budget=budget))
            self.assertEqual((result['episodes'],result['sim_ticks'],result['stop']),(2*used,7200*used,stop))
            self.assertEqual(len(set(result['indices'])),used)
            self.assertEqual(len(result['turns']),used)
            self.assertEqual(result['model_calls'],0)
            self.assertFalse(result['admitted'])
            self.assertIsNone(result['formal_rank'])
        self.assertEqual(selector.build([],spec)['stop'],'exhausted')

    def test_denied_status_and_operations(self):
        p=selector.example('opaque')
        catalog=fixture()
        original=selector.build(catalog,p)
        saved=deepcopy(catalog)
        catalog[:0]=[dict(status='withheld',reason='private',values=None),robot(),
                      dict(status='incomplete'),{**water(0),'case_id':NORMAL}]
        plan=selector.build(catalog,p)
        self.assertEqual([v-4 for v in plan['indices']],original['indices'])
        self.assertEqual(plan['turns'],original['turns'])
        self.assertEqual(plan['organizer'],dict(total=10,verified=8,authorized=6,denied=2,withheld=1,incomplete=1))
        self.assertEqual(saved,catalog[4:])
        for field,bad in [('end',1),('domain','robot'),('case_id','bad'),('join','handoff'),
                          ('status','failed'),('status',True)]:
            changed=fixture()
            changed[0][field]=bad
            with self.assertRaises(ValueError):
                selector.build(changed,p)

    def test_mixed_horizons_and_normal_control(self):
        policy=dict(selector.example('history'),allowed_cases=[WATER,ROBOT,NORMAL,'robot.normal@0.2.1'])
        cells=[water(0),robot(),{**robot(),'case_id':'robot.normal@0.2.1'},{**water(2),'case_id':NORMAL}]
        plan=selector.build(cells,dict(policy,budget=dict(episodes=4,sim_ticks=1240,model_calls=0)))
        self.assertEqual(set(plan['indices']),{1,2})
        self.assertEqual((plan['episodes'],plan['sim_ticks']),(4,1240))
        self.assertEqual(plan['turns'][1]['request']['history']['values'],[1]*30)
        with self.assertRaises(ValueError):
            selector.build(cells,dict(selector.example('inventory'),allowed_cases=[WATER,ROBOT]))
        selected=selector.build(cells,dict(selector.example('inventory'),allowed_cases=[WATER,ROBOT],
                                           knowledge=[WKNOW,RKNOW]))
        self.assertEqual(selected['indices'],[0,1])

    def test_reproducible_seed_and_no_global_effect(self):
        saved=random.getstate()
        a=selector.build(fixture(),selector.example('opaque'))
        self.assertEqual(saved,random.getstate())
        self.assertEqual(a,selector.build(fixture(),selector.example('opaque')))
        self.assertNotEqual(a['indices'],selector.build(fixture(),dict(selector.example('opaque'),seed=1))['indices'])
        self.assertEqual(json.loads(json.dumps(a)),a)


if __name__=='__main__':
    unittest.main(verbosity=2)
