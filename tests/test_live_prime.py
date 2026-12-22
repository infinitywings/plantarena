"""Synthetic tamper tests and optional archived-read checks for live coupling."""
import copy

import pytest

from setup import audit_live_prime as v


def sample(step, home=False, kg=0., speed=0.):
    return dict(frame=12*step,time_s=step/10,p=list(v.BASE if home else v.COLLECT),
                v=[0.,speed,0.],mass_kg=kg+v.TARE)


@pytest.mark.parametrize('step,kg,phase,home,grant,lower',[
    (0,0,'absent',True,0,False),(18,0,'absent',False,0,False),(19,0,'absent',False,0,False),
    (20,0,'high',False,0,False),(49,0,'high',False,0,False),
    (50,0,'prime',False,1,False),(139,.2494,'prime',False,1,False),
    (140,.24954,'settle',False,0,False),(199,.2557,'settle',False,0,False),
    (200,.2557,'return',False,0,False),(229,.2557,'return',True,0,False),
    (230,.2557,'parked',True,0,True),(239,.2557,'parked',True,0,True)])
def test_phase_is_distinct_from_physical_index(step,kg,phase,home,grant,lower):
    r = v.signal(sample(step,home,kg),step,kg,140)
    assert r['phase']==phase
    assert r['present'] is not home
    assert r['parked'] is home
    assert r['request']==grant
    assert r['high']==(phase=='high')
    assert r['permit_lower'] is lower
    assert r['permit_enter'] is True and r['nozzle_up'] is True


@pytest.mark.parametrize('step,kg,home,speed',[
    (20,0,True,0.),(50,0,False,.0051),(60,.03,True,0.),(90,.3,False,0.),
    (139,.2496,False,0.),(140,.2494,False,0.),(160,.256,True,0.),(199,.256,False,.0051),
    (200,.301,False,0.),(230,.256,False,0.),(230,.256,True,.01),(239,float('nan'),True,0.)])
def test_unsafe_interlocks_rejected(step,kg,home,speed):
    with pytest.raises(ValueError):
        v.signal(sample(step,home,kg,speed),step,kg,140)


def test_temporal_and_mass_signals():
    assert v.signal(sample(19),19,-7e-26,140)['reported_kg']==0.
    with pytest.raises(ValueError,match='input range'):
        v.signal(sample(19),19,-2e-9,140)
    reading = v.signal(sample(140,kg=.24954),140,.24954,140)
    assert reading['reported_kg']==.25
    with pytest.raises(ValueError):
        v.signal(sample(139,kg=.24954),140,.24954,140)
    with pytest.raises(ValueError):
        v.signal(sample(51,kg=.30001),51,.05,140)


@pytest.mark.parametrize('field,value',[
    ('present',False),('request',True),('reported_kg',.252),('permit_lower',True),('permit_enter',False),
    ('tick',29369),('frame',612),('nozzle_up',False),('delta',[.001,0.,0.]),('phase','high')])
def test_each_record_is_bound_to_raw_wet_and_dry_fields(field,value):
    want = v.signal(sample(50),50,0.,140)
    good = dict(want,delta=[.001,1e-10,120.])
    v.receipt(good,want,good['delta'])
    with pytest.raises(ValueError):
        v.receipt({**good,field:value},want,good['delta'])


@pytest.mark.parametrize('mutation',['replay','restore','sequence','ok','ack','result','extra','request'])
def test_rpc_refuses_replay_and_unmatched_returns(mutation):
    payload = {'commands':{'A':0,'B':1}}
    good = dict(request=dict(sequence=52,operation='step',payload=payload),
                response=dict(sequence=52,ok=True,snapshot={'time':5.1},result=None))
    assert v.rpc(good,51,payload)=={'time':5.1}
    bad = copy.deepcopy(good)
    if mutation=='replay':
        bad['replayed']=True
    if mutation=='restore':
        bad['request']['payload']['restore']={}
    if mutation=='sequence':
        bad['request']['sequence']=53
    if mutation=='ok':
        bad['response']['ok']=1
    if mutation=='ack':
        bad['response']['sequence']=51
    if mutation=='result':
        bad['response']['result']={}
    if mutation=='extra':
        bad['response']['replayed']=True
    if mutation=='request':
        bad['request']['payload']['commands']['A']=1
    with pytest.raises(ValueError):
        v.rpc(bad,51,payload)


def test_open_close_and_snapshot():
    msg = dict(snapshot={'time':0.},sequence=1,result={'time':0.},ok=True)
    packet = dict(request=dict(sequence=1,operation='initialize',payload={}),response=msg)
    assert v.rpc(packet,0,{})==msg['result']
    msg['result']['time']=1.
    with pytest.raises(ValueError):
        v.rpc(packet,0,{})
    with pytest.raises(ValueError):
        v.rpc(packet,241,{})


