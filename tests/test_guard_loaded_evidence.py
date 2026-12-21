"""Local loaded-window reader controls. Manufactured readings never qualify a native run."""
from collections import Counter
import json
from pathlib import Path

import numpy as np
import pytest

from setup import audit_s1_guard_loaded as audit

CONFIG = Path(__file__).resolve().parents[1] / 'configs/design'
PLAN = audit.load(CONFIG/'robot_transfer_v2.json')
GRIP = audit.load(CONFIG/'body_gripper_v4.json')
PACKAGE = audit.load(CONFIG/'reference_package_v3.json')
CAP = audit.load(CONFIG/'capping_commissioning_v3.json')
LOAD = audit.load(CONFIG/'grip_load_instruments_v1.json')
SIZE = PACKAGE['body_size_m']
M = dict(package=PACKAGE,capper_plan=CAP,grip_load_instruments={'plan':LOAD})
Q = [1.,0.,0.,0.]
ZERO = [0.,0.,0.]


def fixture(y=-.35,z=.84):
    body=dict(body_path=audit.BODY_PATH,position_world_m=[.65,y,z],orientation_wxyz=Q,
              aabb_min_world_m=[.57,y-.06,z-.04],aabb_max_world_m=[.73,y+.06,z+.04])
    b,lo,hi=audit.body_geometry(body,SIZE)
    tool=dict(carrier=dict(p=[.65,y,z+.005],q=Q),
              jaws=[dict(p=[.65,y+sign*.064,z+.005],q=Q) for sign in (-1,1)])
    return b,lo,hi,tool


def observe(c,at,y=-.35,z=.84,source=10.,grip=0.,q=0.,open_jaws=True,speed=0.):
    b,lo,hi,tool=fixture(y,z)
    c.update(at,b,lo,hi,[speed,0,0,0,0,0],tool,open_jaws,source,grip,grip,q,10.)


def initial():
    c=audit.Custody(PLAN,GRIP,SIZE)
    for i in range(1,62):
        observe(c,i)
    assert c.initially_supported and c.owner==audit.PICK
    return c


def held():
    c=initial()
    for i in range(62,123):
        observe(c,i,z=.975,source=0,grip=10,open_jaws=False)
        if i==121:
            assert c.owner=='transit:'+audit.TRANSIT
    assert c.owner=='ROBOT'
    return c


def test_supported_transfer_and_final_dwell():
    c=held()
    for i in range(123,184):
        observe(c,i,y=.25,source=0,q=10)
    assert c.owner=='Q502'
    assert [e['frame'] for e in c.events]==[62,122,183]
    c.compare(dict(owner='Q502',body_path=audit.BODY_PATH,in_transit=None))
    phases=Counter(dict.fromkeys(audit.PHASES,144))
    audit.completion(False,c,phases,True,['lock','unlock'],1,False)
    with pytest.raises(ValueError,match='missing locked carry'):
        audit.completion(False,c,phases,True,['lock','unlock'],0,False)
    phases['WAIT_PROOF']=60
    with pytest.raises(ValueError,match='shortened final'):
        audit.completion(False,c,phases,True,['lock','unlock'],1,False)
    with pytest.raises(ValueError,match='support lost'):
        observe(c,184,y=.25,source=0,q=0)


@pytest.mark.parametrize('wrong',[{'q':7.99},{'speed':.011},{'grip':2.},{'open_jaws':False},{'y':.45}])
def test_false_receipt_cannot_replace_contact(wrong):
    c=held()
    for i in range(123,188):
        observe(c,i,**{'y':.25,'source':0,'q':10,**wrong})
    assert c.owner=='ROBOT'
    with pytest.raises(ValueError,match='custody'):
        c.compare(dict(body_path=audit.BODY_PATH,owner='Q502',in_transit=None))


def test_lost_support_resets_stability():
    c=held()
    for i in range(123,244):
        observe(c,i,y=.25,source=0,q=0 if i==183 else 10)
    assert c.owner=='ROBOT'
    observe(c,244,y=.25,source=0,q=10)
    assert c.owner=='Q502'


@pytest.mark.parametrize('wrong',[{'z':.933},{'source':1.2},{'grip':7.99}])
def test_incomplete_pickup_cannot_transfer_ownership(wrong):
    c=initial()
    for i in range(62,130):
        observe(c,i,**{'z':.975,'source':0,'grip':10,'open_jaws':False,**wrong})
    assert c.owner!='ROBOT'


def test_no_close_control_is_not_a_transfer():
    c=initial()
    phases=Counter(dict.fromkeys(audit.PHASES[:5],144))
    audit.completion(True,c,phases,False,[],0,False)
    for flag in (True,False):
        with pytest.raises(ValueError,match='no-close'):
            audit.completion(True,c,phases,flag,[],0,not flag)
    phases['CLOSE']=143
    with pytest.raises(ValueError,match='insufficient'):
        audit.completion(True,c,phases,False,[],0,False)
    phases['CLOSE']=144
    with pytest.raises(ValueError,match='no-close'):
        audit.completion(True,held(),phases,False,[],0,False)


