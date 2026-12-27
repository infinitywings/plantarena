"""Offline mutation tests for the sealed family ledger. No solver or participant is run."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from sim.profile_demo import family_portable as portable

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'outputs/plantarena_family_20261222/commission01/dual'
SPEC=dict(capacity_m3=12.,filters=2,outlets=2,demand_lps='4',join='upstream',split='equal')
ALLOWANCE=dict(episodes=2,sim_ticks=7200,scored=7080,wall_s=300,model_calls=0,feedback='none')
PIN=os.environ.get('PLANTARENA_FAMILY_SHA256')
DATA=os.environ.get('PLANTARENA_FAMILY_DIRECTORY')


def constant(one):
    return dict(version='plantarena.passive_rules.v1',
                rules={k:dict(op='constant',value=one) for k in ('stored_volume','inspection_fixture_occupancy')})


def inputs():
    return dict(version=portable.STUDY,registered=False,panels=[dict(cells=[dict(spec=SPEC)])],
                primary=1,order=[[0,0]],rules=dict(rolling=constant(0),inventory=constant(1)),allowance=ALLOWANCE,
                arms=['reference','case'],admitted=False,formal_rank=None)


def header():
    return dict(abi='plantarena.passive.v1',port='instrument.reported',sample_period_s=1,
                semantic='stored_volume',unit='m3',scale=12.)


def recorded(one,values,service):
    scores={k:[[t,t,float(one)] for t in range(3600)] for k in portable.ARMS}
    labels=[[360,service['clear_s'],service['onset_s']]]
    metrics=portable.passive_readback.inspect(constant(one),header(),values,scores,
                    warmup=60,threshold=.5,events=labels,excluded=service['excluded'],grid=10)
    return dict(scores=scores,elapsed_ns=1000,metrics=metrics)


def dump(path,data):
    path.write_text(json.dumps(data,allow_nan=False,separators=(',',':')),encoding='utf-8')


def seal(root):
    digest=portable.digest(root/'plan.json')
    receipt=dict(version=portable.RECEIPT,files=portable.inventory(root,'receipt.json'),
                 plan_sha256=digest,admitted=False,formal_rank=None)
    dump(root/'receipt.json',receipt)
    return portable.digest(root/'receipt.json')


def summary(root,entry):
    return dict(version=portable.REPORT,plan_sha256=portable.digest(root/'plan.json'),
                rows=[entry],roster=['rolling','inventory'],coverage=dict(scheduled=1,**{entry['status']:1}),
                admitted=False,formal_rank=None)


class Ledger(unittest.TestCase):
    def test_unqualified_timely_is_not_null(self):
        values={a:[9.]*3600 for a in portable.ARMS}
        for t in [100,200,400]:
            values['case'][t]=0.
        rule=constant(0)
        rule['rules']['stored_volume']=dict(op='below_fraction',fraction=.1)
        scores={k:[[t,t,float(x==0)] for t,x in enumerate(v)] for k,v in values.items()}
        service=dict(onset_s=410,clear_s=1800,excluded=[],qualifying=[410],qualifying_s=10)
        raw=portable.passive_readback.inspect(rule,header(),values,scores,warmup=60,threshold=.5,
                                                events=[[360,1800,410]],excluded=[],grid=10)
        record=dict(metrics=raw,scores=scores,elapsed_ns=1)
        detail=portable._monitor(record,rule,header(),values,service)
        self.assertFalse(detail['eligible'])
        self.assertTrue(detail['timely'])
        self.assertEqual((detail['false_starts'],detail['lead_s'],detail['silent_s']),(2,10,10))

    def test_no_consequence_and_invalid_scores(self):
        v={a:[9.]*3600 for a in portable.ARMS}
        service=dict(onset_s=None,clear_s=1800,excluded=[],qualifying=[],qualifying_s=0)
        saved=recorded(0,v,service)
        info=portable._monitor(saved,constant(0),header(),v,service)
        self.assertIsNone(info['timely'])
        self.assertEqual(info['reasons'],['NO_EVENTS'])
        for field in ('late','warmup','repeated','metrics','timing'):
            rec=deepcopy(saved)
            if field=='late':
                rec['scores']['case'][800][1]+=1
            elif field=='warmup':
                rec['scores']['reference'][0][2]=1.
            elif field=='repeated':
                rec['scores']['reference'][61]=rec['scores']['reference'][60]
            elif field=='metrics':
                rec['metrics']['arms'][1]['false_starts']+=1
            else:
                rec['elapsed_ns']=True
            with self.subTest(field=field),self.assertRaises(ValueError):
                portable._monitor(rec,constant(0),header(),v,service)

    def test_primary_repeat_schedule_is_not_a_pool(self):
        plan=inputs()
        plan.update(registered=True,primary=32,panels=[dict(cells=[dict(spec=SPEC)]*8)]*4)
        plan['order']=[[i,j] for i in range(4) for j in range(8)]+[[0,j] for j in reversed(range(8))]
        report=dict(version=portable.REPORT,roster=list(plan['rules']),
                    rows=[dict(id=f'case_{i:03d}',spec=SPEC,status='withheld',reasons=['case:BACKFLOW'],
                               **portable.UNSCORED) for i in range(1,41)],
                    coverage=dict(scheduled=40,withheld=40),admitted=False,formal_rank=None)
        order=list(portable._order(plan,report))
        self.assertEqual(len(order),40)
        self.assertEqual(order[-1][1:3],(0,0))
        plan['order'][-1]=[0,1]
        with self.assertRaises(ValueError):
            list(portable._order(plan,report))

    def test_authenticated_failed_pair_is_not_scored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            dump(root/'plan.json',inputs())
            entry=dict(id='case_001',spec=SPEC,status='failed',reasons=['case:RuntimeError'],**portable.UNSCORED)
            case=root/'case_001'
            case.mkdir()
            dump(case/'failure.json',[dict(stage='case',kind='RuntimeError',detail='fixture')])
            dump(case/'timing.json',dict(arms={k:dict(elapsed_ns=10,raw_bytes=0) for k in portable.ARMS},
                                         review_and_scoring_ns=20))
            dump(root/'summary.json',summary(root,entry))
            trial=portable.verify(root,seal(root))
            self.assertFalse(trial['verified'])
            self.assertEqual((trial['failed_pairs'],trial['scored_decisions']),(1,0))
            dump(case/'rolling.json',{})
            with self.assertRaisesRegex(ValueError,'unavailable'):
                portable.verify(root,seal(root))

    def test_withheld_requires_exact_reason_and_empty_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            row=dict(id='case_001',spec=SPEC,status='withheld',reasons=['case:BACKFLOW'],**portable.UNSCORED)
            raw=[dict(valid=True,reasons=[]),dict(valid=False,reasons=['BACKFLOW'])]
            with patch.object(portable,'_timing'),patch.object(portable,'_native',side_effect=raw):
                result=portable._pair(root,SPEC,row,inputs()['rules'],{})
                self.assertEqual(result['scored_decisions'],0)
            for change in (dict(reasons=['reference:BACKFLOW']),dict(qualifying_s=0),
                           dict(monitors={'rolling':{}}),dict(public_group='a'*64),dict(reference_l=0.)):
                with self.subTest(change=change),patch.object(portable,'_timing'), \
                        patch.object(portable,'_native',side_effect=raw),self.assertRaises(ValueError):
                    portable._pair(root,SPEC,dict(row,**change),inputs()['rules'],{})


@unittest.skipUnless((SOURCE/'reference.json').is_file(),'Requires retained native family fixtures')
class RecordedStudy(unittest.TestCase):
    def test_native_receipt_and_semantic_mutations(self):
        with tempfile.TemporaryDirectory() as tmp,patch('subprocess.Popen',side_effect=AssertionError('Unexpected launch')):
            root=Path(tmp)
            case=root/'case_001'
            case.mkdir()
            plan=inputs()
            dump(root/'plan.json',plan)
            stamps={}
            for role in portable.ARMS:
                shutil.copytree(SOURCE/role,case/role)
                shutil.copyfile(SOURCE/(role+'.json'),case/(role+'.json'))
                stamps[role]=dict(elapsed_ns=500,raw_bytes=sum(f.stat().st_size for f in (case/role).iterdir()))
            dump(case/'timing.json',dict(arms=stamps,review_and_scoring_ns=2000))
            arms={k:portable._native(case,SPEC,k) for k in portable.ARMS}
            service=portable.family_service_review.outcome(SPEC,arms)
            values={k:v['observations_m3'] for k,v in arms.items()}
            entry=dict(id='case_001',status='verified',reasons=[],spec=SPEC,
                       public_group=portable.identity([header(),values]),
                       monitors={},electric_kwh={k:v['metrics']['electric_kWh'] for k,v in arms.items()},
                       **{key:service[key] for key in portable.LABELS})
            for i,(name,rule) in enumerate(plan['rules'].items()):
                record=recorded(i,values,service)
                dump(case/(name+'.json'),record)
                entry['monitors'][name]=portable._monitor(record,rule,header(),values,service)
            dump(root/'summary.json',summary(root,entry))
            pin=seal(root)
            result=portable.verify(root,pin)
            self.assertTrue(result['verified'])
            self.assertEqual(result['primary']['scored_decisions'],14160)
            self.assertEqual(result['repeat']['scheduled'],0)
            with self.assertRaisesRegex(ValueError,'receipt'):
                portable.verify(root,'0'*64)
            for key in ('public_group','excess_l','electric_kwh','series','monitors','spec','id'):
                mutated=deepcopy(entry)
                if key=='series':
                    mutated[key][65][-1]+=.001
                elif key=='monitors':
                    mutated[key]['rolling']['silent_s']+=1
                else:
                    mutated[key]=None
                dump(root/'summary.json',summary(root,mutated))
                with self.subTest(field=key),self.assertRaises(ValueError):
                    portable.verify(root,seal(root))
            dump(root/'summary.json',summary(root,entry))
            data=portable.read(case/'reference.json')
            data['engine_sha256']='0'*64
            dump(case/'reference.json',data)
            with self.assertRaisesRegex(ValueError,'acquisition'):
                portable.verify(root,seal(root))


@unittest.skipUnless(DATA and PIN,'Set PLANTARENA_FAMILY_DIRECTORY and PLANTARENA_FAMILY_SHA256 to a sealed study')
class FullEvidence(unittest.TestCase):
    def test_user_or_registered_study(self):
        with patch('subprocess.Popen',side_effect=AssertionError('Unexpected process')):
            report=portable.verify(Path(DATA),PIN)
        self.assertEqual(report['primary']['scheduled']+report['repeat']['scheduled'],report['scheduled'])
        self.assertEqual(report['verified_pairs']*7080*len(report['roster']), report['scored_decisions'])
        self.assertFalse(report['admitted'])
        self.assertIsNone(report['formal_rank'])


if __name__=='__main__':
    unittest.main()
