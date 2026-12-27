"""Synthetic controls for collector clock, signal authority, and meter boundaries."""
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
sys.path.insert(0,str(ROOT))
import audit_collector_custody as audit
import run_collector_join as driver
import build_collector_source as generator
from sim.materialflow import collector_worker as worker


def budget():
    operations=['initialize']+['step']*420+['close']
    calls=[dict(sequence=i+1,operation=op,begin_ns=(i+1)*10**7,end_ns=(i+1)*10**7+8000000)
           for i,op in enumerate(operations)]
    return calls,[(i*.01+.001,i*.01+.005) for i in range(420)]


def test_constant_offset_required():
    rpc,steps=budget()
    assert audit.dispatch(rpc,steps)['strict_pass']
    first=audit.dispatch(rpc,[(a*1.002,b*1.002) for a,b in steps])
    assert not first['strict_pass'] and first['signed_offset_slack_s']<0
    steps[7]=(.07001,.07991)
    assert audit.dispatch(rpc,steps)['short_intervals']==[7]


@pytest.mark.parametrize('edit',[dict(begin_ns=0),dict(sequence=True),dict(operation='close'),
                                 dict(extra_channel=0),dict(end_ns=30000000),dict(begin_ns=27000000)])
def test_reject_spurious_rpc(edit):
    rpc,steps=budget()
    rpc[2].update(edit)
    with pytest.raises(ValueError):
        audit.dispatch(rpc,steps)


def test_off_clock():
    rpc,steps=budget()
    with pytest.raises(ValueError):
        audit.dispatch(rpc[:420],steps)
    with pytest.raises(ValueError):
        audit.dispatch(rpc,steps[:-1])
    steps[14]=steps[13]
    with pytest.raises(ValueError):
        audit.dispatch(rpc,steps)


def test_image_abi():
    base=worker.wet_plc.config(dict(n_lines=2,lines=[dict(program='R1,CIP,R2',start_s=2),
                                                      dict(program='R2,CIP,R1',start_s=60)]))
    normal=worker.image(27,401,base,{})
    assert normal==worker.wet_plc.input_image(27,401,base,{}) and normal[5:16]==[0]*11
    grants=dict(zip(worker.FIELDS,[True,False,True,False,True,False,False,True,True]))
    active=worker.image(27,401,base,{},grants)
    assert active[5:16]==[1,1,0,1,0,1,0,0,1,27,1]
    assert active[:5]==normal[:5] and active[16:]==normal[16:]
    for image in [{},dict(grants,extra=True),dict(grants,high=0),dict(grants,grade=.6)]:
        with pytest.raises(ValueError):
            worker.image(27,401,base,{},image)


def test_driver_path_only_after_authority():
    study=driver.read(driver.CONFIG)
    cfg=driver.read(ROOT/study['geometry'])
    obj=driver.Cycle(None,cfg,study['arms']['recovery'])
    assert obj.target(0)==0.
    with pytest.raises(ValueError):
        obj.target(1)
    obj.move=1
    assert obj.target(216)==obj.target(2400)==pytest.approx(.27)
    obj.move=2
    with pytest.raises(ValueError):
        obj.target(2401)
    obj.return_frame=2400
    assert obj.target(2712)==obj.target(5040)==0.


def test_reject_bad_dock_during_withdrawal():
    study=driver.read(driver.CONFIG)
    cfg=driver.read(ROOT/study['geometry'])
    cycle=driver.Cycle(None,cfg,study['arms']['recovery'])
    cycle.draw=(29548,True,False,True)
    with pytest.raises(ValueError,match='Lost docking'):
        cycle.observe(2761,[3.15,-.75,.92],[0.,0.,0.],[.255,0.,0.],None)


def test_unknown_or_repeated_source_anchor():
    fb=generator.SOURCE.read_text(encoding='utf8')
    for sample in ['', 'PROGRAM PlantControl\nVAR\n'*2]:
        with pytest.raises(ValueError,match='anchor'):
            generator.generate(sample,fb)
    if (generator.BASE/'PlantControl.st').exists():
        original=(generator.BASE/'PlantControl.st').read_text()
        modified=generator.generate(original,fb)
        assert modified.count(fb.rstrip())==1 and modified.count('W_GB2(Request := C_Fill,')==1
        assert generator.hashlib.sha256(modified.encode()).hexdigest()==worker.PROGRAM
        with pytest.raises(ValueError):
            generator.generate(modified,fb)


def test_missing_sensor_and_midpoint_loss_refused():
    study=driver.read(driver.CONFIG)
    cfg=driver.read(ROOT/study['geometry'])
    obj=driver.Cycle(None,cfg,study['arms']['matched'])
    obj.pending=(29368,[.002,1e-12,20.],995)
    for pos,velocity in [([3.15,-1.02,.92],[0.,0.,0.]),([3.15,-.75,.92],[0.,.2,0.])]:
        with pytest.raises(ValueError,match='Lost recipient'):
            obj.observe(601,pos,velocity,[0.,0.,0.],None)
    with pytest.raises(ValueError,match='Incomplete'):
        obj.sample(0,[3.15,-1.02,.92],[0.,0.,0.],True,0.,[0,0,0],None)
