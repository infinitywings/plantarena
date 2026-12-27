"""Independent controls for the interrupted loaded transfer. No simulated input."""
import json
import pytest

from setup import audit_s1_loaded_refusal as reader


def observation(frame=151):
    return dict(frame=frame,step=frame+382,sim_s=(frame+382)/120,skipped_app_update=True,
                token=reader.TOKEN,relative=reader.INDEX)


def write(path, data):
    path.write_text(json.dumps(data),encoding='utf-8')


def test_exactly_one_noncredited_frame(tmp_path):
    sample=observation()
    write(tmp_path/'failure.json',{'message':"RejectedStep('evidence timeout: clock')"})
    write(tmp_path/'exit.json',{'exit_code':1})
    rejection=dict(reason='evidence timeout: clock',sample=sample,frame=151,verified_prefix=150,
                   admission=False,waited_ns=2_000_001_000)
    write(tmp_path/'rejected_step.json',rejection)
    assert reader.refused(tmp_path)==rejection
    for mutation in [dict(verified_prefix=149),dict(admission=True),dict(waited_ns=0),
                     dict(sample=dict(sample,relative=121)),dict(sample=dict(sample,token='HOME:startup'))]:
        write(tmp_path/'rejected_step.json',dict(rejection,**mutation))
        with pytest.raises(ValueError):
            reader.refused(tmp_path)
    write(tmp_path/'rejected_step.json',rejection)
    write(tmp_path/'result.json',dict(passed=True))
    assert not reader.audit(tmp_path)['passed']


def test_no_extra_motion():
    final=observation()
    prior=dict(observation(150),skipped_app_update=False)
    guard=dict(prior,wait_ns=1234)
    reader.check_terminal(prior,150,151,guard)
    reader.check_terminal(final,151,151,None)
    for args in [(final,151,151,guard),(observation(152),152,151,None),(prior,150,151,None),
                 (dict(prior,skipped_app_update=True),150,151,guard)]:
        with pytest.raises(ValueError):
            reader.check_terminal(*args)


def test_stamps_and_observer_end(tmp_path):
    path=tmp_path/'observer.jsonl'
    bootstrap=[dict(ready=True),dict(clock_ns=0,received_ns=10)]
    rows=bootstrap+[dict(state_ns=0,received_ns=11),dict(clock_ns=8333333,received_ns=12),
                   dict(state_ns=8333333,received_ns=13)]
    def inspect(data):
        path.write_bytes(b''.join(json.dumps(x).encode()+b'\n' for x in data))
        return reader.raw_observations(tmp_path,0,2,dict(observer_offset=path.stat().st_size))
    states,clocks=inspect(rows)
    assert len(states)==2 and len(clocks)==1
    for edited in (rows[:-1],rows+[dict(clock_ns=16666666,received_ns=14)],
                   rows[:-1]+[dict(state_ns=0,received_ns=15)],rows+[rows[-1]]):
        with pytest.raises(ValueError):
            inspect(edited)


@pytest.mark.parametrize('change',[dict(lift=.005),dict(locked=False),dict(closed=False),dict(outside=.1),
                                   dict(both=False),dict(reaction=7.4),dict(foot=7.99),dict(source=1.)])
def test_physical_load_is_not_implied_by_guard(change):
    tail=[dict(lift=.014,locked=True,closed=True,outside=0.,both=True,foot=9.9,ledge=9.8,
               reaction=10.,source=0.) for _ in range(6)]
    limits=dict(block_frames=6,ledge_vertical_impulse_share_min=.8,ledge_block_mean_weight_fraction_min=.8)
    assert reader.load_path(tail,limits,10.)['final_lift_m']==.014
    with pytest.raises(ValueError):
        reader.load_path(tail[1:],limits,10.)
    tail[-1].update(change)
    with pytest.raises(ValueError):
        reader.load_path(tail,limits,10.)