def test_lid_seat_rebuilt_from_pose():
    b=fixture()[0]
    lid=dict(body_id=audit.UID,lid_id=audit.LID,p=[.65,-.35,.8791],q=Q,v=ZERO,w=ZERO,
             seated=True,joint_present=True,tool_contact_N=0.)
    assert audit.check_lid(M,lid,b,{})==0
    for changed in [dict(p=[.65,-.35,.882]),dict(lid_id='LA016'),dict(joint_present=False),dict(v=[0,0,float('nan')])]:
        with pytest.raises(ValueError):
            audit.check_lid(M,{**lid,**changed},b,{})
    raw={audit.LID:{'ROBOT_CARRIER':dict(normal_N=[0,0,.11],friction_N=ZERO)}}
    with pytest.raises(ValueError,match='tool load'):
        audit.check_lid(M,dict(lid,tool_contact_N=.11),b,raw)


def test_independent_joint_sample_binding():
    q=[.25]*6
    rb=dict(frame=1,joints=q,joint_targets=q,ros2_reference_targets=q,actual_ROS2_control=True)
    row=dict(frame=1,sim_s=audit.DT,robot=rb)
    sample=dict(frame=1,step=383,sim_s=383/120,before=q,after=q,q=q,post=q,reference=q)
    audit.check_sample(row,dict(frame=1),sample,1,382,None)
    for changed in [dict(step=384),dict(q=[0.]*6),dict(after=[1.]*6),
                    dict(post=[2.]*6),dict(reference=[.26]*6),dict(frame=2)]:
        with pytest.raises(ValueError):
            audit.check_sample(row,dict(frame=1),dict(sample,**changed),1,382,None)


def test_actual_ledge_points_and_reactions():
    b,_,_,tool=fixture()
    points=[dict(item_id=audit.UID,jaw=i,points=[dict(force_N=5.,normal=[0,0,-1],
               point_world_m=[.65,-.35+sign*.053,.80])]) for i,sign in enumerate((-1,1))]
    rb=dict(jaw_normal_forces_N=[[[0,0,-5.]],[[0,0,-5.]]],jaw_friction_forces_N=[[ZERO],[ZERO]],
            jaw_contact_points=points,grip_load_kg=float(np.float32(10.)/np.float32(audit.GRAVITY)))
    body=dict(handling_contact_forces_N={k:[0.,0.,5.] for k in audit.JAWS},friction_forces_N={})
    args=(rb,body,(b,tool),GRIP,SIZE,.001)
    assert audit.grip_forces(*args)==10.
    audit.check_block(60.,60.,10.,LOAD['load_path'])
    points[1]['points'][0]['point_world_m'][0]+=1.
    assert audit.grip_forces(*args)==5.
    with pytest.raises(ValueError,match='insufficient'):
        audit.check_block(30.,60.,10.,LOAD['load_path'])
    body['handling_contact_forces_N'][audit.JAWS[0]][2]=4.
    with pytest.raises(ValueError,match='reaction'):
        audit.grip_forces(*args)
    rb['jaw_contact_points']=[]
    with pytest.raises(ValueError,match='point forces'):
        audit.grip_forces(*args)


def test_missing_or_interrupted_is_not_eligible(tmp_path):
    assert not audit.audit(tmp_path)['passed']
    for name in ('result_partial.json','rejected_step.json','failure.json'):
        folder=tmp_path/name.split('.')[0]
        folder.mkdir()
        (folder/name).write_text(json.dumps({'reason':'test'}))
        result=audit.audit(folder)
        assert result['passed'] is False and 'partial' in result['error']
        assert not result['transfer_completed'] and not result['whole_testbed_qualified']


def test_no_close_ledger_no_hidden_transfer():
    source=dict(event='external_body_admission',tick=0,item_id=audit.UID,source=audit.PICK,body_path=audit.BODY_PATH)
    ledger=dict(events=[source],items={audit.UID:dict(owner=audit.PICK,body_path=audit.BODY_PATH,in_transit=None)},
                transfers={})
    audit.verify_ledger(ledger,initial(),{})
    with pytest.raises(ValueError,match='extra custody'):
        audit.verify_ledger(dict(ledger,transfers={'fake':{}}),initial(),{})
    with pytest.raises(ValueError,match='custody events'):
        audit.verify_ledger(dict(ledger,events=[source,source]),initial(),{})
    with pytest.raises(ValueError,match='custody'):
        audit.verify_ledger(dict(ledger,items={audit.UID:dict(owner='ROBOT',body_path=audit.BODY_PATH,
                                                            in_transit=None)}),initial(),{})
