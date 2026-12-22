"""Developer controls on common exposure, evidence and grants. No active plant commands."""
from copy import deepcopy
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from sim.profile_demo import fixed_study as exam

ROOT=exam.HERE.parents[1]
EXAM=ROOT/'outputs/plantarena_fixed_20261222/trial01'
PLAN='9aae70f367ab7ac26d944e2884b4a98fa848d4dcf9ec2401714b1dd943deadb5'


def cell():
    data=dict(reference=[9.]*130,case=[9.]*80+[8.]*50)
    return dict(domain='robot',source='fresh_isaac_ros2',join='handoff',key='base',study_index=0,
        status='verified',normal_control=False,physical_id='a'*64,case_id='robot.inspection_pickup_hold@0.2.1',
        control_group='b'*64,lineage='robot.lab_lineage@0.2.1',end=130,warmup=1,grid=1,threshold=.5,
        header=dict(abi='plantarena.passive.v1',port='instrument.reported',sample_period_s=1,
                    semantic='inspection_fixture_occupancy',unit='item',scale=1),
        native_sha256=dict(reference='c'*64,case='d'*64),reasons=[],events=[[70,120,95]],excluded=[],
        physical=dict(status='COMPLETE',reference=0,candidate=1,excess=1,first_incremental=95),
        native_calendar=dict(new_misses=[1],propagated_generations=[],missing_at_last_due_delta=1,
            case=dict(deficit=dict(area_package_ticks=123)),reference=dict(deficit=dict(area_package_ticks=0))),
        values={k:[int(v<9)for v in values] for k,values in data.items()},flow=None)


def subject(name):
    tree=exam.passive_rules.example(name)
    return dict(id=name,rule=tree,rule_sha256=exam.identity(tree))


