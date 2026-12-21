"""Differentiate frozen render clock repeats from controller or physics steps."""
import json
import pytest
from sim.materialflow.controller_clock import RejectedStep
from sim.materialflow.coupled_clock import CameraBarrier

Q=[0.]*6
J=[f'j{i}' for i in range(6)]


def clock(k):
    return dict(clock_ns=round(k*1e9/120),received_ns=1)


def state(k):
    return dict(state_ns=round(k*1e9/120),received_ns=1,joints=J,reference=Q,output=Q)


def sample(k):
    return dict(step=120+k,sim_s=(120+k)/120,frame=k,before=Q,post=Q,after=Q,reference=Q,q=Q)


def append(folder,values):
    with (folder/'observer.jsonl').open('a') as stream:
        for value in values:
            stream.write(json.dumps(value)+'\n')


@pytest.mark.parametrize('render,messages,allowed',[
    (True,[clock(121)]*7+[state(121),clock(122)],True),
    (True,[state(121),clock(121),clock(122)],True),
    (True,[clock(122),state(121)],True),
    (False,[clock(121),state(121),clock(122)],False),
    (True,[clock(121),clock(121),clock(122)],False),
    (True,[clock(120),state(121),clock(122)],False),
    (True,[clock(121),state(120),clock(122)],False),
    (True,[clock(121),state(121),state(121),clock(122)],False),
    (True,[clock(121),state(121)],False),
])
def test_camera_repeats(tmp_path,render,messages,allowed):
    append(tmp_path,[clock(120),state(119)])
    b=CameraBarrier(tmp_path,120,J,Q,.05)
    try:
        append(tmp_path,[clock(121),state(120)])
        b.credit(sample(1),lambda:(121,121/120))
        if render:
            b.captured=121
        append(tmp_path,messages)
        if not allowed:
            with pytest.raises(RejectedStep):
                b.credit(sample(2),lambda:(122,122/120))
            assert b.credited==1 and b.failed
        else:
            b.credit(sample(2),lambda:(122,122/120))
            assert b.offset==(tmp_path/'observer.jsonl').stat().st_size
            assert b.repeated==[121]*(len(messages)-2)
            assert not b.failed and b.credited==2
    finally:
        b.close()
