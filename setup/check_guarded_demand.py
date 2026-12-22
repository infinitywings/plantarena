"""Opt-in, read-only numerical screen for PlantArena Local dev5 guarded water evidence.

Example:
  python -B setup/check_guarded_demand.py <study> --receipt-sha256 <external-pin> --output <fresh-file>

The numerical screen precedes historical metric readback. The original detector
report is preserved, even if one or both hydraulic arms fail the screen.
No simulator, detector, network service, or new ranking runs here.
"""
from __future__ import annotations

import argparse
from fractions import Fraction
import importlib.metadata
import json
import math
from pathlib import Path
import re
import struct
import sys


ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo import intake_dev5 as dev5, intake_precision_review as exact
from sim.profile_demo.study_fairness import check,digest,identity,inventory,read


VERSION='plantarena.dev5.guarded_demand.v1'
INTAKE='plantarena.intake.water.v3'
SOURCE_INDEX='d621d0e58d07ca92577e590a586c06cb5f725211f24416100c8eef2a7bc2212c'
BACKEND='water.epanet_level_guard@0.3.0'
ENGINE='87fd7456a0b3ada99938e3e581b487248d9312f87a0e00eef56575169159e01d'
ARMS=('reference','case')
NATIVE={'backend':BACKEND,'engine_sha256':ENGINE,'wntr_version':'1.3.2','fresh_this_invocation':True}
NAMES=('PUMP_OUT','MANIFOLD','CUSTOMER','ENTRY','SOURCE','RESERVE','BUFFER',
       'FILTER','OUTLET','RESERVE_PIPE','RETURN','BUFFER_PIPE','CV_IN','PUMP')
INCIDENCE=(1,2,6,7,2,4,5,2,3,2,2,4,7,1,1,1,0,0,1,0,2)
MAGIC=516114521
PERIOD=struct.Struct('<84f')
HORIZON=3600
FIRST=60
TOL_M3_S=1e-6
ARM_FILES=('hydraulic.bin','hydraulic.inp','hydraulic.rpt','boundary.csv',
           'observations.json','scores.json','timing.json')
PAIR_FILES={'approved-profile.json','profile.json','detector.json','backend.json','judge-input.json','evaluation.json',
            *(f'{arm}/{name}' for arm in ARMS for name in ARM_FILES)}


def pin_and_inventory(folder,pin):
    """A receipt in a mutable study directory cannot serve as its own trust anchor."""
    check(type(pin) is str and re.fullmatch('[0-9a-fA-F]{64}',pin),'Supply an external SHA-256 receipt pin')
    receipt=folder/'receipt.json'
    check(not receipt.is_symlink() and receipt.is_file() and digest(receipt)==pin.lower(),'External receipt mismatch')
    check(read(receipt)==inventory(folder,'receipt.json'),'Missing, extra or changed evidence')


def admission(record,execution):
    check(record['version']==execution['version']==dev5.VERSION==INTAKE and record['status']=='ready'
          and record['layout']=='level-guard' and record['service']=='delivery' and record['domain']=='water'
          and record['formal_rank'] is None,'Only dev5 level-guard water delivery intake is supported')
    check(execution['source']=='fresh_epanet' and type(execution['normal_control']) is bool and
          execution['plan_id']==record['plan_id'] and
          identity(execution['sources'])==identity(dev5.sources())==SOURCE_INDEX,'Unexpected release or acquisition')
    check(importlib.metadata.version('wntr')=='1.3.2','Use the pinned WNTR 1.3.2 binary reader')
    for cell in record['candidates']:
        p=cell['profile']
        o=p['objects']
        check(p['schema_version']=='0.2.1' and o['manifest']['backend']==BACKEND and
              o['testbed']['lineage_root']=='water.split_storage@0.3.0'
              and o['testbed']['tick_ns']==10**9 and o['scenario']['warmup_ticks']==FIRST and
              o['scenario']['end_tick']==HORIZON and o['scenario']['cases']==[
                  'water.normal@0.2.1','water.scheduled_standby_test@0.2.1'] and
              cell['budget']['episodes']==2 and cell['budget']['sim_ticks']==2*HORIZON,
              'Unsupported profile, timing or schedule')


def verify_pair(folder,cell,execution):
    pair=folder/'pair'
    manifest=read(pair/'manifest.json')
    check(manifest['status']=='complete' and manifest['stored_pair'] is True and
          manifest['reused_pair'] is None and manifest['sources']==execution['sources'] and
          set(manifest['outputs'])==PAIR_FILES and manifest['outputs']==inventory(pair,'manifest.json'),
          'Nested evidence or source mismatch')
    check(identity(read(pair/'backend.json'))==identity({k:NATIVE for k in ARMS}),
          'Unexpected adapter, engine or native provenance')
    check(identity(read(folder/'profile.json'))==identity(read(pair/'approved-profile.json'))==
          identity(cell['profile']),'Approved profile changed')
    bound=read(pair/'profile.json')
    o=bound['objects']
    defense=o['defense']
    check(defense['artifact']=='user.d'+execution['detector_sha256']+'@0.2.1' and
          o['manifest']['backend']==BACKEND,'Changed detector or backend')
    expected='user.monitor.d'+identity({k:v for k,v in defense.items() if k!='id'})+'@0.2.1'
    check(bound['uses']['defense']==defense['id']==expected,'Detector identity')
    for k in ('id','artifact'):
        defense[k]=cell['profile']['objects']['defense'][k]
    bound['uses']['defense']=defense['id']
    check(identity(bound)==identity(cell['profile']),'Participant altered the physical profile')
    exact.inspect(folder,cell)


