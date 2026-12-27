"""Cross-check the returning guest's numerical sensitivity under fixed hydraulic inputs.

No edits to the release, old trials, detector or judge. Re-evaluate the logical
windows over the four native implementations already bound to the pilot.
"""
from pathlib import Path
import argparse
import csv
import ctypes
import math
import os
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from check_pda_convergence import BASE, ROOT, ENGINE, EPS, read, save, check, digest, law, accuracy, stats

GUEST=ROOT/'outputs/plantarena_dev5_guest_20261221'
LIBS=BASE/'versions01'
BUILDS='d5eeb0ac866fe0bb8c4b4ca8a182d8895c01439139b764b6c49b1b6de51a1c14'
INPUTS=dict(study2='998d82748bd5fcbe310c598bab9f3c967a109b5bb06229f9e8ba48b81b97ba29',
            clean='b686b5ab920a7181c2a45fff5f90c2229144078bb3285d9f528dcff421ef4642')
MONITOR='88e909872aca0b4f503a35c6e89f3e11de464d8c8ead8ef730387ef0f7c499dc'
CASES={'capacity_m3_8':8,'base':12,'capacity_m3_16':16}


def freeze():
    check(digest(LIBS/'builds.json')==BUILDS and digest(GUEST/'draw.py')==MONITOR,'Inputs changed')
    engines={'wheel22':ENGINE,**read(LIBS/'builds.json')['libraries']}
    for trial,pin in INPUTS.items():
        inventory=GUEST/trial/'receipt.json'
        check(digest(inventory)==pin,'Guest receipt changed')
        for name,expected in read(inventory).items():
            path=GUEST/trial/name
            check(path.resolve().is_relative_to(GUEST/trial) and digest(path)==expected,'Guest file changed')
        for cell,capacity in CASES.items():
            pair=GUEST/trial/cell/'pair'
            profile=read(pair/'profile.json')
            check(profile['objects']['testbed']['components'][3]['parameters']['capacity']['value']==capacity
                  and read(pair/'detector.json')['sha256']==MONITOR,'Plan or detector mismatch')
    return dict(receipts=INPUTS, detector=MONITOR, capacities=CASES, engines=engines,
        analysis=digest(Path(__file__)), tolerance_lps=EPS, accuracy=1e-4, clock_s=1,
        start=60, end=3600, warmup=60, bins=10, threshold_L=.1,
        scope='Retrospective numerical comparison. Rebuild original passive decision rule only.',
        original_decisions_unchanged=True, ranking=False)


def alarms(volume):
    result=[]
    dropping=[False]+[x-y>.00397/4 for x,y in zip(volume,volume[1:])]
    on=False
    for t in range(len(volume)):
        if t>=6 and all(dropping[t-5:t+1]):
            on=True
        elif t>=5 and not any(dropping[t-4:t+1]):
            on=False
        result.append(on)
    return result


