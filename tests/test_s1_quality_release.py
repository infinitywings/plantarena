from types import SimpleNamespace
from pathlib import Path
import json
import pytest

from sim.materialflow.quality_release import Segregation,checked_config

ROOT=Path(__file__).resolve().parents[1]
CFG=json.loads((ROOT/'configs/design/s1_quality_release_v1.json').read_bytes())
LINES=json.loads((ROOT/'configs/design/robot_packaging_native_line_hfix_s1_v4.json').read_bytes())['native_line']


def gate(slots=4):
    events=[]
    return Segregation(checked_config(dict(CFG,slot_count=slots),LINES),900,events.append),events


def grant(q,scan,a=None,b=None,batch=1):
    q.grant(60*scan,dict(wet_tick=899+scan,A=dict(batch=batch,granted=a is not None),
                         B=dict(batch=batch,granted=b is not None)),dict(A=a,B=b))


def request(uid='B000',route='GOOD',tick=36030):
    return dict(item_id=uid,requested_tick=tick,rest_start_tick=tick-36000,route=route,zone=route+'_07')


def images(*req):
    def at(uid):
        return SimpleNamespace(present=(uid,),stopped=(uid,),fully_inside=(uid,))
    return {v['zone']:at(v['item_id']) for v in req}


def idle(q):
    for t in range(30,36030,30):
        assert not q.collect(t,[],{},0)


def test_first_granted_after_wait_and_changeover():
    q,events=gate()
    grant(q,1,'A000','B000')
    grant(q,2,'A000','B000')
    grant(q,3)
    grant(q,4,'A001','B001')
    grant(q,5)
    q.grant(360,dict(wet_tick=905,A=dict(batch=1,granted=False),B=dict(batch=1,granted=False)),dict(A='A002',B='B002'))
    grant(q,7,'A002','B002',2)
    assert [r['item_id'] for r in events if r['first']]==['A000','B000','A002','B002']
    assert q.lots['A002']['recipe']=='R2' and q.lots['B002']['recipe']=='R1'
    assert not q.summary()['customer_released']


def test_mixed_hold_and_confirmation():
    q,events=gate()
    grant(q,1,'A000','B000')
    idle(q)
    a,b=request('A000','REJECT'),request()
    permitted=q.collect(36030,[a,b],images(a,b),0)
    assert set(permitted)=={'A000'} and not q.receipts
    for tick in range(36060,42030,30):
        assert not q.collect(tick,[b],images(b),1)
    assert q.receipts['A000']['destination']=='REJECT' and not q.slots
    assert q.collect(42030,[b],images(b),1)['B000']['slot']==1
    assert 'B000' not in q.receipts
    q.collect(42060,[],{},2)
    assert q.receipts['B000']==dict(route='GOOD',destination='QA',requested_tick=36030,
                                      removed_tick=42030,received_tick=42060,slot=1)
    assert q.slots=={'1':'B000'} and not q.pending and not q.waiting
    assert [e['event'] for e in events].count('received')==2


def test_no_slot_means_no_removal():
    q,_=gate(0)
    grant(q,1,b='B000')
    idle(q)
    b=request()
    for tick in range(36030,45000,30):
        assert not q.collect(tick,[b],images(b),0)
    assert not q.slots and not q.receipts and set(q.waiting)=={'B000'}


@pytest.mark.parametrize('bad', ['gap','no_grant','unseated','changed_request','disappeared','duplicate','count'])
def test_cannot_acquire_by_inconsistent_records(bad):
    q,_=gate()
    grant(q,1,b='B000')
    idle(q)
    b=request()
    q.collect(36030,[b],images(b),0)
    req=[b];t=36060;cnt=0
    if bad=='gap':t+=30
    if bad=='no_grant':req.append(request('A000','REJECT',t))
    if bad=='changed_request':req=[dict(b,requested_tick=t)]
    if bad=='disappeared':req=[]
    if bad=='duplicate':req=[b,b]
    if bad=='count':cnt=1
    image=images(*req)
    if bad=='unseated':image['GOOD_07'].stopped=()
    with pytest.raises(ValueError):
        q.collect(t,req,image,cnt)
    assert q.failed and not q.receipts
    with pytest.raises(ValueError,match='latched'):
        q.collect(t,[b],images(b),0)


@pytest.mark.parametrize('bad', ['identity','batch','gap','duplicate','tamper','missing','oracle'])
def test_grant_rejections(bad):
    q,_=gate()
    grant(q,1,'A000')
    with pytest.raises(ValueError):
        if bad=='identity':grant(q,2,'A001')
        elif bad=='batch':grant(q,2,'A000',batch=2)
        elif bad=='gap':grant(q,3,'A001')
        elif bad=='duplicate':
            grant(q,2)
            grant(q,3,'A000')
        elif bad=='tamper':grant(q,2,'B000')
        else:
            extra={'tracer':1.2e-6} if bad=='oracle' else {}
            q.grant(120,dict(wet_tick=901,A=dict(batch=1,granted=True,**extra),B=dict(batch=1,granted=False)),
                    dict(A='A000' if extra else None,B=None))
    assert q.failed


def test_no_receipt_while_present():
    q,_=gate()
    grant(q,1,'A000')
    idle(q)
    a=request('A000','REJECT')
    q.collect(36030,[a],images(a),0)
    with pytest.raises(ValueError,match='absence'):
        q.collect(36060,[],images(a),1)
    assert not q.receipts


def test_after_first_remains_uncertified():
    q,_=gate()
    grant(q,1,'A000')
    grant(q,2)
    grant(q,3,'A001')
    idle(q)
    a=request('A001')
    assert q.collect(36030,[a],images(a),0)['A001']['destination']=='OUTBOUND'
    q.collect(36060,[],{},1)
    assert not q.summary()['customer_released']


def test_capacity_bound():
    with pytest.raises(ValueError):
        gate(5)
    with pytest.raises(ValueError):
        checked_config(dict(CFG,recipes={'A':['R2','R1'],'B':['R1','R2']}),LINES)
