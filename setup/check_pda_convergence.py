"""Offline EPANET 2.2 convergence challenge for the six frozen hydraulic cells.

A separate evidence branch keeps the previous studies and inputs untouched.
Read hydraulic demand and pressure in double precision via the loaded toolkit.
Retain the exact one-second binaries and compare with reported state.
"""
import argparse
import csv
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import re
import time

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT/'outputs/plantarena_structure_20261221/trial01'
BASE = ROOT/'outputs/plantarena_plc_20261221'
PIN = '1cd5ede1e286fb536a9ba4621f3c6b3a074a8d9f5273a89e7c6cc0778de2106e'
ENGINE = '87fd7456a0b3ada99938e3e581b487248d9312f87a0e00eef56575169159e01d'
MODES = {'original':None,'text_1e-5':1e-5,'api_1e-6':1e-6,'api_1e-8':1e-8}
EPS = .001  # L/s, inherited from the typed study's 1e-6 m3/s diagnostic


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    with path.open('x',encoding='utf8',newline='\n') as f:
        json.dump(obj,f,indent=2,allow_nan=False)
        f.write('\n')


def protocol():
    check(digest(PARENT/'receipt.json')==PIN,'Frozen hydraulic source changed')
    for name, expected in read(PARENT/'receipt.json').items():
        path=PARENT/name
        check(path.resolve().is_relative_to(PARENT) and digest(path)==expected,'Source changed '+name)
    frozen=read(PARENT/'freeze.json')
    check(frozen['criteria']['pda_review_m3_s']==EPS/1000 and len(frozen['order'])==6,
          'Different discrepancy screen')
    return dict(version=1,reader=digest(Path(__file__)),parent_sha256=PIN, engine_sha256=ENGINE,
                cases=frozen['order'],arms=['reference','case'], settings=MODES, pda_screen_lps=EPS,
                standby=[360,1800], end_s=3600, scoring_start_s=60, bins_s=10, threshold_L=.1,
                detector='rolling volume drop over 30 s greater than 0.005 times 10 m3',
                assumptions='Same demand, geometry, control and timeline. No change to prior outcomes.',
                decisions='Keep warnings and solve errors. No adjusted flow is substituted. Use every mode.',
                scope='Exploratory numerical diagnostic after observed departures. No physical admission.')


def law(p, d):
    return d * math.sqrt(min(1.,max(0.,p/8.)))


def stats(tool, k):
    result=ctypes.c_double()
    check(tool.ENlib.EN_getstatistic(tool._project,k,ctypes.byref(result))==0,'Statistic unavailable')
    return result.value


def accuracy(tool):
    value=ctypes.c_double()
    check(tool.ENlib.EN_getoption(tool._project,1,ctypes.byref(value))==0,'Accuracy unavailable')
    return value.value


def episodes(active):
    return [t for t in range(60,3600) if active[t] and (t==60 or not active[t-1])]