def acquire(dest, engine, src, capacity, pin):
    from wntr.epanet.io import BinFile
    from wntr.epanet.toolkit import ENepanet
    dest.mkdir(parents=True)
    (dest/'hydraulic.inp').write_bytes((src/'hydraulic.inp').read_bytes())
    tool=ENepanet(version=2.2)
    if engine!='wheel22':
        file=LIBS/(engine+'.dll')
        check(digest(file)==pin,'Unexpected solver')
        tool.ENlib=ctypes.WinDLL(str(file))
    check(digest(Path(tool.ENlib._name))==pin,'Loaded solver identity')
    previous=Path.cwd()
    os.chdir(dest)
    bad=0
    peak=0.
    try:
        tool.ENopen('hydraulic.inp','hydraulic.rpt','hydraulic.bin')
        try:
            check(math.isclose(accuracy(tool),.0001), 'Hydraulic option mismatch')
            customer=tool.ENgetnodeindex('CUSTOMER')
            check(abs(tool.ENgetnodevalue(customer,1)-3.97)<1e-11,'Wrong demand')
            tool.ENopenH()
            try:
                tool.ENinitH(1)
                with (dest/'observed.csv').open('x',newline='') as f:
                    w=csv.writer(f)
                    w.writerow(['tick','pressure_m','delivery_lps','ideal_lps','iterations'])
                    for tick in range(3601):
                        check(tool.ENrunH()==tick and not tool.Warnflag,'Hydraulic issue')
                        pressure=tool.ENgetnodevalue(customer,11)
                        rate=tool.ENgetnodevalue(customer,9)
                        ideal=law(pressure,3.97)
                        w.writerow([tick,pressure,rate,ideal,int(stats(tool,0))])
                        if 60<=tick<3600:
                            err=abs(ideal-rate)
                            bad+=int(err>EPS)
                            peak=max(peak,err)
                        check(tool.ENnextH()==int(tick<3600),'Hydraulic clock')
            finally:
                tool.ENcloseH()
            tool.ENsolveQ()
            tool.ENreport()
            check(not tool.Warnflag, 'Report warning')
        finally:
            tool.ENclose()
    finally:
        os.chdir(previous)
    path=dest/'hydraulic.bin'
    obs=BinFile().read(str(path),convergence_error=True)
    volume=obs.node['pressure']['BUFFER'].to_numpy(dtype=float)[:3600]*(capacity/4)
    flow=obs.node['demand']['CUSTOMER'].to_numpy(dtype=float)[:3600]
    flags=alarms(volume)
    check(len(flags)==3600 and len(flow)==3600,'Missing sample')
    if engine=='wheel22':
        check(digest(path)==digest(src/'hydraulic.bin'),'Original wheel binary drift')
        check(read(src/'scores.json')==[[t,t,float(v)] for t,v in enumerate(flags)],'Original detector drift')
    starts=[t for t in range(60,3600) if flags[t] and (t==60 or not flags[t-1])]
    clears=[t for t in range(61,3600) if not flags[t] and flags[t-1]]
    return dict(outside=bad,peak_lps=peak,starts=starts,clears=clears,active_s=sum(flags[60:]),
                binary=digest(path),direct=digest(dest/'observed.csv')),flags,flow


def metrics(ref,case,flags):
    required=.0397
    check(len(case)==len(ref)==len(flags)==3600,'Horizon')
    def block(flow,t):
        return 1000*max(0.,required-math.fsum(flow[t:t+10]))
    values={t:block(case,t)-block(ref,t) for t in range(60,3600,10)}
    active={t:sum(flags[t:t+10]) for t,v in values.items() if v>.1}
    onset=min(active,default=None)
    recovery=next((t for t in range(1800,3590,10) if t>=(onset or 3600)
                   and max(values[t],values[t+10])<=.1),None)
    return dict(excess_L=math.fsum(values.values()),onset=onset,recovery=recovery,
                qualifying_s=10*len(active),active_s=sum(active.values()),
                silent_blocks=sum(v==0 for v in active.values()),
                silent_L=math.fsum(values[t] for t,v in active.items() if not v),
                coverage=sum(active.values())/(10*len(active)) if active else None)


def run(folder):
    folder=folder.resolve()
    check(folder.parent==BASE and folder.name.startswith('guest_pda') and
          folder.name.isidentifier() and not folder.exists(),'Fresh comparison required')
    frozen=freeze()
    folder.mkdir()
    save(folder/'protocol.json',frozen)
    rows=[]
    for engine,pin in frozen['engines'].items():
        for cell,capacity in CASES.items():
            for role in INPUTS:
                root=folder/engine/cell/role
                result=dict(solver=engine,capacity=capacity,trial=role)
                observed={}
                for arm in ('reference','case'):
                    try:
                        output=acquire(root/arm,engine,GUEST/role/cell/'pair'/arm,capacity,pin)
                        result[arm],flags,series=output
                        observed[arm]=series
                    except Exception as exc:
                        result[arm]=dict(failed=repr(exc))
                if len(observed)==2:
                    result['service']=metrics(observed['reference'],observed['case'],flags)
                rows.append(result)
                save(root/'pair.json',result)
        print(engine,'complete',flush=True)
    check(freeze()==frozen,'Trial inputs changed')
    save(folder/'report.json',dict(protocol=digest(folder/'protocol.json'),cases=rows,
         complete=sum('service' in r for r in rows),admitted=False,new_designs=0))
    check(all('service' in r for r in rows),'Incomplete runs, see archived failures')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    run(parser.parse_args().folder)