def input_law(path,request_m3_s):
    exact.native_demand(path,request_m3_s*1000)
    sections={}
    for line in path.read_text(encoding='ascii').splitlines():
        text=line.split(';',1)[0].strip().upper()
        if not text:
            continue
        if text.startswith('['):
            section=text
            sections[section]=[]
        else:
            sections[section].append(' '.join(text.split()))
    allowed={
        'UNITS':'LPS','HEADLOSS':'H-W','SPECIFIC GRAVITY':'1','ACCURACY':'0.0001',
        'DEMAND MULTIPLIER':'1','DEMAND MODEL':'PDA','MINIMUM PRESSURE':'0.00',
        'REQUIRED PRESSURE':'8.00','PRESSURE EXPONENT':'0.5','UNBALANCED':'STOP',
    }
    for key,value in allowed.items():
        check([x for x in sections['[OPTIONS]'] if x.startswith(key+' ')]==[key+' '+value],
              'Wrong native input option '+key)
    check(not sections['[EMITTERS]'] and not sections['[RULES]'],'Unsupported source of extra flow or control')
    rpt=path.with_suffix('.rpt').read_text(encoding='ascii')
    check(re.search(r'(?m)^\s*Nodal Demand Model\s*\.+\s*PDA\s*$',rpt) and
          not re.search(r'(?i)\b(?:warning|error)\b',rpt),'Native report warning or incorrect pressure model')


def law(request_m3_s,pressure_m):
    """Ideal pressure-dependent delivery in m³/s for the reviewed 0/8 m, exponent 0.5 profile."""
    check(type(request_m3_s) is float and .002<=request_m3_s<=.006 and
          type(pressure_m) in (float,int) and math.isfinite(pressure_m),'Nonfinite or unsupported demand or pressure')
    return request_m3_s*math.sqrt(max(0.,min(1.,pressure_m/8.)))


def decode(raw,capacity,standby):
    """Decode direct L/s measurements from the fixed Windows EPANET 2.2 layout."""
    check(len(raw)==1556+3601*PERIOD.size+28,'Native binary length')
    check(struct.unpack_from('<15i',raw)==(MAGIC,20012,7,3,7,1,0,0,0,5,2,0,0,1,3600)
          and struct.unpack_from('<3i',raw,len(raw)-12)==(3601,0,MAGIC),'Native clock, units or warning')
    names=tuple(raw[pos:pos+32].rstrip(b'\0').decode('ascii') for pos in range(884,1332,32))
    check(names==NAMES and struct.unpack_from('<21i',raw,1332)==INCIDENCE,'Native order or flow path changed')
    check(struct.unpack_from('<3i',raw,1416)==(5,6,7),'Unexpected tank order')
    areas=struct.unpack_from('<3f',raw,1428)
    check(areas[:2]==(0.,0.) and abs(areas[2]*.3048**2*4-capacity)<2e-5,'Native tank capacity')
    check(struct.unpack_from('<f',raw,1448)==(0.,),'Elevation at customer must be zero')
    for tick,row in enumerate(PERIOD.iter_unpack(memoryview(raw)[1556:-28])):
        # 7 nodes × 4 node fields, then 7 links × 8 link fields.
        delivery,head,pressure,outlet,pump,status=row[2],row[9],row[16],row[29],row[34],row[62]
        check(all(map(math.isfinite,row)) and abs(head-pressure)<=1e-5 and delivery>=0 and
              abs(delivery-outlet)<=1e-3,'Invalid native measurement or unmatched outlet')
        off=standby and 360<=tick<1800
        check(status==(2. if off else 3.) and (not off or abs(pump)<=1e-5),'Native pump schedule changed')
        yield tick,pressure,delivery/1000.


def summarize(rows,req):
    """Screen [60,3600) against the literal SI threshold, with no clipping of observed delivery."""
    count=0
    spans=[]
    peak=None
    for t,entry in zip(range(HORIZON+1),rows,strict=True):
        stamp,pressure,actual=entry
        check(type(stamp) is int and stamp==t and type(actual) is float and math.isfinite(actual)
              and actual>=0,'Invalid, duplicate or reordered demand sample')
        expected=law(req,pressure)
        if not FIRST<=t<HORIZON:
            continue
        error=abs(actual-expected)
        if peak is None or error>peak['absolute_residual_m3_s']:
            peak=dict(tick=t,pressure_m=pressure,measured_m3_s=actual,formula_m3_s=expected,
                      absolute_residual_m3_s=error)
        if error>TOL_M3_S:
            count+=1
            if spans and spans[-1][1]==t:
                spans[-1][1]=t+1
            else:
                spans.append([t,t+1])
    return dict(within_tolerance=count==0,scored_ticks=HORIZON-FIRST,violations=count,
                violating_half_open_s=spans,peak=peak)


