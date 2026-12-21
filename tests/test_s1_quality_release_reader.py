"""Fabricated records for the independent QA reader. No simulation or release credit."""
import copy
from pathlib import Path

import pytest

from setup import audit_s1_quality_release as qa


def trial():
    common=dict(lane='A',batch=1,first=True,wet_tick=120,tick=1260,recipe='R1')
    lots={'A000':common,'B000':dict(common,lane='B',recipe='R2')}
    sequence=[]
    for uid,data in lots.items():
        sequence.append(dict(event='grant',item_id=uid,**data))
    summary=dict(lots=copy.deepcopy(lots),receipts={},qa_slots={'1':'B000'},customer_released=[],
                 pending={},waiting={},whole_testbed_qualified=False,failed=False,last_dry_tick=90000,last_wet_tick=1599)
    dry=dict(requests={},rest={},confirmed={})
    for uid,route,begin,finish,slot in (('A000','REJECT',40020,40020,None),('B000','GOOD',60000,66000,1)):
        target='QA' if slot else 'REJECT'
        fields=dict(route=route,requested_tick=begin,destination=target,slot=slot)
        if slot:
            sequence.append(dict(event='hold_begin',tick=begin,item_id=uid,**dict(fields,slot=None)))
        sequence.append(dict(event='reserved',tick=finish,item_id=uid,**fields))
        sequence.append(dict(event='received',tick=finish+30,item_id=uid,**fields))
        summary['receipts'][uid]=dict(fields,removed_tick=finish,received_tick=finish+30)
        dry['requests'][uid]=list(range(begin,finish+1,30))
        dry['rest'][uid]=list(range(begin-36000,finish+1,30))
        dry['confirmed'][uid]=finish+30
    return dry,lots,summary,sequence,90000,100


def test_reject_precedence_and_quarantine():
    args=trial()
    receipts=qa.reconcile(*args)
    assert receipts['A000']['slot'] is None and receipts['A000']['destination']=='REJECT'
    assert receipts['B000']['slot']==1 and receipts['B000']['received_tick']==66030
    assert len(args[0]['requests']['B000'])==201


@pytest.mark.parametrize('change',[
    lambda d,l,s,e:s.update(customer_released=['B000']),
    lambda d,l,s,e:s.update(customer_deliveries=1),
    lambda d,l,s,e:s.update(qa_slots={'2':'B000'}),
    lambda d,l,s,e:s.update(qa_slots={'1':'A000'}),
    lambda d,l,s,e:s.update(qa_slots={}),
    lambda d,l,s,e:s.update(qa_slots={'1':'B000','2':'B000'}),
    lambda d,l,s,e:s.update(pending={'B000':{}}),
    lambda d,l,s,e:s.update(waiting={'B000':{}}),
    lambda d,l,s,e:s.update(failed=True),
    lambda d,l,s,e:s.update(last_wet_tick=1598),
    lambda d,l,s,e:s['receipts']['B000'].update(removed_tick=65970),
    lambda d,l,s,e:s['receipts']['B000'].update(destination='OUTBOUND'),
    lambda d,l,s,e:s['receipts']['B000'].update(received_tick=66000),
    lambda d,l,s,e:l['B000'].update(first=False),
    lambda d,l,s,e:d['requests']['B000'].pop(1),
    lambda d,l,s,e:d['requests']['B000'].pop(),
    lambda d,l,s,e:d['rest']['B000'].pop(0),
    lambda d,l,s,e:d['confirmed'].update(B000=66000),
    lambda d,l,s,e:d['confirmed'].update(B000=66060),
    lambda d,l,s,e:e[0].update(batch=2),
    lambda d,l,s,e:e[1].update(first=1),
    lambda d,l,s,e:e[1].update(item_id='A000'),
    lambda d,l,s,e:e[1].update(oracle_grade=.569),
    lambda d,l,s,e:e[4].update(slot=1),
    lambda d,l,s,e:e[5].update(slot=0),
    lambda d,l,s,e:e[6].update(slot=True),
    lambda d,l,s,e:e.pop(),
    lambda d,l,s,e:e.insert(3,dict(e[3])),
    lambda d,l,s,e:e.reverse(),
    lambda d,l,s,e:e.append(dict(event='checkpoint',tick=90000,destination='OUTBOUND')),
])
def test_invalid_lot_receipt_or_timeline(change):
    args=trial()
    change(*args[:4])
    with pytest.raises(ValueError):
        qa.reconcile(*args)


def high_tick(seq,batch=1,on=False,done=0):
    q=[0]*122
    q[0],q[2]=seq,1
    q[50],q[74]=batch,1
    q[66],q[91]=2 if on else 1,1
    q[25]=1000 if on else 0
    q[68]=done
    return dict(tick=seq,seq=seq,qw=q,ql=[seq],req=[int(on),0],dose=[q[66],1],diff=[])


