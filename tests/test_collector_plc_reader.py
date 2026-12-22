"""Independent offline controls for the S1 collector PLC reader."""
import copy

import pytest

from setup import audit_collector_plc as c


def frame(j,kg,at=None):
    y = (-.750 if 18<=j<202 else -1.020) if at is None else at
    return dict(frame=j*12,steps=j*12,time_s=j/10,p=[3.15,y,.92],v=[0.,0.,0.],mass_kg=.120+kg)


def synthetic(arm):
    observer = c.Collector(arm)
    lines = []
    for j in range(420):
        if j<51:
            meter = 0.
        elif j<140:
            meter = (j-50)*.00277
        elif j==140:
            meter = .24954
        elif j<158:
            meter = .24954+.0062*(j-140)/18
        else:
            meter = .25574
        drive = list(range(230,325)) if arm=='matched' else (
            list(range(233,245))+list(range(295,300))+list(range(310,388)))
        moved = .0025*sum(i<j for i in drive)
        kg = max(.020,meter-moved) if j>=230 else meter
        out = observer.step(j,frame(j,kg),round(meter*c.SCALE),not 51<=j<163)
        lines.append(out)
    return observer,lines


@pytest.mark.parametrize('arm,permit,draw,exchanged',
                         [('matched',325,230,None),('recovery',388,233,295)])
def test_early_late_permit_and_retained_custody(arm,permit,draw,exchanged):
    state,images = synthetic(arm)
    summary = state.report()
    assert summary['permit_scan']==permit
    assert summary['first_pump_scan']==draw
    assert summary['sealed_exchange_scan']==exchanged
    assert summary['late_permission'] is (arm=='recovery')
    assert summary['pump_on_scans']==95
    assert summary['remaining_line_kg']==pytest.approx(.01)
    assert summary['remaining_cup_kg']==pytest.approx(.02)
    assert images[18][0]['indexed'] and images[18][1]['blocked']==1
    assert images[20][0]['high'] and images[20][1]['blocked']==3
    assert all(q['dose']==int(50<=j<140) for j,(_,q,_) in enumerate(images))
    assert images[140][1]['dose']==0 and images[140][2]==4
    assert images[162][2]==4 and images[163][2]==1
    assert images[163][1]['destination']==1 and images[199][1]['destination']==1
    assert images[200][1]['destination']==0 and images[200][1]['cup_doses']==1
    assert all(q['permit']==int(j>=permit) for j,(_,q,_) in enumerate(images))


def test_pump_and_receiver_blockage_are_distinct():
    _,xs = synthetic('recovery')
    assert all(not xs[i][0]['home'] and xs[i][1]['phase']==4 for i in range(230,233))
    assert all(xs[i][1]['blocked']==6 and xs[i][1]['drain']==0 for i in range(245,295))
    assert xs[295][1]['drain']==1 and xs[295][0]['available']
    assert all(xs[i][1]['blocked']==5 and xs[i][1]['drain']==0 for i in range(300,310))
    assert xs[310][1]['drain']==1 and xs[310][1]['permit']==0
    assert xs[388][1]['drain']==0 and xs[388][1]['permit']==1


def test_measured_position_and_speed_gate_signals():
    f = frame(23,.08)
    assert c.position(f,23)[:2]==(True,False)
    f['v'][2]=.006
    assert c.position(f,23)[:2]==(False,False)
    f['v'][2]=0.
    f['p'][0]+=.003
    assert c.position(f,23)[:2]==(False,False)
    f['p'][0]=float('nan')
    with pytest.raises(ValueError):
        c.position(f,23)


@pytest.mark.parametrize('bad',['age','preload','invalid_head','wrong_dock','reversed','load_disagreement'])
def test_physical_prerequisites(bad):
    model = c.Collector('recovery')
    row = frame(0,0.)
    if bad=='age':
        row['frame']=3
    elif bad=='preload':
        row['mass_kg']+=.025
    elif bad=='wrong_dock':
        row['p'][1]=-.750
    elif bad=='load_disagreement':
        row['mass_kg']+=.001
    if bad=='reversed':
        model.step(0,row,0,True)
        model.step(1,frame(1,.003),round(.003*c.SCALE),True)
        with pytest.raises(ValueError):
            model.step(2,frame(2,.002),round(.002*c.SCALE),True)
    else:
        with pytest.raises(ValueError):
            model.step(0,row,0,bad!='invalid_head')


def test_public_word_order_and_fixed_point_sign():
    a = c.submitted(29368,[-.125]+[0.]*19,[0]*11)
    assert len(a)==108 and a[:5]==[29368,2,0,561,306]
    assert a[16:28]==[0,0,0,29368,0,512,0,0,0,15360,0,0]
    assert a[28:32]==[65535,65504,0,0]
    b = dict.fromkeys(c.SIGNALS,False)
    b.update(indexed=True,up=True,available=True,low=True,quiet=True,clear=True)
    assert c.signal_regs(b,29368)==[1,1,0,1,0,1,1,0,1,29368,1]
    with pytest.raises(ValueError):
        c.submitted(29368,[0.]*19,[0]*11)
    with pytest.raises(ValueError):
        c.submitted(29368,[0.]*20,[1]*11)


