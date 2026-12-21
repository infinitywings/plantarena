"""Guard cannot credit duplicate states, stalled clocks or unverifiable commands."""
import json
import math
import pytest
from sim.materialflow.controller_clock import ClockBarrier, RejectedStep, check_observation

NAMES=[f'joint_{i}' for i in range(6)]
ZERO=[0.]*6


def ns(step):
    return round(step*1e9/120)


def msg(step):
    return dict(joints=NAMES,received_ns=1,reference=ZERO,output=ZERO,state_ns=ns(step))


def step(i):
    return dict(frame=i,step=120+i,sim_s=(120+i)/120,post=ZERO,after=ZERO,before=ZERO,reference=ZERO,q=ZERO)


def append(folder,*records):
    with (folder/'observer.jsonl').open('a',encoding='utf-8') as f:
        for v in records:
            f.write(json.dumps(v)+'\n')


def ready(folder):
    append(folder,dict(ready=True),dict(clock_ns=ns(119)),msg(118),msg(119),dict(clock_ns=ns(120)))
    return ClockBarrier(folder,120,NAMES,ZERO,timeout_s=.02)


def test_live_guard_accepts_both_topic_orders(tmp_path):
    barrier=ready(tmp_path)
    try:
        append(tmp_path,dict(clock_ns=ns(121)),msg(120))
        barrier.credit(step(1),lambda:(121,121/120))
        append(tmp_path,msg(121),dict(clock_ns=ns(122)))
        barrier.credit(step(2),lambda:(122,122/120))
        assert barrier.credited==2
    finally:
        barrier.close()
    lines=[json.loads(line) for line in (tmp_path/'guard.jsonl').read_bytes().splitlines()]
    assert [r['frame'] for r in lines]==[1,2]
    assert lines[-1]['offset']==(tmp_path/'observer.jsonl').stat().st_size


@pytest.mark.parametrize('records,why',[
    ([msg(120)],'timeout: clock'),
    ([dict(clock_ns=ns(121))],'timeout: controller'),
    ([dict(clock_ns=ns(120)),msg(120)],'clock off grid'),
    ([dict(clock_ns=ns(121)),msg(119)],'controller stamp'),
    ([dict(clock_ns=ns(121)),msg(121)],'controller stamp'),
    ([dict(clock_ns=ns(121)),msg(120),msg(120)],'duplicate controller'),
    ([msg(120),dict(clock_ns=ns(121)),dict(clock_ns=ns(121))],'duplicate clock'),
    ([dict(msg(120),output=[.001]*6),dict(clock_ns=ns(121))],'interface mismatch'),
    ([dict(msg(120),joints=NAMES[::-1]),dict(clock_ns=ns(121))],'joint order'),
])
def test_refusal_stays_latched(tmp_path,records,why):
    barrier=ready(tmp_path)
    try:
        append(tmp_path,*records)
        with pytest.raises(RejectedStep,match=why):
            barrier.credit(step(1),lambda:(121,121/120))
        append(tmp_path,msg(120),dict(clock_ns=ns(121)))
        with pytest.raises(RejectedStep,match='latched'):
            barrier.credit(step(1),lambda:(121,121/120))
        assert barrier.credited==0
        assert json.loads((tmp_path/'rejected_step.json').read_bytes())['sample']==step(1)
    finally:
        barrier.close()


def test_clock_advanced_while_waiting(tmp_path):
    barrier=ready(tmp_path)
    try:
        append(tmp_path,msg(120),dict(clock_ns=ns(121)))
        with pytest.raises(RejectedStep,match='advanced'):
            barrier.credit(step(1),lambda:(122,122/120))
    finally:
        barrier.close()


@pytest.mark.parametrize('field', ['q','before','post','after','reference'])
def test_rejects_nonfinite(field):
    row=step(1)
    row[field]=[math.nan]*6
    with pytest.raises(RejectedStep):
        check_observation(row,msg(120),ns(121),NAMES,120,1,ZERO)


def test_underlying_joint_target_is_not_measured_joint_position():
    row=step(1)
    row['q']=[.001]*6
    assert not any(check_observation(row,msg(120),ns(121),NAMES,120,1,ZERO).values())
    row['reference']=[.001]*6
    with pytest.raises(RejectedStep,match='target mismatch'):
        check_observation(row,msg(120),ns(121),NAMES,120,1,ZERO)
