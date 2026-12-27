"""Negative controls for high-resolution inter-process timing and physical equality."""
from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import audit_live_prime_hr as hr


def sample():
    names = ['initialize']+['step']*240+['close']
    rpc = [dict(sequence=i+1,operation=op,begin_ns=(1+i*10)*1000000,end_ns=(8+i*10)*1000000)
           for i,op in enumerate(names)]
    spans = [(i*.010+.002,i*.010+.006) for i in range(240)]
    return rpc,spans


def test_one_offset():
    calls,spans = sample()
    result = hr.timing(calls,3.,spans)
    assert result['strict_wall_passed'] and result['positive_steps']==240
    assert result['minimum_step_s']==pytest.approx(.007)
    assert result['common_offset_range_s']==pytest.approx([.009,.012])


def test_no_time_warp():
    calls,spans = sample()
    spans = [(a*1.01,b*1.01) for a,b in spans]
    r = hr.timing(calls,3.,spans)
    assert not r['strict_wall_passed'] and r['incompatible_width_s']>0.
    assert r['positive_steps']==240


@pytest.mark.parametrize('field,value',[
    ('begin_ns',11000000),('begin_ns',28000000),('begin_ns',True),('end_ns',21000000),
    ('sequence',True),('sequence',1),('operation','close'),('operation','replay'),('extra',5)])
def test_changed_calls(field,value):
    calls,spans = sample()
    calls[2][field]=value
    with pytest.raises(ValueError):
        hr.timing(calls,3.,spans)


def test_missing_or_extra():
    calls,spans = sample()
    with pytest.raises(ValueError):
        hr.timing(calls[:-1],3.,spans)
    with pytest.raises(ValueError):
        hr.timing(calls+[calls[-1]],3.,spans)
    with pytest.raises(ValueError):
        hr.timing(calls,2.,spans)
    with pytest.raises(ValueError):
        hr.timing(calls,3.,spans[1:])


def test_owner_duration_exceeds_host():
    calls,spans = sample()
    spans[4]=(.0401,.0499)
    report = hr.timing(calls,3.,spans)
    assert report['shorter_than_owner']==[4]
    assert not report['strict_wall_passed']


def test_preserved_negative():
    folder=ROOT/'docs/evidence/plantarena-diagnostic-20261221/live_review'
    report=hr.read(folder/'review02.json')
    assert hr.digest(folder/'review02.json')==hr.REPORT
    assert report['physics_and_simulation_clock_passed'] and not report['strict_wall_passed']
    assert report['owner']['windows']['strictly_positive_intervals']==228
    assert not report['passed']
    assert not hr.read(folder/'review01.json')['verified']
