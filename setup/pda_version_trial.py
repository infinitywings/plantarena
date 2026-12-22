"""EPANET release crossover and isolated minimum-iteration diagnostic.

Run on Windows in a fresh trial directory under the local evidence pool.
Build two clean release libraries and a separately named test library. No
installation or modification of WNTR or either original checkout.
"""
from pathlib import Path
import argparse
import csv
import ctypes
import json
import math
import os
import shutil
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from check_pda_convergence import (BASE, PARENT, EPS, ENGINE, check, digest, episodes,
                                   law, protocol, read, save, stats, accuracy)

SOURCE=BASE/'epanet_sources'
VERSIONS={'2.2':'4d8d82ddc260fce216af9321fc3d9a4646ac6827',
          '2.3':'8a15ba7c7eb216aaa33dcf19b6276149bbc196eb'}
ARMS=('original_22','min_two_22','original_23')
PIN='ac62e0c7d4e80865ce76151153bc92890658e67a8b7adb4cfcc062bf34d77613'
OPTIONS=('1e-4','1e-5')
LIMITS=dict(pda_lps=.001,tank_step_m3=1e-5,junction_lps=.001,stock_m3=.0001)


def register(folder):
    contract=protocol()
    check(digest(BASE/'pda03/report.json')==PIN,'Sensitivity parent')
    sources={}
    for version,pin in VERSIONS.items():
        src=SOURCE/('v'+version)
        def git(*args):
            return subprocess.check_output(['git','-C',str(src),*args],text=True).strip()
        check(git('rev-parse','HEAD')==pin and not git('status','--porcelain'),'Unrecognized release')
        sources[version]={name:digest(src/'src'/name) for name in ('hydraul.c','hydcoeffs.c','hydsolver.c')}
    root=SOURCE/'v2.2'
    src=root/'src/hydsolver.c'
    change=b'if (hasconverged(pr, relerr, &hydbal))'
    new=b'if (hasconverged(pr, relerr, &hydbal) && *iter >= 2)'
    check(src.read_bytes().count(change)==1,'Unexpected convergence condition')
    manifest=dict(input=contract,solver_commits=VERSIONS,solver_files=sources,parent=PIN,
                  script=digest(Path(__file__)),engines=ARMS,accuracy=OPTIONS,limits=LIMITS,
                  modified_only='For the diagnostic copy of v2.2 require at least two iterations before success.',
                  decision='Preserve all runs. Keep a numerical gate separate from scoring. No original score changes.',
                  installed=False,ranking=False)
    folder.mkdir()
    save(folder/'freeze.json',manifest)
    diagnostic=folder/'two_iteration_source'
    shutil.copytree(root,diagnostic,ignore=shutil.ignore_patterns('.git'))
    (diagnostic/'src/hydsolver.c').write_bytes(src.read_bytes().replace(change,new))
    def call(label,cmd):
        with (folder/(label+'.log')).open('xb') as stream:
            subprocess.run(cmd,stdout=stream,stderr=subprocess.STDOUT,check=True,timeout=180)
    build=folder/'two_iteration_build'
    call('configure',['cmake','-S',str(diagnostic),'-B',str(build),'-G','Visual Studio 17 2022',
                      '-A','x64','-DBUILD_TESTS=OFF'])
    call('build',['cmake','--build',str(build),'--target','epanet2','--config','Release','--parallel','2'])
    dlls={'original_22':SOURCE/'build2.2','original_23':SOURCE/'build2.3','min_two_22':build}
    copies={}
    for arm in ARMS:
        file=folder/(arm+'.dll')
        shutil.copyfile(dlls[arm]/'bin/Release/epanet2.dll',file)
        copies[arm]=digest(file)
    save(folder/'builds.json',dict(libraries=copies,modified_source=digest(diagnostic/'src/hydsolver.c')))
    return contract,copies


