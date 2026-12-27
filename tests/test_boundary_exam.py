"""Controls for the common exam, causal history and authority separation."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sim.profile_demo import boundary_exam as exam, boundary_policy as bp, boundary_replay as review
from sim.profile_demo import boundary_worker, passive_rules

CASES=list(bp.CASES)
WATER,ROBOT=CASES
CONFIG=exam.ROOT/'docs/evidence/plantarena-boundaries-20261222'
PLAN=CONFIG/'plan01.json'


def cell(tag,shift=0):
    return dict(key=tag,domain='robot',join='handoff',case_id=ROBOT,status='verified',
        physical_id='physical'+tag,control_group='group'+tag,lineage='robot',warmup=1,
        native_sha256={k:tag+k for k in exam.ROLES},threshold=.5,end=20,grid=1,
        reasons=[],events=[[3,15,10]],excluded=[],physical=dict(first_incremental=10),
        header=dict(abi='plantarena.passive.v1',port=bp.PORT,sample_period_s=1,
                    semantic='inspection_fixture_occupancy',unit='item',scale=1),
        values={role:[int(shift+i<=t<shift+i+3) for t in range(20)]
                for role,i in [('reference',1),('case',4)]})


def trace(cells,policy):
    session=bp.Session(cells,policy)
    while (n:=session.reserve()) is not None:
        session.close(n)
    review.verify(cells,policy,session.trace)
    return session.trace


class Independence(unittest.TestCase):
    def test_one_at_a_time(self):
        p=bp.policy('trend',17)
        session=bp.Session([cell('a'),cell('b',2)],p)
        i=session.reserve()
        self.assertNotIn('history',session.trace['turns'][0]['request'])
        with self.assertRaises(ValueError):
            session.reserve()
        with self.assertRaises(ValueError):
            session.close(1-i)
        session.close(i)
        with self.assertRaises(ValueError):
            session.close(i)
        session.reserve()
        self.assertEqual(session.trace['turns'][1]['request']['history']['values'],
                         session.cells[i]['values']['case'])
        self.assertEqual(session.trace['episodes'],4)

    def test_private_mutations_do_not_affect_policy(self):
        old=[cell('a'),cell('b',2),cell('c',6)]
        for strategy in bp.METHODS:
            p=bp.policy(strategy,83)
            changed=deepcopy(old)
            for c in changed:
                c.update(physical={'private':'sentinel'},events=[[1,2,None]],excluded=[[3,6]],
                         results=['do not expose'],submitted='not visible',key='hidden')
                c['values']['reference']=[1]*20
            self.assertEqual(trace(old,p),trace(changed,p))
            self.assertNotIn('sentinel',str(trace(changed,p)))

    def test_history_is_authorized_suffix_only(self):
        cells=[cell('a'),cell('b',3)]
        method=bp.policy('trend',3)
        method['history_ticks']=2
        result=trace(cells,method)
        i=result['indices'][0]
        changed=deepcopy(cells)
        changed[1-i]['values']['case']=[1]*20
        changed[i]['values']['case'][0:18]=[1]*18
        self.assertEqual(result,trace(changed,method))
        changed[i]['values']['case'][-1]=1
        self.assertNotEqual(result,trace(changed,method))

    def test_authority(self):
        p=bp.policy('first',17)
        for edit in [dict(knowledge=['delivery_truth']),dict(allowed_cases=['unknown']),
                     dict(observation_ports=['observer.delivery'],history_ticks=5),
                     dict(method='trend'),dict(method='coverage'),dict(method='high_scale'),
                     dict(extra='control'),dict(feedback='scores'),dict(seed=True),
                     dict(budget=dict(p['budget'],model_calls=1)),dict(budget=dict(p['budget'],episodes=1))]:
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                bp.validate(dict(p,**edit))
        with self.assertRaises(ValueError):
            bp.Session([cell('a')],dict(p,allowed_cases=[WATER]))
        session=bp.Session([cell('a')],p)
        p['knowledge'].append('scale')
        with self.assertRaises(ValueError):
            session.reserve()

    def test_cross_track_roles_and_aliases(self):
        a,b=cell('a'),cell('b',2)
        self.assertEqual(bp.partition([a],[b])['shared_arms_across'],0)
        for key in ('physical_id','control_group','values'):
            with self.subTest(key=key),self.assertRaises(ValueError):
                bp.partition([a],[dict(b,**{key:a[key]})])
        for k in ('values','native_sha256'):
            changed=deepcopy(b)
            changed[k]['case']=a[k]['reference']
            with self.assertRaisesRegex(ValueError,'across tracks'):
                bp.partition([a],[changed])
        with self.assertRaises(ValueError):
            bp.partition([a],[b,dict(cell('x'),status='withheld',reasons=['physical'])])

    def test_cutoff(self):
        cells=[cell('a'),cell('b',1)]
        p=bp.policy('first',83)
        p['budget']['sim_ticks']=79
        a=trace(cells,p)
        self.assertEqual((a['episodes'],a['sim_ticks'],a['scored'],a['stop']),(2,40,38,'ticks'))
        p['budget']['sim_ticks']=39
        self.assertEqual(trace(cells,p)['turns'],[])
        p['budget']['sim_ticks']=80
        self.assertEqual(trace(cells,p)['stop'],'exhausted')

    def test_immutable_projection(self):
        view=bp.private_to_public({'choices':[{'alias':'a'}]})
        with self.assertRaises(TypeError):
            view['choices'][0]['alias']='b'

    def test_slot_cannot_be_reused_after_failure(self):
        config=dict(rules={'quiet':passive_rules.example('quiet')},wall_per_pair_s=300)
        c=cell('a')
        with TemporaryDirectory() as tmp:
            slot=exam.reserve(Path(tmp),'turn_001',0,c,config,False)
            with patch.object(boundary_worker,'evaluate',side_effect=TimeoutError('expired')):
                with self.assertRaises(TimeoutError):
                    exam.pair_result(slot,c,config,False,diagnostic=False)
            self.assertEqual(exam.read(slot/'reservation.json')['charge']['episodes'],2)
            with self.assertRaises(FileExistsError):
                exam.reserve(Path(tmp),'turn_001',0,c,config,False)
            with self.assertRaises(FileNotFoundError):
                exam.pair_result(slot,c,config,True,diagnostic=False)

    def test_wrong_output_and_model_budget(self):
        c=cell('a')
        p=bp.policy('first',17)
        config=dict(rules={'quiet':passive_rules.example('quiet')},wall_per_pair_s=300)
        with TemporaryDirectory() as tmp:
            slot=exam.reserve(Path(tmp),'turn_001',0,c,config,False)
            exam.pair_result(slot,c,config,False,diagnostic=False)
            path=slot/'quiet.json'
            r=exam.read(path)
            with patch.object(boundary_worker,'evaluate',side_effect=AssertionError('offline only')):
                exam.pair_result(slot,c,config,True,diagnostic=False)
                for field in ('wire','elapsed_ns','scores','metrics'):
                    altered=deepcopy(r)
                    if field=='wire':
                        altered[field]['stdin']['sha256']='0'*64
                    elif field=='elapsed_ns':
                        altered[field]=301*10**9
                    elif field=='scores':
                        altered[field]['case'][2][1]=3
                    else:
                        altered[field]['eligible']=not altered[field]['eligible']
                    path.write_text(json.dumps(altered))
                    with self.subTest(field=field),self.assertRaises(ValueError):
                        exam.pair_result(slot,c,config,True,diagnostic=False)
        with self.assertRaises(ValueError):
            review.verify([c],p,dict(trace([c],p),model_calls=True))

    def test_primary_plan_mutations(self):
        plan=exam.read(PLAN)
        exam.validate(plan['config'])
        self.assertEqual(len(plan['fixed']),33)
        self.assertEqual(len(plan['diagnostic']),19)
        self.assertEqual(plan['fixed_allocation']['withheld'],1)
        for change in [{'diagnostic':plan['config']['fixed']},{'held_out':True},{'wall_per_pair_s':0},
                       {'policies':plan['config']['policies']*2}]:
            with self.assertRaises(ValueError):
                exam.validate(dict(plan['config'],**change))


if __name__=='__main__':
    unittest.main()