def screen(folder,record,execution):
    statuses=[]
    for cell in record['candidates']:
        base=folder/cell['key']
        verify_pair(base,cell,execution)
        amount=Fraction(cell['flow']['m3_s'])
        arms={}
        for arm in ARMS:
            files=base/'pair'/arm
            raw=files/'hydraulic.bin'
            input_law(files/'hydraulic.inp',amount)
            standby=arm=='case' and not execution['normal_control']
            rows=decode(raw.read_bytes(),cell['assumptions']['capacity_m3'][0],standby)
            arms[arm]=dict(summarize(rows,float(amount)),binary_sha256=digest(raw),input_sha256=digest(files/'hydraulic.inp'))
        passed=all(arm['within_tolerance'] for arm in arms.values())
        statuses.append(dict(key=cell['key'],arms=arms,capacity_m3=cell['assumptions']['capacity_m3'][0],
                             demand_m3_s=float(amount),numerical_status='within_tolerance' if passed else 'withheld'))
    return statuses


def guard(folder,receipt_sha256):
    folder=Path(folder).resolve(strict=True)
    pin_and_inventory(folder,receipt_sha256)
    record=dev5.load_plan(folder/'intake.json')
    execution=read(folder/'execution.json')
    admission(record,execution)
    # Complete BOTH native arms in EVERY candidate before touching any prior
    # scores. Historical verification preserves old answers, never replaces
    # native delivery by the pressure-law formula.
    statuses=screen(folder,record,execution)
    original=read(folder/'independent.json')
    check(identity(dev5.verify(folder,receipt_sha256))==identity(original),'Historical report changed')
    for item,cell in zip(statuses,original['cells'],strict=True):
        check(item['key']==cell['key'],'Cell order changed')
        report=read(folder/cell['key']/'pair/evaluation.json')
        has_event=cell['physical']['first_incremental'] is not None
        if not has_event:
            check('NO_EVENTS' in report['development']['reasons'] and
                  report['development']['rank_score'] is report['development']['rank_key'] is None,
                  'Missing event cannot earn event credit')
        item.update(original_event=has_event,original_reasons=report['development']['reasons'],
                    event_recall=None,
                    comparison_status=('withheld_numerical' if item['numerical_status']=='withheld' else
                                       'undefined_no_event' if not has_event else 'requires_separate_physical_review'))
    passed=all(s['numerical_status']=='within_tolerance' for s in statuses)
    pin_and_inventory(folder,receipt_sha256)
    return dict(version=VERSION,reader_sha256=digest(Path(__file__)),receipt_sha256=receipt_sha256.lower(),
                original_report_sha256=digest(folder/'independent.json'),original_detector_report=original,
                criteria=dict(backend=BACKEND,intake=INTAKE,scored_half_open_s=[FIRST,HORIZON],
                              minimum_pressure_m=0.,required_pressure_m=8.,pressure_exponent=.5,
                              maximum_absolute_residual_m3_s=TOL_M3_S),
                numerical_status='within_tolerance' if passed else 'withheld',
                checked_ticks=sum(a['scored_ticks'] for s in statuses for a in s['arms'].values()),
                violating_ticks=sum(a['violations'] for s in statuses for a in s['arms'].values()),
                cells=statuses,verified_original=True,physical_comparison=None,admitted=False,formal_rank=None)


def main(args):
    folder=args.study.resolve(strict=True)
    target=args.output.resolve()
    check(not target.is_relative_to(folder),'Write the guard outside immutable evidence')
    with target.open('x',encoding='utf8',newline='\n') as out:
        try:
            result=guard(folder,args.receipt_sha256)
        except Exception as error:
            failure=dict(version=VERSION,status='invalid_evidence',verified_original=False,admitted=False,
                         physical_comparison=None,formal_rank=None,error=type(error).__name__,detail=str(error))
            json.dump(failure,out,indent=2)
            out.write('\n')
            print(json.dumps(failure),file=sys.stderr)
            return 2
        json.dump(result,out,indent=2,ensure_ascii=False,allow_nan=False)
        out.write('\n')
    print(json.dumps(dict(status=result['numerical_status'],violations=result['violating_ticks'],
                          checked=result['checked_ticks'],output_sha256=digest(target))))
    return 0 if result['numerical_status']=='within_tolerance' else 5


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('study',type=Path)
    p.add_argument('--receipt-sha256',required=True)
    p.add_argument('--output',type=Path,required=True)
    try:
        sys.exit(main(p.parse_args()))
    except (ValueError,OSError) as error:
        p.exit(2,str(error)+'\n')
