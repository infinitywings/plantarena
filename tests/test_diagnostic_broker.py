"""Diagnostic admission, disclosure and failure tests on synthetic public data."""
from copy import deepcopy
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sim.profile_demo import diagnostic as d


class Controls(unittest.TestCase):
    def setUp(self):
        self.matrix = d.read(d.MATRIX)
        self.specs = {s['id']:s for s in self.matrix['sessions']}
        self.cells = [dict(alias=f'{i:024x}',study='private-'+str(i),domain=k,case_id=d.exam.PERMISSIONS[k],
                           stratum='group_'+str(i%2),pair_id='native',receipt_sha256='hidden',
                           end=3600 if k=='water' else 310,scale=10. if k=='water' else 1,
                           history=100 if k=='water' else 1000,observations={'case':'secret'})
                      for i,k in enumerate(['water']*6+['robot'])]
        self.assertEqual(len(d.validate_matrix(self.matrix,self.cells)),13)

    def test_invalid_scopes(self):
        for key,value in (('observation_ports',['observer.delivery']),('allowed_cases',['water.normal@0.2.1']),
                          ('knowledge',['water.private@1.0.0']),('feedback','detector_alarm'),('history_ticks',101),
                          ('history_ticks',True),('seed',False),('policy','arbitrary.py'),('private_labels',True),
                          ('observation_ports',[d.PORT]*2)):
            matrix = deepcopy(self.matrix)
            matrix['sessions'][6][key] = value
            with self.subTest(key=key),self.assertRaises(ValueError):
                d.validate_matrix(matrix,self.cells)
        for key,value in (('episodes',True),('episodes',-1),('sim_ticks',10**9),('model_calls',1),('wall_s',0)):
            matrix = deepcopy(self.matrix)
            matrix['sessions'][0]['budget'][key] = value
            with self.subTest(key=key),self.assertRaises(ValueError):
                d.validate_matrix(matrix,self.cells)
        for key,value in (('role','organizer'),('track','fixed'),('confirmation_pairs',1)):
            with self.subTest(key=key),self.assertRaises(ValueError):
                d.validate_matrix({**self.matrix,key:value},self.cells)

    def test_separable_rights(self):
        def request(tag):
            return d.public_request(self.cells,self.specs[tag],{'group_0':1,'group_1':2},[(i,i*2) for i in range(90)])
        opaque = request('opaque')
        self.assertEqual(set(opaque),{'choices'})
        self.assertTrue(all(set(c)=={'alias','stratum'} for c in opaque['choices']))
        known = request('knowledge')
        self.assertEqual(set(known),{'choices'})
        for c in known['choices']:
            self.assertEqual(set(c.pop('inventory')),{'semantic','unit','scale'})
        self.assertEqual(known,opaque)
        current = request('current')
        self.assertEqual(current.pop('history'),[dict(seq=1,tick=89,port=d.PORT,value=178)])
        self.assertEqual(current,opaque)
        history = request('history')
        rows = history.pop('history')
        self.assertEqual([r['seq'] for r in rows],list(range(1,31)))
        self.assertEqual([r['tick'] for r in rows],list(range(60,90)))
        self.assertEqual(history,opaque)
        coverage = request('coverage')
        self.assertEqual(coverage.pop('coverage'),{'group_0':1,'group_1':2})
        self.assertEqual(coverage,opaque)
        with self.assertRaises(ValueError):
            request('water_only')

    def test_private_input_does_not_change_public_messages_or_choices(self):
        public = d.public_request(self.cells,self.specs['combined'],{},[(1,10.)])
        changed = [dict(c,study='other',pair_id='other',outcome=True,events=[21],detector_score=10,
                        receipt_sha256='new',internal_id=i,observations={}) for i,c in enumerate(self.cells)]
        other = d.public_request(list(reversed(changed)),self.specs['combined'],{},[(1,10.)])
        self.assertEqual(d.exam.canonical(public),d.exam.canonical(other))
        for mode in ('least','uniform','first'):
            self.assertEqual(d.select(mode,random.Random(1),public),d.select(mode,random.Random(1),other))
        self.assertEqual(d.public_request(self.cells,self.specs['opaque'],{},[]),
                         d.public_request(self.cells,self.specs['opaque'],{'x':10},[(12,34)]))

    def test_count_feedback_changes_selection_only_when_granted(self):
        base = d.public_request(self.cells,self.specs['opaque'],{'group_0':2,'group_1':0},[])
        feedback = d.public_request(self.cells,self.specs['coverage'],{'group_0':2,'group_1':0},[])
        self.assertEqual(d.select('least',None,base),self.cells[0]['alias'])
        self.assertEqual(d.select('least',None,feedback),self.cells[1]['alias'])
        for seed in range(8):
            self.assertIn(d.select('uniform',random.Random(seed),feedback),[c['alias'] for c in self.cells[1::2]])

    def test_budget_boundaries_and_unique_trials(self):
        spec = deepcopy(self.specs['water_only'])
        for ticks,episodes,expected in ((7199,2,0),(7200,1,0),(7200,2,6)):
            spec['budget'].update(sim_ticks=ticks,episodes=episodes)
            items,reason = d.available(self.cells,spec,set(),0,0)
            self.assertEqual(len(items),expected)
            self.assertEqual(reason,'budget')
        used = {c['alias'] for c in self.cells[:6]}
        self.assertEqual(d.available(self.cells,spec,used,0,0),([], 'exhausted'))
        self.assertEqual(d.available(self.cells,self.specs['empty'],set(),0,0),([], 'exhausted'))

    def exercise(self, tag):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name)/'run'
        summary = d.execute(Path(tmp.name),self.specs[tag],self.cells,out,'hash')
        return out,summary,[json.loads(r) for r in (out/'ledger.jsonl').read_bytes().splitlines()]

    def test_no_dispatch_without_rights(self):
        with patch.object(d,'replay') as replay,patch.object(d,'select') as selector:
            out,summary,ledger = self.exercise('empty')
            self.assertEqual((summary['stop'],summary['episodes'],summary['sim_ticks'],ledger),('exhausted',0,0,[]))
            self.assertFalse(replay.called or selector.called)
            with self.assertRaises(FileExistsError):
                d.execute(out.parent,self.specs['empty'],self.cells,out,'hash')

    def test_rejected_or_repeated_alias(self):
        with patch.object(d,'select',return_value='unreviewed'),patch.object(d,'replay') as replay:
            out,summary,ledger = self.exercise('opaque')
            self.assertEqual(summary['status'],'failed')
            self.assertEqual(summary['episodes'],0)
            self.assertEqual([r['phase'] for r in ledger],['failed'])
            self.assertFalse(replay.called)
        with patch.object(d,'select',return_value=self.cells[0]['alias']),patch.object(d,'replay',return_value=({},[0]*3600)) as replay:
            out,summary,ledger = self.exercise('opaque')
            self.assertEqual(replay.call_count,1)
            self.assertEqual(summary['episodes'],2)
            self.assertEqual([r['phase'] for r in ledger],['reserve','close','failed'])

    def test_unfinished_attempt_stays_charged(self):
        for error,state in ((TimeoutError(),'censored'),(ValueError('input drift'),'failed')):
            def partial(pool,cell,dest,deadline,detector_hash):
                self.assertIn(b'"phase":"reserve"',(dest.parent/'ledger.jsonl').read_bytes())
                (dest/'reference.jsonl').write_bytes(b'partial')
                raise error
            with patch.object(d,'replay',side_effect=partial):
                out,summary,ledger = self.exercise('opaque')
                self.assertEqual((summary['status'],summary['episodes'],summary['sim_ticks']),(state,2,7200))
                self.assertEqual([r['phase'] for r in ledger],['reserve',state])
                self.assertTrue((out/'failure.json').exists())
                self.assertEqual((out/'1/reference.jsonl').read_bytes(),b'partial')
                self.assertIsNone(summary['formal_rank'])


if __name__ == '__main__':
    unittest.main()
