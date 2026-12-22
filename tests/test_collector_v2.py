"""Offline controls against false V2 metrology, ABI drift and edited decisions."""
from itertools import islice

import pytest

from setup import audit_collector_v2 as r


@pytest.mark.parametrize('amount,want',[(0,0),(499999,0),(500000,0),(500001,1),
    (1500000,2),(2500000,2),(7500000,8),(12500000,12),(235742136,236)])
def test_gram_resolution(amount,want):
    assert r.integer_tie_even(amount)==want


@pytest.mark.parametrize('invalid',[-1,1.5,True,'0'])
def test_integer_units_only(invalid):
    with pytest.raises(ValueError):
        r.integer_tie_even(invalid)


def test_meter_integrates_before_rounding_and_includes_dry_line():
    stroke = r.increment(.025000000000000022)
    assert stroke==2_500_000
    assert [r.integer_tie_even(stroke*i) for i in range(1,6)]==[2,5,8,10,12]
    assert r.increment(.007421358990462)==742136
    assert r.integer_tie_even(stroke*94+742136)==236


@pytest.mark.parametrize('bad',[True,-.001,None,'0',float('nan'),float('inf'),.025001])
def test_flow_meter_range(bad):
    with pytest.raises(ValueError):
        r.increment(bad)


@pytest.mark.parametrize('gross,kg',[(.11999999,0),(.12,0),(.1206,1),(.140000001,20),(.375742,256)])
def test_tare(gross,kg):
    assert r.weight(gross)==kg


@pytest.mark.parametrize('gross',[0.,True,.471,float('nan')])
def test_invalid_scale(gross):
    with pytest.raises(ValueError):
        r.weight(gross)


@pytest.mark.parametrize('indexed,home,mode',[(0,0,1),(1,0,3),(0,1,5)])
def test_wire_projection(indexed,home,mode):
    before = [0]*108
    before[5:8] = [1,indexed,home]
    before[14] = r.J
    converted = r.image(before,147,109)
    assert converted==[0]*5+[mode,147,109]+before[8:]
    assert before[5:8]==[1,indexed,home]


@pytest.mark.parametrize('invalid',[[0,0,1],[1,1,1],[2,0,1],[1,0,2],[1,-1,0],[True,0,0]])
def test_invalid_position_masks(invalid):
    raw = [0]*108
    raw[5:8]=invalid
    with pytest.raises(ValueError):
        r.image(raw,0,0)


@pytest.mark.parametrize('mutation',[{'cup_g':True},{'draw_g':0.},{'high':1},{'cup_g':351},
    {'cup_g':248},{'draw_g':1},{'dose':False},{'home':True}])
def test_signal_authority_and_types(mutation):
    old = dict.fromkeys(r.v1.SIGNALS,False)
    old.update(indexed=True,up=True)
    current = dict(old,cup_g=249,draw_g=0)
    r.verify_signals(old,current,249,0)
    current.update(mutation)
    with pytest.raises(ValueError):
        r.verify_signals(old,current,249,0)


def fake(j,mg):
    return dict(frame=j*12,steps=j*12,time_s=j/10,p=[3.15,-1.02,.92],v=[0.,0.,0.],
                mass_kg=.12+mg/1e6)


def test_no_early_drain_or_late_advance():
    c = r.Meter()
    c.previous_phase=5
    c.head_at_rest=255.742
    sig=dict(home=True,indexed=False,low=False)
    q=round(.255742*r.v1.SCALE)
    def out(drain):
        return dict(phase=5,permit=0,dose=0,drain=drain)
    assert c.indications(230,fake(230,255742),q,sig,out(1))==(256,0)
    record = dict(tick=r.J+230,end_tick=r.J+231,drain=True,delta=[.0025,0.,0.],flow_kg_s=.025)
    c.observe(230,record,out(1),dict(withdrawal=record['delta']))
    assert c.indications(231,fake(231,253242),q,sig,out(0))==(253,2)
    c.ug+=2_500_000
    with pytest.raises(ValueError):
        c.indications(232,fake(232,250742),q,sig,out(0))