def one(folder, library, variant, cell, arm, setting):
    from wntr.epanet.toolkit import ENepanet
    from wntr.epanet.io import BinFile
    old=PARENT/cell/'pair'/arm
    dest=folder/variant/setting/cell/arm
    dest.mkdir(parents=True)
    shutil.copyfile(old/'hydraulic.inp',dest/'hydraulic.inp')
    info=read(old.parent/'backend.json')[arm]
    check(info['engine_sha256']==ENGINE,'Original engine')
    cwd=Path.cwd()
    samples=[]
    try:
        os.chdir(dest)
        tool=ENepanet(version=2.2)
        tool.ENlib=library
        edition=ctypes.c_int()
        check(library.EN_getversion(ctypes.byref(edition))==0 and
              edition.value//100 == (203 if variant=='original_23' else 202), 'Library version')
        tool.ENopen('hydraulic.inp','hydraulic.rpt','hydraulic.bin')
        try:
            if setting!='1e-4':
                check(library.EN_setoption(tool._project,1,ctypes.c_double(float(setting)))==0,'Set accuracy')
            check(math.isclose(accuracy(tool),float(setting),rel_tol=1e-10),'Wrong accuracy')
            node=tool.ENgetnodeindex('CUSTOMER')
            tank=tool.ENgetnodeindex('BUFFER')
            outlet=tool.ENgetlinkindex('OUTLET')
            incoming=tool.ENgetlinkindex('CV_IN')
            outgoing=tool.ENgetlinkindex('RETURN')
            reserve=tool.ENgetlinkindex('RESERVE_PIPE')
            d=tool.ENgetnodevalue(node,1)
            check(2<=d<=6,'Wrong demand')
            tool.ENopenH()
            try:
                tool.ENinitH(1)
                with (dest/'states.csv').open('x',newline='') as fp:
                    log=csv.writer(fp)
                    log.writerow(['t','p_m','q_lps','ideal_lps','iterations','change','outlet_lps',
                                  'volume_m3','in_lps','out_lps','reserve_lps'])
                    while True:
                        t=tool.ENrunH()
                        p=tool.ENgetnodevalue(node,11)
                        demand=tool.ENgetnodevalue(node,9)
                        values=(t,p,demand,law(p,d),int(stats(tool,0)),stats(tool,1),
                                tool.ENgetlinkvalue(outlet,8),tool.ENgetnodevalue(tank,11)*2.5,
                                tool.ENgetlinkvalue(incoming,8),tool.ENgetlinkvalue(outgoing,8),
                                tool.ENgetlinkvalue(reserve,8))
                        log.writerow(values)
                        check(not tool.Warnflag and t==len(samples),'Solver warning or time gap at '+str(t))
                        samples.append(values)
                        if not tool.ENnextH():
                            break
                check(len(samples)==3601,'Time horizon')
            finally:
                tool.ENcloseH()
            tool.ENsolveQ()
            tool.ENreport()
            check(not tool.Warnflag,'Report warning')
        finally:
            tool.ENclose()
    finally:
        os.chdir(cwd)
    data=BinFile().read(str(dest/'hydraulic.bin'),convergence_error=True)
    flow=data.node['demand']['CUSTOMER'].to_numpy(dtype=float)*1000
    series=data.node['pressure']['BUFFER'].to_numpy(dtype=float)*2.5
    pressure=data.node['pressure']['CUSTOMER'].to_numpy(dtype=float)
    check(len(flow)==len(series)==len(pressure)==3601,'Binary length')
    active=[bool(i>=30 and series[i-30]-series[i]>.05) for i in range(3600)]
    bins=[max(0.,10*d-math.fsum(flow[i:i+10])) for i in range(60,3600,10)]
    points=samples[60:3600]
    bad=[r for r in points if abs(r[2]-r[3])>EPS]
    worst=max(abs(r[2]-r[3]) for r in points)
    binary_bad=sum(bool(abs(flow[t]-law(pressure[t],d))>EPS) for t in range(60,3600))
    balance=[b[7]-a[7]-(a[8]-a[9])/1000 for a,b in zip(samples,samples[1:])]
    peak=max(abs(r[2]-r[6]) for r in points)
    report=dict(solved=True,version=edition.value,base_demand_lps=d,accuracy=setting,
                invalid_direct=len(bad),invalid_binary=binary_bad,one_step_failures=sum(r[4]==1 for r in bad),
                minimum_iterations=min(r[4] for r in points),maximum_iterations=max(r[4] for r in points),
                worst_pda_lps=worst,peak_junction_lps=peak,
                peak_tank_step_m3=max(map(abs,balance)),tank_residual_m3=math.fsum(balance),
                volume_range_m3=[min(r[7] for r in samples),max(r[7] for r in samples)],
                peak_direct_vs_binary_lps=max(abs(flow[t]-r[2]) for t,r in enumerate(samples)),
                volume_unmet_L=math.fsum(bins),alarms=episodes(active),raw=digest(dest/'states.csv'),
                binary=digest(dest/'hydraulic.bin'),matches_original_binary=digest(dest/'hydraulic.bin')==digest(old/'hydraulic.bin'))
    report['diagnostic_ok']=bool(not bad and not binary_bad and peak<=EPS and
        report['peak_tank_step_m3']<=LIMITS['tank_step_m3'] and abs(report['tank_residual_m3'])<=LIMITS['stock_m3'])
    save(dest/'result.json',report)
    return report,bins,active


def main(folder):
    folder=folder.resolve()
    check(folder.parent==BASE and folder.name.startswith('versions') and
          folder.name.isidentifier() and not folder.exists(),'Fresh version comparison only')
    plan,hashes=register(folder)
    results=[]
    for variant in ARMS:
        dll=folder/(variant+'.dll')
        check(digest(dll)==hashes[variant],'Changed DLL')
        lib=ctypes.WinDLL(str(dll))
        for setting in OPTIONS:
            for cell in plan['cases']:
                result=dict(variant=variant,setting=setting,cell=cell)
                outputs={}
                for arm in plan['arms']:
                    try:
                        report,loss,alarms=one(folder,lib,variant,cell,arm,setting)
                        result[arm]=report
                        outputs[arm]=loss,alarms
                    except Exception as exc:
                        result[arm]=dict(solved=False,reason=repr(exc))
                if len(outputs)==2:
                    (base,_),(treated,on)=outputs['reference'],outputs['case']
                    diff=[b-a for a,b in zip(base,treated,strict=True)]
                    result.update(extra_L=math.fsum(diff), first_bin=next(
                        (60+10*i for i,d in enumerate(diff) if d>=.1),None),
                        effect_blocks=sum(d>=.1 for d in diff),
                        active_s=sum(sum(on[60+10*i:70+10*i]) for i,d in enumerate(diff) if d>=.1),
                        recovery=next((60+i*10 for i in range(174,len(diff)-1)
                                       if max(diff[i:i+2])<.1),None))
                results.append(result)
                save(folder/variant/setting/cell/'pair.json',result)
            print(variant,setting,'solved',sum(r[k]['solved'] for r in results for k in plan['arms']),flush=True)
    check(plan==protocol(),'Changed inputs during replay')
    save(folder/'report.json',dict(freeze=digest(folder/'freeze.json'),builds=digest(folder/'builds.json'),
                                  results=results,admitted=False,formal_rank=None))


if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('folder',type=Path)
    main(args.parse_args().folder)
