"""Counterexamples to stock, marker, custody and recipe shortcuts. No simulator calls."""
import copy
import math

import pytest

from setup import analyze_s1_startup_heel as heel


def row(remaining, retained, transferred, tracer_out):
    d={}
    for key,values in (
        ('receiver',(remaining,remaining*.59*heel.K,remaining*100.)),
        ('fillA',(.035,0.,3.5)),('fillB',(.035,retained,3.5))):
        for name,value in zip(('mass','tracerMass','energy'),values):
            d[f'line[2].{key}.{name}']=value
        d[f'line[2].{key}.mechanicalExchange']=0.
    for key,values in [('toReceiver',(0.,0.,0.)),('fillA',(0.,0.,0.)),('fillB',(transferred,tracer_out,transferred*100.))]:
        for name,value in zip(('transferredMass','transferredTracer','transferredEnthalpy'),values):
            d[f'line[2].{key}.{name}']=value
    return d


def fixture():
    incoming=.59*heel.K
    return row(12.,0.,0.,0.),row(11.,.035*incoming,1.,.965*incoming),(1.,.965*incoming,100.)


def test_control_volume_requires_both_undershoots():
    first,last,package=fixture()
    result=heel.package_balance(2,'fillB',first,last,package)
    c=heel.contrast(.6,heel.stock(first,2,'receiver'),package,heel.stock(first,2,'fillB'))
    assert math.isclose(result['stock_share'],.56935)
    assert abs(result['prediction_error'])<1e-12
    assert c['margin_above_minimum_pp']<0
    assert min(c['at_target_with_same_heel'],c['at_actual_source_without_initial_water'])>.57
    assert math.isclose(c['net_minus_target_pp'],c['receiver_minus_target_pp']+c['package_minus_receiver_pp'])


@pytest.mark.parametrize('field,delta',[
    ('fillB.transferredTracer',1e-9), ('fillB.mass',.005), ('receiver.tracerMass',1e-8),
    ('receiver.energy',5.), ('fillB.mechanicalExchange',1.), ('fillA.transferredMass',.001),
    ('fillB.tracerMass',2e-8), ('fillB.transferredEnthalpy',float('nan'))])
def test_wrong_mass_marker_or_energy_cannot_pass(field,delta):
    first,last,package=fixture()
    last['line[2].'+field]+=delta
    with pytest.raises(ValueError):
        heel.package_balance(2,'fillB',first,last,package)


def test_unmeasured_priming_cannot_be_assumed():
    first,_,package=fixture()
    with pytest.raises(ValueError):
        heel.contrast(.6,heel.stock(first,2,'receiver'),package,(.035,.035*.59*heel.K,3.5))


def test_dilution_is_separate_from_qa_release():
    lot=dict(lane='B',batch=1,first=True,recipe='R2',wet_tick=29686,tick=22140)
    lots={'B000':lot}
    events=[dict(event='grant',item_id='B000',**lot)]
    summary=dict(lots=lots,customer_released=[],pending={},waiting={},failed=False,qa_slots={'1':'B000'},
        receipts={'A000':dict(route='REJECT',destination='REJECT',requested_tick=0,removed_tick=0,received_tick=30),
                  'B000':dict(route='GOOD',destination='QA',requested_tick=0,removed_tick=6000,received_tick=6030)})
    heel.check_lots(lots,events,summary)
    for invalid in ([],events*2,[dict(events[0],recipe='R1')],[dict(events[0],first=False)]):
        with pytest.raises(ValueError):
            heel.check_lots(lots,invalid,summary)
    for change in (dict(customer_released=['B000']),dict(qa_slots={}),dict(failed=True)):
        with pytest.raises(ValueError):
            heel.check_lots(lots,events,dict(summary,**change))
    altered=copy.deepcopy(summary)
    altered['receipts']['B000']['removed_tick']=0
    with pytest.raises(ValueError):
        heel.check_lots(lots,events,altered)


@pytest.mark.parametrize('change',[
    dict(packet_id='60:A'),dict(tick=120),dict(actual_receiver='A000'),dict(classification='numerical_roundoff'),
    dict(outlet_packet=[.2,1e-8,10]),dict(body_received=[.1,1e-9,10]),dict(tray_received=[0.,0.,1.])])
def test_receiver_and_accounting_must_match(change):
    amount=[.1,1e-8,10.]
    event=dict(tick=60,packet_id='60:B',classification='physical',actual_receiver='B000',
               outlet_packet=amount,body_received=amount,tray_received=[0.]*3,floor_received=[0.]*3)
    heel.check_packet(event,'B',60,amount)
    with pytest.raises(ValueError):
        heel.check_packet(dict(event,**change),'B',60,amount)


def test_signed_counter_correction_never_counts_as_product():
    amount=[-1e-12,0.,-1e-11]
    event=dict(tick=60,packet_id='60:B',classification='numerical_roundoff',actual_receiver='B000',
               outlet_packet=amount,body_received=[0.]*3,tray_received=[0.]*3,
               floor_received=[0.]*3,numerical_received=amount)
    heel.check_packet(event,'B',60,amount)
    with pytest.raises(ValueError):
        heel.check_packet(dict(event,body_received=[1e-12,0.,0.]),'B',60,amount)
    large=[-1e-4,0.,0.]
    with pytest.raises(ValueError):
        heel.check_packet(dict(event,outlet_packet=large,numerical_received=large),'B',60,large)


def test_bad_initial_charge_rejected_before_any_inference():
    start={'line[2].measuredBufferMass':1.,'line[2].measuredReceiverMass':1.,'line[2].measuredReactorMass':1.}
    with pytest.raises(ValueError,match='charge command'):
        heel.upstream(2,start,{}, {},[.6,2.,16.2,12.8],
                      dict(heel_basis='measured',assumed_downstream_share=0.))


def test_incomplete_washout_not_summarized():
    with pytest.raises(ValueError,match='dose too short'):
        heel.washout([dict(body_received=[.02,1e-8,100.],tick=60)],.59)
