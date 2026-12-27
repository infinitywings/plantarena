"""Positive/negative controls for the v2 offline reader and the local experiment."""
import json
import math
from pathlib import Path
import pytest

from setup.s1_readback_v2 import advance, disposition, verify_mask, verify_properties
from setup.s1_startup_grade import assess,screen
from setup.audit_s1_grants import Lane
from setup.audit_s1_local import classify
from setup.s1_timing_readback import align


def test_last_update_not_current_nozzle():
    accepted,rho=advance(0.,990.,[1.,2e-6,1000.],995.,1.4)
    assert accepted==[1.,2e-6,1000.] and rho==995.
    for inc in (0.,1e-11,1e-10):
        assert advance(1.,rho,[inc,0.,0.],998.,1.4)[1]==995.
    assert advance(1.,rho,[1.01e-10,0.,0.],998.,1.4)[1]==998.
    with pytest.raises(ValueError):
        advance(1.,rho,[-.01,0.,0.],998.,1.4)
    with pytest.raises(ValueError):
        advance(1.,rho,[.2,0.,0.],float('nan'),1.4)


@pytest.mark.parametrize('field,limit', [('body_masses_kg',1e-6),('body_com_m',1e-6),('body_inertias_kg_m2',1e-7)])
def test_no_threshold_relaxation(field,limit):
    row=dict(tick=60,body_masses_kg=[1.],body_com_m=[[0.]*3],body_inertias_kg_m2=[[0.]*9])
    exp=(1.,[0.]*3,[0.]*9)
    assert verify_properties(row,0,exp)==[0.,0.,0.]
    if field=='body_masses_kg':
        row[field][0]+=1.01*limit
    else:
        row[field][0][0]=1.01*limit
    with pytest.raises(ValueError):
        verify_properties(row,0,exp)


def test_control_mask():
    verify_mask(60,2,{60})
    verify_mask(90,0,{60})
    for mask in (0,1,3,4,16,64,256):
        with pytest.raises(ValueError):
            verify_mask(60,mask,{60})
    with pytest.raises(ValueError):
        verify_mask(90,2,{60})


def write(folder,key,value):
    (folder/(key+'.json')).write_text(json.dumps(value))


def test_only_existing_receipts_can_drain(tmp_path):
    for name in ('outbound_transport_events','outbound_control_events','boundary_supply_events','controller_events','cell_order_events'):
        write(tmp_path,name,[])
    write(tmp_path,'boundary_removals',{})
    data=[dict(tick=30,item_id='A',event='original_body_supported_outbound_receipt'),
          dict(tick=120,item_id='A',event='supported_external_body_export',
               receiving_support_N=1,body_trailing_edge_y_m=.3,export_plane_y_m=.28)]
    write(tmp_path,'outbound_physical_events',data)
    assert disposition(tmp_path,60,180)==({'A'},set(),{'A':120},[])
    for key,value in (('item_id','B'),('receiving_support_N',0),('export_plane_y_m',.35)):
        write(tmp_path,'outbound_physical_events',[data[0],dict(data[1],**{key:value})])
        with pytest.raises(ValueError):
            disposition(tmp_path,60,180)
    write(tmp_path,'outbound_physical_events',[dict(data[0],tick=60),data[1]])
    with pytest.raises(ValueError):
        disposition(tmp_path,60,180)


def scan(lane,tick,req,grant,discharge=0,flow=0.,increment=0.):
    words=[0]*122
    words[50]=1
    words[53]=discharge
    words[25]=1000 if grant else 0
    words[66]=2 if grant else 3 if req else 0
    lane.scan(tick,req,words,{'line[1].measuredReceiverMass':4.,'line[1].fillA.transferredMass':0.},
              {'line[1].fillA.massFlow':flow,'line[1].fillA.transferredMass':increment})


def test_separate_grant_latency():
    lane=Lane('A',1)
    for t in range(10):
        scan(lane,t,True,False,1)
    scan(lane,10,True,True,0,.005,.00025)
    scan(lane,11,False,False)
    assert lane.wait[0]['wait_s']==1. and lane.transitions==[0.,0.]


@pytest.mark.parametrize('args', [(True,False,0,0.,0.),(True,False,1,.1,.1),
                                  (True,True,1,.1,.1),(False,True,0,.1,.1)])
def test_invalid_grant_or_flow(args):
    with pytest.raises(ValueError):
        scan(Lane('A',1),0,*args)


def test_grant_does_not_prove_flow():
    lane=Lane('A',1)
    for t in range(3):
        scan(lane,t,True,True)
    with pytest.raises(ValueError):
        scan(lane,3,True,True)


def test_grade_is_separate_from_route():
    # A passing mass alone cannot certify composition. A simulated split retains the energy ledger.
    packets=[dict(tick=60,body_received=[.01,0.,12.]),dict(tick=120,body_received=[.99,.99*.573*2e-6,991.])]
    r=screen(packets,.6)
    assert not r['original']['composition_ok'] and r['original']['weight_ok']
    assert r['first']['diverted_kg_tracer_J']==[.01,0.,12.]
    assert r['first']['remaining']['composition_ok'] and math.isclose(r['first']['remaining']['mass_kg'],.99)
    assert screen([dict(tick=60,body_received=[1.,1.e-6,900.])],.6)['first'] is None
    with pytest.raises(ValueError):
        assess(0,0,.6)


def test_held_command_and_readback_phase():
    q=[0.]*6
    moved=[.01]*6
    previous=dict(after=q,reference=q)
    row=dict(reference=moved,post=q,after=q)
    assert classify(row,previous)=='held_previous_target'
    assert classify(dict(row,post=moved),previous)=='changed_during_app_update'
    assert classify(dict(row,post=moved,after=moved),previous)=='within_limit'
    with pytest.raises(ValueError):
        classify(dict(row,after=[math.nan]*6),previous)


@pytest.mark.parametrize("clock_received",[True,False])
def test_stale_controller_stamp_with_or_without_published_clock(clock_received):
    rows=[]
    states=[]
    for i,at in enumerate([0,0,2],1):
        target=[(at+1)*.001]*6
        rows.append(dict(frame=i,step=i,sim_s=i/120,post=target,after=target,reference=[i*.001]*6,
                         token='pick',relative=i,test=True))
        states.append(dict(state_ns=round(at*1e9/120),output=target,received_ns=100*i))
    clocks={1,2,3} if clock_received else {2,3}
    result=align(rows,states,0,clocks)
    assert not result['clean'] and result['target_errors']==1
    bad,=result['stale_or_deviant']
    assert bad['frame']==2 and bad['stale_steps']==1 and bad['previous_clock_received']==clock_received
    assert bad['kind']=='held_previous_target' and bad['next_within_limit']
    with pytest.raises(ValueError,match='incomplete'):
        align(rows,states[1:],0,clocks)
    with pytest.raises(ValueError,match='mismatch'):
        align(rows,[states[0],dict(states[1],output=[2.]*6),states[2]],0,clocks)


def test_repeated_stamp_during_static_hold_is_not_a_command_error():
    rows=[dict(frame=i,step=i,sim_s=i/120,token='prep',relative=i,test=False,
               post=[0.]*6,after=[0.]*6,reference=[0.]*6) for i in (1,2)]
    states=[dict(state_ns=0,output=[0.]*6,received_ns=i) for i in (1,2)]
    result=align(rows,states,0,{1,2})
    assert not result['clean'] and result['target_errors']==0 and len(result['stale_or_deviant'])==1
    states[1]['state_ns']=round(1e9/120)
    assert align(rows,states,0,{1,2})['clean']
