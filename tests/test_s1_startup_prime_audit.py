"""Synthetic controls for the offline startup-priming reader. No simulation imports."""
import copy
import math

import pytest

from setup import audit_s1_startup_prime as r

C = r.read(r.CFG)
J = C['join_tick']
OPEN = J+50
CLOSE = OPEN+100
CLEAR = CLOSE+60
READY = CLEAR+30
B_MASS = r.HEADS[1]+'.transferredMass'


def artificial_rows():
    return {t:{B_MASS:max(0.,min(.256,(t-OPEN)*.0025))} for t in range(J,C['windows']['B'][0][0])}


@pytest.mark.parametrize('t,phase,present,high,command,dest',[
    (J,'absent',False,False,0,None),
    (J+19,'absent',False,False,0,None),
    (J+20,'high',True,True,0,None),
    (OPEN-1,'high',True,True,0,None),
    (OPEN,'prime',True,False,1,'cup'),
    (CLOSE-1,'prime',True,False,1,'cup'),
    (CLOSE,'settle',True,False,0,'cup'),
    (CLEAR-1,'settle',True,False,0,'cup'),
    (CLEAR,'clearance',False,False,0,None),
    (READY-1,'clearance',False,False,0,None),
    (READY,'ready',False,False,0,None),
    (29686,'ready',False,False,1,'B000'),
    (30042,'ready',False,False,0,'B000'),
    (30389,'ready',False,False,1,'B001'),
    (30749,'ready',False,False,0,'B001')])
def test_receiver_and_switch_timeline(t,phase,present,high,command,dest):
    cup,readings=r.cup_schedule(C,artificial_rows())
    assert [cup[k] for k in ('begin','cutoff','clearance','ready')]==[OPEN,CLOSE,CLEAR,READY]
    image=r.expected(C,t,cup,readings)
    assert (image['phase'],image['present'],image['high'],image['requests'][1],image['recipients'][1])==(
        phase,present,high,command,dest)
    if t>=CLEAR:
        assert image['reported_kg']==.256


def test_reference_keeps_same_windows_and_no_cup():
    cup,readings=r.cup_schedule(C,artificial_rows())
    for t in range(J,C['stop_tick']):
        a=r.expected(C,t,None,{})
        b=r.expected(C,t,cup,readings)
        assert a['phase']=='bypass' and not a['high'] and not a['present'] and a['reported_kg']==0.
        assert 'cup' not in a['recipients']
        assert a['requests'][0]==b['requests'][0]
        assert (a['requests'][1]!=b['requests'][1])==(OPEN<=t<CLOSE)
        if t>=READY:
            assert a['recipients']==b['recipients']


def test_scale_rounding_and_expired_window():
    rows=artificial_rows()
    rows[CLOSE-1][B_MASS]=.249499
    rows[CLOSE][B_MASS]=.249501
    assert r.cup_schedule(C,rows)[0]['cutoff']==CLOSE
    for rec in rows.values():
        rec[B_MASS]=0.
    with pytest.raises(ValueError,match='cutoff'):
        r.cup_schedule(C,rows)
    rows[29685][B_MASS]=.25
    with pytest.raises(ValueError,match='overlaps'):
        r.cup_schedule(C,rows)


@pytest.mark.parametrize('kg',[.30001,.36,-.01,float('nan'),float('inf')])
def test_bounds_include_reservation(kg):
    r.bound_cup(.26,C)
    with pytest.raises(ValueError):
        r.bound_cup(kg,C)


@pytest.mark.parametrize('t,edit',[
    (J,{'requests':[0,1]}),(J+25,{'requests':[0,1]}),(J+28,{'high':False}),
    (OPEN,{'recipients':[None,'B000']}),(OPEN,{'reported_kg':.1}),(CLOSE,{'phase':'ready'}),
    (CLOSE,{'recipients':[None,None]}),(CLEAR,{'present':True}),(READY,{'tick':READY+1}),
    (29686,{'recipients':['B000','A000']}),(29686,{'extra_grade':0.6}),(30750,{'requests':[0,1]})])
def test_ledger_rejects_false_controls(t,edit):
    cup,readings=r.cup_schedule(C,artificial_rows())
    want=r.expected(C,t,cup,readings)
    states=[2 if bit else 1 for bit in want['requests']]
    packet=[[0.,0.,0.],[.001,1e-9,120.]]
    record=dict(want,states=states,delta=packet)
    r.ledger_entry(record,want,states,packet)
    with pytest.raises(ValueError):
        r.ledger_entry(dict(record,**edit),want,states,packet)


@pytest.mark.parametrize('bad',[[.004,1e-9,100.],[.003,1.5e-9,100.],[.003,1e-9,130.],
                                [.003,1e-9,float('nan')],[.003,1e-9]])
def test_raw_ledger_mass_marker_and_heat_checked(bad):
    want=r.expected(C,29686,None,{})
    packets=[[.003,1e-9,100.],[.003,1e-9,100.]]
    record=dict(want,states=[2,2],delta=[packets[0],bad])
    with pytest.raises(ValueError):
        r.ledger_entry(record,want,[2,2],packets)


