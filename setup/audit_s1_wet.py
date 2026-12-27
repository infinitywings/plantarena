"""Independent state checks for the S1 wet-line display and archived footage."""
import argparse
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from pxr import Usd, UsdGeom
from sim.materialflow.wet_display import NativeWetView, GEOMETRY

def check(test,context):
    if not test:
        raise ValueError(context)

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def audit(directory):
    meta=json.loads((directory/'replay.json').read_text())
    run=Path(meta['run'])
    source=run/'native_line'
    geo=json.loads(GEOMETRY.read_text())
    model=ROOT/geo['source_build']/'runtime'/geo['source_xml']
    check(digest(model)==geo['source_xml_sha256'],'Geometry source changed')
    check(json.loads((run/'manifest.json').read_text())['native_line']['build']==geo['source_build'],'Build mismatch')
    join=json.loads((source/'join.json').read_text())
    check(meta['join_s']==join['join_native_time_s'],'Different epoch')
    frames=meta['frames']
    check(len(frames)==319,'Missing frames')
    by_tick={round(10*r['native_s']):r for r in frames}
    check(len(by_tick)==len(frames),'Duplicate state')
    matched=0
    with (source/'line_res.csv').open(newline='') as f:
        reader=csv.reader(f)
        header=next(reader)
        for cols in reader:
            t=float(cols[0])
            entry=by_tick.get(round(t*10))
            if not entry:
                continue
            check(abs(t-entry['native_s'])<1e-6,'Time mismatch')
            row=dict(zip(header,cols))
            check(entry['sha256']==digest(directory/entry['file']),'Image bytes changed')
            for i,lane in enumerate('AB',1):
                check(abs(entry[lane]['reactor_c']+273.15-float(row[f'reactorTemperature[{i}]']))<1e-8,'Temperature')
                check(abs(entry[lane]['receiver_kg']-float(row[f'line[{i}].receiver.mass']))<1e-8,'Inventory')
            matched+=1
    check(matched==len(frames),'Missing native wet row')
    events=json.loads((run/'liquid_transfer_events.json').read_text())
    summed={k:0. for k in 'AB'}
    stage=Usd.Stage.CreateInMemory()
    UsdGeom.SetStageMetersPerUnit(stage,1.)
    UsdGeom.SetStageUpAxis(stage,'Z')
    display=NativeWetView.attach(stage,run)
    check(display is not None,'No native view')
    n=0
    expected={round(600*f['packaging_s']):f for f in frames if f['packaging_s'] is not None}
    max_error=0.
    opening={k:[] for k in 'AB'}
    ix=0
    with gzip.open(run/'trace.jsonl.gz','rt') as trace:
        for line in trace:
            frame=json.loads(line)
            tick=frame['tick']
            if tick>max(expected):
                break
            while ix<len(events) and events[ix]['tick']<=tick:
                event=events[ix]
                ix+=1
                for lane in 'AB':
                    if event['actual_receiver']==lane+'000':
                        summed[lane]+=event['body_received'][0]
            # Exercise the exact adapter used by the live recorder at every 100 ms step.
            display.refresh(frame)
            rec=expected.get(tick)
            for lane in 'AB':
                state=frame['wet'][lane]
                flow=state['nozzleFlow']
                on=display.view.heads[lane][3][0].ComputeVisibility()!='invisible'
                check(on==(flow>1e-7),'Flow indication')
                if on:
                    opening[lane].append(round(tick/600,1))
                if rec:
                    check(abs(rec['native_s']-meta['join_s']-tick/600)<1e-6,'Clock offset')
                    check(abs(rec[lane]['flow_kg_s']-flow)<1e-9,'Flow value')
                    err=abs(rec[lane]['received_kg']-summed[lane])
                    max_error=max(err,max_error)
                    check(err<1e-8,'Transfer mismatch')
                    for uid in frame['items']:
                        if uid[0]==lane and uid!=lane+'000':
                            check(frame['contents']['items'][uid][0]<1e-8,'Unexpected filled package')
            n+=int(rec is not None)
    check(n==len(expected),'Missing frame')
    check(all(not p.GetAppliedSchemas() or not any('Physics' in s for s in p.GetAppliedSchemas())
              for p in stage.Traverse()),'The display contains physics')
    check(len(display.view.liquids)==16 and len(display.view.valves)==20,'Incomplete skid')
    broken={**frame,'sim_s':frame['sim_s']+.1}
    try:
        display.refresh(broken)
    except ValueError as exc:
        check('clocks diverged' in str(exc),'Wrong error')
    else:
        raise ValueError('Offset time was accepted')
    display.close()
    return dict(passed=True,frames=len(frames),coupled=n,preparation=matched-n,
                macro_samples=round(max(expected)/60),native_join_s=meta['join_s'],geometry_sha256=digest(model),
                mass_from_packets_kg=summed,max_received_difference_kg=max_error,
                positive_flow_extent_s={k:[v[0],v[-1]] for k,v in opening.items()},
                no_display_physics=True,offset_rejected=True,
                sources={str(f.relative_to(run)):digest(f) for f in [source/'join.json',source/'line_res.csv',
                        source/'result.json',run/'trace.jsonl.gz',run/'packaging.usda',run/'liquid_transfer_events.json']})

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('directory',type=Path)
    path=ap.parse_args().directory
    result=audit(path)
    (path/'audit.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