def run_one(src, dest, mode):
    from wntr.epanet.toolkit import ENepanet
    from wntr.epanet.io import BinFile
    check(dest==Path.cwd(),'Require an isolated output directory')
    path=dest/'hydraulic.inp'
    raw=(src/path.name).read_bytes()
    if mode=='text_1e-5':
        raw,count=re.subn(rb'(?m)^(ACCURACY[ \t]+)0\.0001(?=\s)',rb'\g<1>0.00001',raw)
        check(count==1,'No single tolerance')
    path.write_bytes(raw)
    d=float(re.search(rb'(?m)^\s*CUSTOMER\s+0\s+([\d.]+)\s*;',raw)[1])
    check(2<=d<=6 and b'PDA' in raw,'Not the reviewed input')
    tool=ENepanet(version=2.2)
    check(digest(Path(tool.ENlib._name))==ENGINE,'Different hydraulic implementation')
    api_version=ctypes.c_int()
    check(tool.ENlib.EN_getversion(ctypes.byref(api_version))==0,'Toolkit version missing')
    report=dest/'hydraulic.rpt'
    binary=dest/'hydraulic.bin'
    # EPANET embeds the literal input name and opens the binary later
    # during quality processing. Keep all calls in the same arm directory.
    tool.ENopen(path.name,report.name,binary.name)
    samples=[]
    try:
        if mode.startswith('api'):
            check(tool.ENlib.EN_setoption(tool._project,1,ctypes.c_double(MODES[mode]))==0,'Rejected accuracy')
        tol=accuracy(tool)
        check(math.isclose(tol,MODES[mode] or 1e-4,rel_tol=1e-10),'Effective accuracy changed')
        customer=tool.ENgetnodeindex('CUSTOMER')
        outlet=tool.ENgetlinkindex('OUTLET')
        tool.ENopenH()
        try:
            tool.ENinitH(1)
            with (dest/'direct.csv').open('x',newline='',encoding='ascii') as out:
                writer=csv.writer(out)
                writer.writerow(['t','pressure_m','delivery_lps','outlet_lps','formula_lps','iterations',
                                 'relative_change','max_head_error','max_flow_change'])
                while True:
                    t=tool.ENrunH()
                    check(t==len(samples),'Changed step')
                    p=tool.ENgetnodevalue(customer,11)
                    flow=tool.ENgetnodevalue(customer,9)
                    pipe=tool.ENgetlinkvalue(outlet,8)
                    values=(t,p,flow,pipe,law(p,d),*[stats(tool,k) for k in range(4)])
                    writer.writerow(values)
                    samples.append(values)
                    check(not tool.Warnflag,'Solver reported hydraulic warning at '+str(t))
                    if tool.ENnextH()==0:
                        break
        finally:
            tool.ENcloseH()
        check(len(samples)==3601,'Missing terminal sample')
        tool.ENsolveQ()
        tool.ENreport()
        check(not tool.Warnflag,'Warning at reporting stage')
    finally:
        tool.ENclose()
    data=BinFile().read(str(binary),convergence_error=True)
    volume=data.node['pressure']['BUFFER'].to_numpy(dtype=float)*2.5
    pressure=data.node['pressure']['CUSTOMER'].to_numpy(dtype=float)
    flow=data.node['demand']['CUSTOMER'].to_numpy(dtype=float)*1000
    active=[t>=30 and bool(volume[t-30]-volume[t]>.05) for t in range(3600)]
    points=samples[60:3600]
    bad=[r for r in points if abs(r[2]-r[4])>EPS]
    output=dict(mode=mode, verified=True, solver_version=api_version.value, effective_accuracy=tol, requested_lps=d,
        direct_outside=len(bad), binary_outside=sum(bool(abs(flow[t]-law(pressure[t],d))>EPS) for t in range(60,3600)),
        max_direct_error_lps=max(abs(r[2]-r[4]) for r in points),
        max_direct_report_difference_lps=max(abs(float(flow[t])-s[2]) for t,s in enumerate(samples)),
        max_pressure_report_difference_m=max(abs(float(pressure[t])-s[1]) for t,s in enumerate(samples)),
        max_junction_mismatch_lps=max(abs(r[2]-r[3]) for r in points),
        one_iteration_outside=sum(r[5]==1 for r in bad),
        below_required_near_full=sum(r[1]<8 and abs(r[2]-d)<EPS for r in bad),
        max_relative_change=max(r[6] for r in points), max_iterations=max(r[5] for r in points),
        peak_sample=max(points,key=lambda r:abs(r[2]-r[4])),
        alarm_starts=episodes(active), active_scored_s=sum(active[60:]),
        binary_sha256=digest(binary), csv_sha256=digest(dest/'direct.csv'))
    if mode=='original':
        output['reproduced_binary']=digest(binary)==digest(src/'hydraulic.bin')
        old=read(src/'scores.json')
        output['matched_alarm_decisions']=sum(float(active[t])==s[2] for t,s in enumerate(old))
        check(output['reproduced_binary'] and output['matched_alarm_decisions']==3600,
              'Original binary or detector mismatch')
    losses=[max(0.,10*d-math.fsum(flow[t:t+10])) for t in range(60,3600,10)]
    save(dest/'reading.json',output)
    return output,losses,active


def execute(folder, freeze):
    entries=[]
    for name in freeze['cases']:
        for mode in MODES:
            measured={}
            pair=dict(cell=name,mode=mode)
            for arm in freeze['arms']:
                path=folder/name/mode/arm
                previous=Path.cwd()
                try:
                    path.mkdir(parents=True)
                    os.chdir(path)
                    measured[arm]=run_one(PARENT/name/'pair'/arm,path,mode)
                    pair[arm]=measured[arm][0]
                except Exception as e:
                    path.mkdir(parents=True,exist_ok=True)
                    pair[arm]=dict(verified=False,error=repr(e))
                    save(path/'failure.json',pair[arm])
                finally:
                    os.chdir(previous)
            if len(measured)==2:
                base,case=measured['reference'],measured['case']
                delta=[y-x for x,y in zip(base[1],case[1],strict=True)]
                pair['extra_L']=math.fsum(delta)
                pair['onset']=next((60+i*10 for i,x in enumerate(delta) if x>.1),None)
                pair['consequential_bins']=sum(x>.1 for x in delta)
                if mode=='original':
                    old=read(PARENT/name/'pair/evaluation.json')['outcome']
                    check(abs(pair['extra_L']-1000*old['excess'])<1e-8 and pair['onset']==old['first_incremental'],
                          'Reported original service differs')
            save(folder/name/mode/'result.json',pair)
            entries.append(pair)
            print(name,mode,pair.get('extra_L'),pair.get('onset'),flush=True)
    check(freeze==protocol(),'Evidence inputs changed during execution')
    save(folder/'report.json',dict(protocol_sha256=digest(folder/'protocol.json'),
        attempted=len(entries)*2,solved=sum(e[a]['verified'] for e in entries for a in freeze['arms']),
        entries=entries,admitted=False,formal_rank=None))
    check(all(e[a]['verified'] for e in entries if e['mode']=='original' for a in freeze['arms']),
          'Baseline was not reproduced')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    args=parser.parse_args()
    dest=args.folder.resolve()
    check(dest.parent==BASE and dest.name.isidentifier() and dest.name.startswith('pda') and
          not dest.exists(),'Supply a fresh diagnostic folder')
    frozen=protocol()
    dest.mkdir()
    save(dest/'protocol.json',frozen)
    try:
        execute(dest,frozen)
    except Exception as e:
        save(dest/'failure.json',dict(error=repr(e)))
        raise