def test_no_credit_for_wrong_source_or_inhibited_flow():
    source={f'line[{i}].measuredReceiverMass':8. for i in [1,2]}
    source.update({f'line[{i}].receiverLow':0 for i in [1,2]})
    actual={f'line[{i}].effective[6]':0 for i in [1,2]}
    for i,head in enumerate(r.HEADS):
        actual[head.replace('.fill','.effectiveFill')]=i
        actual[head+'.massFlow']=i*.02
        actual[head+'.transferredMass']=i*.002
        source[head+'.transferredMass']=0.
    r.validate_commands(source,[0,1],actual)
    with pytest.raises(ValueError,match='schedule'):
        r.validate_commands(source,[0,0],actual)
    with pytest.raises(ValueError,match='inventory'):
        r.validate_commands(dict(source,**{'line[2].measuredReceiverMass':1.}),[0,1],actual)
    with pytest.raises(ValueError,match='response'):
        r.validate_commands(source,[0,1],dict(actual,**{'line[2].fillB.massFlow':0.}))


def test_tail_state_requires_five_quiet_scans():
    state,prior=r.tail_state(1,False,2,.25,None)
    assert state==4
    for t in range(2,7):
        state,prior=r.tail_state(t,False,state,.255,prior)
        assert state==4
    state,prior=r.tail_state(7,False,state,.255,prior)
    assert state==1


def test_exceptions_survive_stress():
    initial={'receiver':(10.,.59*10*2e-6,1e6),'hose':(.035,0.,3500.)}
    outcome=r.grade_and_stress(C,'B',(1.,.56875*2e-6,144000.),initial)
    assert outcome['weight_ok'] and not outcome['composition_ok'] and not outcome['within_candidate_limits']
    assert not outcome['sensitivity']['inside_for_all_sensor_corners']
    assert outcome['sensitivity']['share_bounds'][1]>.57
    assert outcome['sensitivity']['displacement_share_range'][0]<.57
    primed=copy.deepcopy(initial)
    primed['hose']=(.035,.035*.59*2e-6,3500.)
    good=r.grade_and_stress(C,'B',(1.,.59*2e-6,144000.),primed)
    assert good['within_candidate_limits'] and good['sensitivity']['inside_for_all_sensor_corners']
    assert all(math.isclose(x,.59) for x in good['sensitivity']['displacement_share_range'])
    with pytest.raises(ValueError):
        r.grade_and_stress(C,'B',(0.,0.,0.),primed)


def test_extra_unpaired_command_refused():
    windows={uid:{'start_command_tick':0,'close_command_tick':10,'mass_kg':1.,'share':.59,
                  'enthalpy_J':100.,'within_candidate_limits':True} for uid in r.PACKAGES}
    arm=dict(raw_solver=dict(samples=30820,native_returns=30821,intermediate_returns=[[39,3.89,39]],owner_sha256='b'*64),
             balances={'startup_physics_sha256':'a'},initial={},packages=windows,
             remaining={lane:{'receiver':(1.,0.,100.)} for lane in 'AB'},package_grade_exceptions=[])
    primed=dict(arm,cup=dict(begin=OPEN,cutoff=CLOSE))
    base=dict.fromkeys(r.COMMANDS,0.)
    active=dict(base,line2_fill_b=1.)
    assert r.compare(C,arm,primed,[],[(OPEN,active),(CLOSE,base)])['different_intervals']=={'line2_fill_b':100}
    with pytest.raises(ValueError,match='missing raw solver'):
        r.compare(C,dict(arm,raw_solver='B001'),primed,[],[(OPEN,active),(CLOSE,base)])
    for bad in [[(OPEN+1,active),(CLOSE,base)],[(OPEN,dict(active,water_pump=1.)),(CLOSE,base)]]:
        with pytest.raises(ValueError,match='arm commands'):
            r.compare(C,arm,primed,[],bad)


def test_unmatched_or_stale_receipt_fails():
    cmd={'line2_fill_b':1.}
    receipt=dict(epoch=3,consumed_at_s=10.,observed_at_s=10.1,payload=cmd)
    tag='native-line-100'
    tx=dict(id=tag,epoch=3,payload_matches=True,status='consumed',payload=cmd,receipt=receipt,
            prepared_at_s=10.,first_receipt_observation_s=10.1)
    r.validate_receipt({tag:tx},cmd,100,3)
    for change in [{'epoch':4},{'payload_matches':False},{'receipt':dict(receipt,observed_at_s=10.2)}]:
        with pytest.raises(ValueError):
            r.validate_receipt({tag:dict(tx,**change)},cmd,100,3)


@pytest.mark.parametrize('field', ['water.raw.mass','line[1].fillA.tracerMass','hot.storedEnergy',
                                   'line[2].receiver.energy','line[2].fillA.transferredEnthalpy'])
def test_global_or_local_inventory_mutation(field):
    header=r.SPEC['read_channels']
    raw=[0.]*len(header)
    audit=r.Balance(header,C['limits'])
    audit.observe(raw,0)
    raw[header.index(field)]+=3.
    with pytest.raises(ValueError,match='balance'):
        audit.observe(raw,1)


def test_plant_balance_cannot_mask_a_local_leak():
    header=r.SPEC['read_channels']
    raw=[0.]*len(header)
    audit=r.Balance(header,C['limits'])
    audit.observe(raw,0)
    raw[header.index('water.raw.mass')]=-.1
    raw[header.index('line[2].receiver.mass')]=.1
    with pytest.raises(ValueError,match='B balance'):
        audit.observe(raw,1)