@pytest.mark.parametrize('mutation',[{'low':True},{'permit':1},{'mass':205000},{'head':.257}])
def test_bad_maintenance_measurements(mutation):
    c = r.Meter()
    c.previous_phase=5
    c.head_at_rest=255.742
    sig=dict(home=True,indexed=False,low=mutation.get('low',False))
    cmd=dict(drain=0,dose=0,phase=5,permit=mutation.get('permit',0))
    with pytest.raises(ValueError):
        c.indications(230,fake(230,mutation.get('mass',255742)),
                      round(mutation.get('head',.255742)*r.v1.SCALE),sig,cmd)


@pytest.mark.parametrize('bad',[{'tick':0},{'flow_kg_s':0.0},{'delta':[.002,0.,0.]},{'drain':False}])
def test_right_edge_receipts_required(bad):
    rec = dict(tick=r.J+230,end_tick=r.J+231,drain=True,delta=[.0025,0.,0.],flow_kg_s=.025)
    with pytest.raises(ValueError):
        r.Meter().observe(230,dict(rec,**bad),{'drain':1},dict(withdrawal=rec['delta']))


def test_no_duplicate_addresses():
    assert r.addresses('C AT %IW605 : UINT;')=={'IW605':'C'}
    with pytest.raises(ValueError):
        r.addresses('C AT %IW605 : UINT; D AT %IW605 : UINT;')


def test_numeric_register_keys_are_json_strings():
    stored = {'10':[3,4],'7':[7,8]}
    assert r.same_report({7:[7,8],10:[3,4]},stored)
    assert not r.same_report({7:[7,9],10:[3,4]},stored)
    with pytest.raises(ValueError):
        r.same_report({7:[7,8],'7':[7,8]},stored)


def test_v2_receipt_if_local():
    if not (r.BUILD/'build_receipt.json').is_file():
        pytest.skip('archived build not present')
    out = r.build()
    assert out['source_delta']['unchanged_locations']==1418
    assert len(out['identical_io_runtime'])==3
    with pytest.raises(ValueError):
        r.source_compare((r.v1.BUILD/'plant_gc/PlantControl.st').read_text(),
            (r.BUILD/'plant_gc/PlantControl.st').read_text().replace('C_inFlags <= 7','C_inFlags <= 8'),
            r.BLOCK.read_text())


@pytest.mark.parametrize('arm,expected',[
    ('matched','d3573ddb0c021f7fa718901615523e45afe58c24c402a7704a61d2b1c2d73106'),
    ('recovery','782f2d95992ea4ada65a11e2e95b57bf34182212da72575525907a22a988102e')])
def test_v1_measurement_reference_if_local(arm,expected):
    d = r.D/r.V1RUN[arm]
    if not (d/'frames.jsonl').is_file():
        pytest.skip('archived run not present')
    rows = list(r.records(d/'frames.jsonl'))
    log = list(r.records(d/'receipts.jsonl'))
    waste = list(r.records(d/'waste.jsonl'))
    meter = r.Meter()
    total = 0.
    for j,e in enumerate(log):
        indications = meter.indications(j,rows[j*12],round(total*r.v1.SCALE),e['signals'],e['command'])
        if j>=230:
            meter.observe(j,waste[j-230],e['command'],rows[j*12+12])
        total+=e['delta'][0]
    assert indications==(20,236)
    assert meter.summary()['measurement_trace_sha256']==expected


@pytest.mark.parametrize('k,n',[('written',5),('written',6),('written',7),('written',8),
    ('written',14),('written',90),('qw',28),('qw',30),('qw',43),('qw',91),('ql',18)])
def test_forged_register_if_local(k,n):
    source = r.D/'live01/native_line/wet_plc_trace.jsonl'
    if not source.exists():
        pytest.skip('archived trace not present')
    before = next(islice(r.records(source),0,1))
    after = dict(before)
    after[k] = before[k].copy()
    after[k][n]+=1
    with pytest.raises(ValueError):
        r.compare_image(before,after,before['written'],1)