class Common(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)

    def test_plan_disallows_duplicate_studies(self):
        with patch.object(exam.exam_source,'load_study',return_value=[cell()]):
            with self.assertRaisesRegex(ValueError,'Repeated study'):
                exam.catalog([('one','a'*64),('two','a'*64)])

    def test_independent_of_names_and_private_truth(self):
        x=cell()
        outputs=[]
        for desired in ('a','b'):
            y=deepcopy(x)
            y.update(physical_id=desired*64,case_id=desired,events=[],excluded=[[5,30]],physical=None)
            frames=y['values']['case']
            outputs.append(exam.monitor(subject('rolling')['rule'],y['header'],frames,time.monotonic_ns()+10**9))
        self.assertEqual(outputs[0],outputs[1])
        self.assertEqual(outputs[0][89],[89,89,1.0])

    def test_reject_duplicated_condition_and_exposure(self):
        x=cell()
        for key, message in [('control_group','configuration'),('physical_id','physical pair'),
                             ('values','released pair'),('native_sha256','Arm reused')]:
            other=dict(deepcopy(x),physical_id='1'*64,control_group='2'*64,
                       native_sha256=dict(reference='3'*64,case='4'*64),
                       values=dict(reference=[1]*130,case=[1]*120+[0]*10))
            other[key]=x[key]
            with self.subTest(key=key), self.assertRaisesRegex(ValueError,message):
                exam.validate_partitions([x],[other])

    def test_monitors_receive_only_the_header_and_one_release(self):
        records=[]
        class Witness:
            def __init__(self,spec,header):
                records.append((deepcopy(spec),dict(header)))
            def step(self,value):
                self_test.assertIs(type(value),int)
                records.append(value)
                return float(value)
        self_test=self
        data=cell()
        rule=subject('rolling')['rule']
        with patch.object(exam.passive_rules,'Monitor',Witness):
            exam.monitor(rule,data['header'],data['values']['case'],time.monotonic_ns()+10**9)
        self.assertEqual(records,[(rule,data['header']),*data['values']['case']])
        self.assertEqual(set(records[0][1]),{'abi','semantic','port','scale','unit','sample_period_s'})

    def test_withheld_slot_and_neutral_ineligibility(self):
        x=cell()
        y=dict(deepcopy(x),status='withheld',reasons=['BACKFLOW'],physical_id='f'*64,values=None)
        z=exam.apply_track(self.path,'fixed',[x,y],subject('quiet'),10,offline=False)
        self.assertTrue(z['complete'])
        self.assertEqual(z['budget']['unavailable_pairs'],1)
        self.assertEqual(z['charged'],dict(episodes=2,sim_ticks=260,scored=258,model_calls=0))
        self.assertEqual(z['rows'][1]['decisions'],0)
        self.assertFalse((self.path/'fixed/quiet/pair_002').exists())
        self.assertTrue(z['rows'][0]['eligible'])
        self.assertEqual(z['rows'][0]['arms'][1]['timely'],0)
        unobserved=dict(deepcopy(x),normal_control=True,events=[])
        before=exam.apply_track(self.path,'neutral',[unobserved],subject('quiet'),10,offline=False)
        self.assertEqual(before['rows'][0]['reasons'],['NO_EVENTS'])

    def test_failure_reservation_is_kept_and_not_replaced(self):
        x=cell()
        with patch.object(exam.passive_rules.Monitor,'step',side_effect=RuntimeError('expected interruption')):
            z=exam.apply_track(self.path,'fixed',[x,x],subject('quiet'),10,offline=False)
        self.assertFalse(z['complete'])
        self.assertEqual(z['charged']['episodes'],2)
        self.assertEqual(z['budget']['episodes'],4)
        self.assertEqual([v['status']for v in z['rows']],['incomplete','not_run'])
        self.assertEqual(z,exam.apply_track(self.path,'fixed',[x,x],subject('quiet'),10,offline=True))
        self.assertTrue((self.path/'fixed/quiet/pair_001/reservation.json').is_file())
        self.assertFalse((self.path/'fixed/quiet/pair_002').exists())

    def test_cannot_inflate_coverage(self):
        x=cell()
        result=exam.apply_track(self.path,'fixed',[x],subject('rolling'),10,offline=False)
        self.assertTrue(result['complete'])
        with patch.object(exam.passive_rules,'Monitor',side_effect=AssertionError('producer called on verify')):
            self.assertEqual(result,exam.apply_track(self.path,'fixed',[x],subject('rolling'),10,offline=True))
        path=self.path/'fixed/rolling/pair_001/case.json'
        data=exam.read(path)
        data[88][2]=1.
        path.write_text(exam.json.dumps(data))
        with self.assertRaises(ValueError):
            exam.apply_track(self.path,'fixed',[x],subject('rolling'),10,offline=True)

    def test_reject_change_in_labels_and_cost(self):
        x=cell()
        exam.apply_track(self.path,'fixed',[x],subject('quiet'),10,offline=False)
        other=deepcopy(x)
        other['events']=[[70,120,None]]
        with self.assertRaises(ValueError):
            exam.apply_track(self.path,'fixed',[other],subject('quiet'),10,offline=True)
        file=self.path/'fixed/quiet/pair_001/reservation.json'
        cost=exam.read(file)
        cost['sim_ticks']-=1
        file.write_text(exam.json.dumps(cost))
        with self.assertRaises(ValueError):
            exam.apply_track(self.path,'fixed',[x],subject('quiet'),10,offline=True)

    def test_rules_only(self):
        artifact=self.path/'rule.json'
        exam.put(artifact,subject('always')['rule'])
        with self.assertRaises(ValueError):
            exam.subjects([('one',artifact),('alias',artifact)])
        artifact.write_text('{"module":"monitor.py","labels":"judge"}')
        with self.assertRaises(ValueError):
            exam.value_or_error(artifact)
        with self.assertRaises(ValueError):
            exam.value_or_error(exam.HERE/'rolling_monitor.py')
        with self.assertRaises(ValueError):
            exam.monitor(subject('rolling')['rule'],cell()['header'],[0],0)


@unittest.skipUnless((EXAM/'replay.json').exists(),'Optional frozen local exam')
class Original(unittest.TestCase):
    def test_fixed_scope(self):
        self.assertEqual(exam.digest(EXAM/'plan.json'),PLAN)
        for run in ('run01','run02'):
            record=exam.read(EXAM/run/'report.json')
            self.assertEqual(record['protocol_sha256'],PLAN)
            common=record['tracks']['fixed']
            self.assertTrue(common['comparable'])
            self.assertFalse(common['planned_input_complete'])
            self.assertEqual((common['budget']['planned_pairs'],common['budget']['unavailable_pairs']),(18,1))
            for entrant in common['participants']:
                self.assertEqual(entrant['charged']['scored'],113898)
                self.assertEqual(entrant['charged']['sim_ticks'],115820)
                self.assertEqual(entrant['charged']['episodes'],34)
                self.assertEqual(entrant['input_order'],common['ordered_input_sha256'])
            for other in list(record['tracks'].values())[1:]:
                self.assertEqual(other['budget']['scored'],21240)


if __name__=='__main__':
    unittest.main()