@pytest.mark.parametrize('bad',[-1,65536,True,1.,float('inf')])
def test_word_type_or_bounds(bad):
    with pytest.raises(ValueError):
        c.validate_words([0]*107+[bad],108,16)


@pytest.mark.parametrize('idx',range(28))
def test_independent_slot_mapping_and_stale_payload(idx):
    qw = [0]*122
    for k,i in enumerate(c.OUTPUTS):
        qw[i]=k+10
    rows = [(k+10)/1000 for k in range(28)]
    c.applied(qw,rows,c.J)
    rows[idx]+=.01
    with pytest.raises(ValueError,match='applied payload'):
        c.applied(qw,rows,c.J)


def test_unknown_packages_or_external_authority_refused():
    sig = dict.fromkeys(c.SIGNALS,False)
    cmd = dict.fromkeys(c.KEYS,0)
    grant = c.expected_grant(c.J,1)
    path = c.D/'live01'
    msg = dict(request=dict(operation='step',sequence=2,payload=dict(frame=0,signals=sig)),
               response=dict(sequence=2,ok=True,snapshot={},result=dict(collector=cmd,grant=grant)))
    assert c.verify_rpc(msg,1,path,sig,dict(collector=cmd,grant=grant))=={}
    bad = copy.deepcopy(msg)
    bad['request']['payload']['commands']={'B':1}
    with pytest.raises(ValueError):
        c.verify_rpc(bad,1,path,sig,msg['response']['result'])
    with pytest.raises(ValueError):
        c.verify_rpc(dict(msg,replayed=True),1,path,sig,msg['response']['result'])
    bad = copy.deepcopy(msg)
    bad['response']['result']['grant']['B']['granted']=True
    with pytest.raises(ValueError):
        c.verify_rpc(bad,1,path,sig,msg['response']['result'])


@pytest.mark.parametrize('k',[0,1,12,15,25,26,27,28,29,30,31,41,42,43,44,45,46,47,91,93,112,119])
def test_forged_output_and_unmapped_heads(k):
    q0 = dict(qw=[0]*122,ql=[0]*21)
    qw,ql = [0]*122,[0]*21
    qw[0],qw[47],ql[0],qw[91]=c.J,c.J,c.J,1
    cmd = c.command(qw)
    c.validate_collector_image(qw,ql,q0,cmd,1,None,0,0)
    qw[k]+=1
    with pytest.raises(ValueError,match='IEC output'):
        c.validate_collector_image(qw,ql,q0,cmd,1,None,0,0)


@pytest.mark.parametrize('idx',[0,11,12,17,18,19,20])
def test_wrong_head_total_or_timestamp(idx):
    q0 = dict(qw=[0]*122,ql=[0]*21)
    qw,ql = [0]*122,[0]*21
    qw[0],qw[47],ql[0],qw[91],qw[93]=c.J+163,c.J+163,c.J+163,1,1
    ql[17],ql[18]=c.J+50,281191384472
    cmd = c.command(qw)
    c.validate_collector_image(qw,ql,q0,cmd,1,(163,281191384472),0,0)
    ql[idx]+=1
    with pytest.raises(ValueError,match='IEC output'):
        c.validate_collector_image(qw,ql,q0,cmd,1,(163,281191384472),0,0)


def test_duplicate_evidence_refused():
    with pytest.raises(ValueError):
        c.decode('{"dose":1,"dose":0}')


def test_exact_half_open_intervals():
    assert c.ranges([3,4,5,7,8,11])==[[3,6],[7,9],[11,12]]
    assert c.ranges([])==[]


@pytest.mark.parametrize('field,index,permitted',[
    ('written',7,True),('written',10,True),('written',11,True),('written',12,True),
    ('written',14,False),('written',34,False),('qw',30,True),('qw',15,True),('qw',45,True),
    ('qw',29,True),('qw',28,False),('qw',42,False),('qw',43,False),('ql',18,False)])
def test_pair_refuses_other_changes(field,index,permitted):
    x = dict(written=[0]*108,qw=[0]*122,ql=[0]*21)
    y = copy.deepcopy(x)
    y[field][index] = 1
    if permitted:
        assert c.changed_words(x,y)==(([index],[]) if field=='written' else ([],[index]))
    else:
        with pytest.raises(ValueError):
            c.changed_words(x,y)


def test_recorded_probe_and_iec_build_if_available():
    if not (c.D/'probe01/probe.jsonl').exists():
        pytest.skip('local runtime acquisition unavailable')
    assert c.probe()['clock_latched']==25
    out = c.build_check()
    assert out['unchanged']==20
    assert out['iec']['original_lines_unchanged']==4919
    assert len(out['iec']['new_locations'])==22
    old = (c.OLD/'plant_gc/PlantControl.st').read_text()
    new = (c.BUILD/'plant_gc/PlantControl.st').read_text()
    block = (c.ROOT/'plc/collector/StartupCollector.st').read_text()
    with pytest.raises(ValueError):
        c.compare_st(old,new.replace('W_GB2(Request := C_Fill,','W_GB2(Request := TRUE,'),block)