def grant_stream():
    rows=[high_tick(1,on=True),high_tick(2,on=True),high_tick(3,done=1),high_tick(4,on=True,done=1),
          high_tick(5,done=2),high_tick(6,batch=2,on=True,done=2),high_tick(7,batch=2,done=3)]
    feed={i*60:(item,None) for i,item in enumerate(['A000','A000',None,'A001',None,'A002',None,None])}
    return rows,feed,1,420


def test_release_transition_and_wet_offset():
    rows=list(qa.grant_edges(*grant_stream()))
    assert rows[-1][2]=={
        'A000':dict(lane='A',batch=1,first=True,wet_tick=1,tick=60,recipe='R1'),
        'A001':dict(lane='A',batch=1,first=False,wet_tick=4,tick=240,recipe='R1'),
        'A002':dict(lane='A',batch=2,first=True,wet_tick=6,tick=360,recipe='R2')}


@pytest.mark.parametrize('change',[
    lambda r,f:r[1].update(tick=1),
    lambda r,f:r[0]['qw'].__setitem__(25,0),
    lambda r,f:r[4]['qw'].__setitem__(50,0),
    lambda r,f:r[5]['qw'].__setitem__(50,3),
    lambda r,f:r[4].update(diff=['grant']),
    lambda r,f:r.pop(),
    lambda r,f:f.update({60:('A001',None)}),
    lambda r,f:f.update({0:(None,None)}),
    lambda r,f:f.update({180:('A000',None)}),
    lambda r,f:f.update({180:('B000',None)}),
])
def test_wet_grant_denials(change):
    args=grant_stream()
    change(*args[:2])
    with pytest.raises(ValueError):
        list(qa.grant_edges(*args))


def body():
    return dict(body_path='/World/Bodies/B000',position_world_m=[-.45,5.25,.84],orientation_wxyz=[1.,0.,0.,0.],
                aabb_min_world_m=[-.53,5.19,.8],aabb_max_world_m=[-.37,5.31,.88],
                velocity=[0.]*6,handling_contact_forces_N={'OUTBOUND:GOOD_07':[0,0,10.]},
                friction_forces_N={},support_forces_N={},mechanism_contact_forces_N={})


def test_measured_terminal_weight():
    assert qa.support(body(),'B000','GOOD',11,{'body_size_m':[.16,.12,.08]})==10.


@pytest.mark.parametrize('change',[
    dict(body_path='/World/Bodies/B001'),dict(position_world_m=[-.45,6.0,.84]),
    dict(velocity=[.02,0.,0.,0.,0.,0.]),dict(handling_contact_forces_N={}),
    dict(orientation_wxyz=[0.]*4),dict(support_forces_N={'foreign':[0,0,1.]}),
    dict(handling_contact_forces_N={'OUTBOUND:GOOD_07':[0,0,8.]}),
    dict(handling_contact_forces_N={'OUTBOUND:GOOD_07':[0,0,float('nan')]})
])
def test_refuse_missing_load_identity_or_pose(change):
    with pytest.raises(ValueError):
        qa.support(dict(body(),**change),'B000','GOOD',11,{'body_size_m':[.16,.12,.08]})


def test_no_double_occupancy():
    zone='GOOD_07'
    row=dict(images={zone:dict(present=['B000'],fully_inside=['B000'],stopped=['B000'],belt_speed_m_s=0.)},
             commands={zone:0.},control={'transport':{'positioners':{zone:dict(item_id='B000',parked=True,released=False)}}})
    qa.validate_wait(row,'B000',zone)
    row['images'][zone]['present'].append('B001')
    with pytest.raises(ValueError):
        qa.validate_wait(row,'B000',zone)
    row['images'][zone]['present'].pop()
    row['images']['GOOD_06']=dict(present=['B000'])
    with pytest.raises(ValueError):
        qa.validate_wait(row,'B000',zone)


def test_lid_custody_and_geometry():
    m=dict(package=dict(body_size_m=[.16,.12,.08],lid_size_m=[.167,.127,.003],
                        lid_membrane_m=.0006,lid_skirt_width_m=.001),
           capper_plan=dict(seat_corner_margin_m=.0001,seat_z_tolerance_m=.001))
    b=body()
    retained=dict(body_id='B000',broken=False)
    lid=dict(p=[-.45,5.25,.8791],q=[1.,0.,0.,0.])
    state=dict(retainers={'LB000':retained},pairs={'B000:LB000':dict(
        body=dict(p=b['position_world_m'],q=b['orientation_wxyz']),lid=lid)},lid_states={'LB000':lid})
    assert qa.compare_lid(state,b,'B000',m,retained)==lid['p']
    lid['p'][2]+=.01
    with pytest.raises(ValueError):
        qa.compare_lid(state,b,'B000',m,retained)
    lid['p'][2]-=.01
    retained['broken']=True
    with pytest.raises(ValueError):
        qa.compare_lid(state,b,'B000',m,retained)


@pytest.mark.parametrize('data',[b'{"foo":1,"foo":3}',b'{"qty":NaN}',b'{"tick":Infinity}'])
def test_invalid_json(data):
    with pytest.raises(ValueError):
        qa.decode(data)