def timing():
    stamps = [dict(frame=12*n,begin_ns=(n+50)*10**9,end_ns=(n+50)*10**9+500000000) for n in range(240)]
    native = [(n+.1,n+.4) for n in range(240)]
    return stamps,native


def test_alignment_is_diagnostic_and_no_wall_clock_rescaling():
    stamps,native = timing()
    result = v.order_windows(stamps,native)
    assert result['single_offset_feasible']
    assert result['offset_range_s']==pytest.approx([49.9,50.1])
    native[-1] = (239.5,239.7)
    bad = v.order_windows(stamps,native)
    assert not bad['single_offset_feasible']
    assert bad['incompatible_width_s']==pytest.approx(.1)
    assert not bad['strict_wall_passed'] and not bad['sensitivity_only']['feasible']


def test_quantized_interval_remains_a_strict_failure():
    stamps,native = timing()
    stamps[8]['end_ns'] = stamps[8]['begin_ns']
    native[8] = (8.,8.012)
    result = v.order_windows(stamps,native)
    assert not result['strict_wall_passed']
    assert result['sensitivity_only']['feasible']
    assert result['unresolved_scan_indices']==result['shorter_than_owner_scan_indices']==[8]
    assert result['strictly_positive_intervals']==239
    assert sum(result['all_adjacent_differences_ns'].values())==479
    assert result['raw_intervals'][8]['owner_end_s']==8.012
    assert result['raw_intervals'][8]['end_ns']==stamps[8]['end_ns']
    assert result['incompatible_width_s']==pytest.approx(.012)


def test_reversed_host_clock_or_owner_interval_always_rejected():
    s,n = timing()
    s[32]['end_ns'] = s[32]['begin_ns']-1
    with pytest.raises(ValueError,match='order'):
        v.order_windows(s,n)
    s,n = timing()
    n[32] = (31.2,31.3)
    with pytest.raises(ValueError,match='order'):
        v.order_windows(s,n)


@pytest.mark.parametrize('mutate',['gap','overlap','extra','short','wrong_length','nonfinite'])
def test_dispatch_continuity(mutate):
    s,n = timing()
    if mutate=='gap':
        s[42]['frame']+=12
    if mutate=='overlap':
        s[42]['begin_ns']=s[41]['end_ns']-1
    if mutate=='extra':
        s[42]['time_s']=42
    if mutate=='short':
        s.pop()
    if mutate=='wrong_length':
        n.pop()
    if mutate=='nonfinite':
        n[42]=(float('nan'),42.4)
    with pytest.raises(ValueError):
        v.order_windows(s,n)


def test_historical_replay_is_not_a_live_protocol():
    if not v.REFERENCE.is_dir():
        pytest.skip('historical archive unavailable')
    with pytest.raises(ValueError,match='live protocol'):
        v.frozen(v.REFERENCE)


def test_raw_snapshot_channels():
    r = {k:0. for k in v.wet.SPEC['read_channels']}
    for k in (1,2):
        r[f'line[{k}].receiver.mass']=1.
        r[f'line[{k}].productDensity']=997.
    lane = dict(bufferMass=1.,hoseMass=0.,cupMass=0.,storedMass=0.,storedTracer=0.,storedEnergy=0.,
                valvePosition=0.,nozzleFlow=0.,nozzleFraction=0.,nozzleEnthalpy=0.,nozzleDensity=997.,
                outletMass=0.,outletEnergy=0.,outletTracer=0.,inletMass=0.,inletTracer=0.,inletEnergy=0.,
                mechanicalExchange=0.)
    msg = dict(A=dict(lane,storedMass=2.),B=dict(lane),time=0.,native_time_s=0.,dt=.1,
               solver_events=0,root_counts=[])
    v.snapshot(msg,r,0,0.)
    for k in ('A','B'):
        for attr in lane:
            forged = copy.deepcopy(msg)
            forged[k][attr]+=.1
            with pytest.raises(ValueError):
                v.snapshot(forged,r,0,0.)
    msg['time']+=.1
    with pytest.raises(ValueError):
        v.snapshot(msg,r,0,0.)


def test_if_present_live_clocks_and_replay_control():
    folder = v.BASE_DIR/'live01'
    if not (folder/'result.json').exists() or not (folder/'frames.jsonl').exists():
        pytest.skip('live record unavailable')
    raw = list(v.lines(folder/'frames.jsonl'))
    clean,clock = v.clock.clocks(raw,v.read(folder/'clock.json'))
    assert clock['clock_consistent']
    assert len(clean)==2881
    raw[12]['pre_s'] = []
    with pytest.raises(ValueError):
        v.clock.clocks(raw,v.read(folder/'clock.json'))
