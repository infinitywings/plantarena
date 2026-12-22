"""Regression tests for V2 projection and independent custody checks."""
import copy
from pathlib import Path
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'setup'))
import audit_collector_metered as reader
import run_collector_join_v2 as driver
from sim.materialflow import collector_worker_v2 as wc


def test_stroke_integration_and_rounding():
    m=driver.DrawMeter()
    history=[]
    for i in range(94):
        m.observe(.025)
        history.append(m.grams)
    assert history[:8]==[2,5,8,10,12,15,18,20]
    assert m.grams==235
    m.observe(.007421358990462)
    assert (m.grams,m.micrograms)==(236,235742136)
    m.observe(0.)
    assert m.grams==236


@pytest.mark.parametrize('reading',[None,-.01,True,float('inf'),float('nan'),.04])
def test_out_of_range_flow(reading):
    m=driver.DrawMeter()
    with pytest.raises(ValueError):
        m.observe(reading)


def test_no_unsupported_signals():
    cfg=wc.wet_plc.config(dict(n_lines=2,lines=[dict(program='R1,CIP,R2',start_s=2),
                                              dict(program='R2,CIP,R1',start_s=60)]))
    s=dict.fromkeys(wc.FIELDS,False)
    s.update(home=True,cup_g=253,draw_g=2,quiet=True,available=True,up=True,clear=True)
    data=wc.image(14,14,cfg,{},s)
    assert data[5:16]==[5,253,2,1,0,1,0,0,1,14,1]
    assert wc.image(14,14,cfg,{})==wc.prior.image(14,14,cfg,{})
    assert wc.image(14,14,cfg,{},dict(s,indexed=True,home=False))[5]==3
    for k,val in [('cup_g',True),('draw_g',-.1),('draw_g',65536),('up',1),('outlet_marker',.001)]:
        with pytest.raises(ValueError):
            wc.image(14,14,cfg,{},dict(s,**{k:val}))


@pytest.mark.parametrize('name',['live01','live02'])
def test_project_indications_on_frozen_v1_and_reject_tampering(name):
    folder=reader.BASE/name
    if not (folder/'frames.jsonl').exists():
        pytest.skip('Requires original local acquisition')
    frames=list(reader.c.lines(folder/'frames.jsonl'))
    base=list(reader.c.lines(folder/'receipts.jsonl'))
    waste=list(reader.c.lines(folder/'waste.jsonl'))
    samples=copy.deepcopy(base)
    meter=driver.DrawMeter()
    for n,row in enumerate(samples):
        row['signals'].update(cup_g=max(0,round((frames[n*12]['mass_kg']-.12)*1000)),draw_g=meter.grams)
        if n>=230:
            meter.observe(waste[n-230]['flow_kg_s'])
    x=reader.instruments(frames,samples,waste,base)
    assert x['first_permit']==(388 if name=='live01' else 325)
    assert x['extracted_micrograms']==235742136
    for key in ['cup_g','draw_g','low','home','available']:
        modified=copy.deepcopy(samples)
        modified[268]['signals'][key]=0 if modified[268]['signals'][key] else 1
        with pytest.raises(ValueError):
            reader.instruments(frames,modified,waste,base)
    modified=copy.deepcopy(waste)
    modified[11]['flow_kg_s']+=.001
    with pytest.raises(ValueError):
        reader.instruments(frames,samples,modified,base)
