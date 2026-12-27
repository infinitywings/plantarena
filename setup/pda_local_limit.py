"""Isolated EPANET 2.3 demand convergence criterion study on two archived input panels.

Do not install the diagnostic library. Only the demand convergence threshold
changes. The deficit-reporting threshold and all model and judge inputs stay fixed.
"""
from pathlib import Path
import argparse
import ctypes
import math
import os
import shutil
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import pda_version_trial as prior
import pda_guest_trial as guest
from check_pda_convergence import BASE, PARENT, check, digest, protocol, read, save

PIN='b4eeb37f3cb38680d71a345e1340919f6fc4b4460833d7313b8929e3e540dff3'
OLD=b'if (fabs(q - hyd->DemandFlow[i]) > QTOL)'
NEW=b'if (fabs(q - hyd->DemandFlow[i]) > 1.0e-5)'
GUEST_PIN='ce60cce9872850b2fd0873bfaaede4eb779cc518c852c305720b51aef0ee77c2'
PILOT_PIN='c3d97a43ada6d60c10ed16ee24c7fb1d4297e9aead2f87d6ee02f55fe31e6587'


def amended(src):
    check(src.count(OLD)==1,'Missing convergence predicate')
    return src.replace(OLD,NEW)


def design():
    root=prior.SOURCE/'v2.3'
    check(digest(root/'src/hydsolver.c')==PIN,'Unknown 2.3 solver')
    check(subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()==
          prior.VERSIONS['2.3'] and not subprocess.check_output(['git','-C',str(root),'status','--porcelain']),
          'Release tree modified')
    check(digest(guest.LIBS/'report.json')==PILOT_PIN and digest(BASE/'guest_pda01/report.json')==GUEST_PIN,
          'Original panel changed')
    return dict(mode='Diagnostic only. No installation or replacement of archived metrics.',
                source=prior.VERSIONS['2.3'],original_file=PIN,
                sources={p.name:digest(p) for p in (Path(__file__),Path(prior.__file__),Path(guest.__file__))},
                change='Reduce only the customer flow convergence test from 1e-4 to 1e-5 cfs.',
                threshold_lps=.00028317, criterion_lps=.001,
                source_panel=protocol(), guest_panel=guest.freeze(), settings=prior.OPTIONS,
                controls='Repeat the unmodified 2.3 reference and 2.2 minimum-two outcomes from fixed receipts.',
                comparisons=[PILOT_PIN,GUEST_PIN], units='litres, seconds, metres',eligible_for_ranking=False)


def build(folder):
    original=prior.SOURCE/'v2.3'
    copy=folder/'diagnostic'
    shutil.copytree(original,copy,ignore=shutil.ignore_patterns('.git'))
    path=copy/'src/hydsolver.c'
    path.write_bytes(amended(path.read_bytes()))
    def inventory(root):
        return {p.relative_to(root).as_posix():digest(p) for p in root.rglob('*')
                if '.git' not in p.parts and p.is_file()}
    a,b=inventory(original),inventory(copy)
    check(a.keys()==b.keys() and [k for k in a if a[k]!=b[k]]==['src/hydsolver.c'],'Uncontrolled change')
    output=folder/'build'
    for name,args in [('configure',['-S',str(copy),'-B',str(output),'-G','Visual Studio 17 2022',
                                   '-A','x64','-DBUILD_TESTS=OFF']),
                      ('build',['--build',str(output),'--target','epanet2','--config','Release','--parallel','2'])]:
        with (folder/(name+'.log')).open('xb') as log:
            subprocess.run(['cmake',*args],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=200)
    library=output/'bin/Release/epanet2.dll'
    save(folder/'build.json',dict(modified=digest(path),binary=digest(library),source_files=len(a)))
    return library


def contrast(now, ref):
    return dict(extra_L=now['extra_L']-ref['extra_L'],same_onset=now['first_bin']==ref['first_bin'],
                same_affected_blocks=now['effect_blocks']==ref['effect_blocks'],
                same_alarm_overlap=now['active_s']==ref['active_s'])


def graph(folder, lib, cell, setting):
    result=dict(cell=cell, setting=setting)
    measured={}
    for arm in ('reference','case'):
        try:
            report,bins,active=prior.one(folder,lib,'original_23',cell,arm,setting)
            result[arm]=report
            measured[arm]=bins
        except Exception as exc:
            result[arm]=dict(solved=False,reason=repr(exc))
    if len(measured)==2:
        diff=[b-a for a,b in zip(measured['reference'],measured['case'],strict=True)]
        affected=[i for i,x in enumerate(diff) if x>=.1]
        result.update(extra_L=math.fsum(diff),first_bin=60+10*affected[0] if affected else None,
                      effect_blocks=len(affected),active_s=sum(sum(active[60+i*10:70+i*10]) for i in affected))
        for row in read(guest.LIBS/'report.json')['results']:
            if row['cell']==cell and row['setting']==setting and row['variant'] in ('original_23','min_two_22'):
                result['versus_'+row['variant']]=contrast(result,row)
    return result


def guest_pair(folder, library, cell, role):
    name='original_23'
    result=dict(cell=cell,role=role)
    series={}
    for arm in ('reference','case'):
        dest=folder/'guest'/cell/role/arm
        source=guest.GUEST/role/cell/'pair'/arm
        try:
            # Use the fixed guest reader and explicitly select this isolated copy.
            # It resolves its library from LIBS and verifies the bytes on every load.
            previous=guest.LIBS
            try:
                guest.LIBS=folder
                report,flags,flow=guest.acquire(dest,name,source,guest.CASES[cell],digest(library))
            finally:
                guest.LIBS=previous
            result[arm]=report
            series[arm]=flow
        except Exception as exc:
            result[arm]=dict(failed=repr(exc))
    if len(series)==2:
        result['service']=guest.metrics(series['reference'],series['case'],flags)
    return result


def run(folder):
    folder=folder.resolve()
    check(folder.parent==BASE and folder.name.startswith('limit') and folder.name.isidentifier()
          and not folder.exists(),'Fresh folder required')
    frozen=design()
    folder.mkdir()
    save(folder/'protocol.json',frozen)
    try:
        path=build(folder)
        library=folder/'original_23.dll'
        shutil.copyfile(path,library)
        lib=ctypes.WinDLL(str(library))
        trials=[graph(folder,lib,cell,setting) for cell in frozen['source_panel']['cases'] for setting in prior.OPTIONS]
        guests=[guest_pair(folder,library,cell,role) for cell in guest.CASES for role in guest.INPUTS]
        check(design()==frozen and digest(library)==read(folder/'build.json')['binary'],'Changed inputs')
        count=sum('extra_L' in r for r in trials)+sum('service' in r for r in guests)
        check_all=bool(count==18 and all(r[a]['diagnostic_ok'] for r in trials for a in ('reference','case'))
                       and all(r[a]['outside']==0 for r in guests for a in ('reference','case')))
        save(folder/'report.json',dict(scope='Modified EPANET 2.3 isolated experiment. Never the official runtime.',
            binary=digest(library),freeze=digest(folder/'protocol.json'),alias=name_note(),
            graph=trials,guest=guests,complete_pairs=count,diagnostic_passed=check_all,
            physical_service_validity_established=False,admitted=False,formal_rank=None))
        print('Complete pairs',count,'screen passed',check_all)
    except Exception as exc:
        save(folder/'failure.json',dict(verified=False,reason=repr(exc)))
        raise


def name_note():
    return 'original_23 is the inherited driver selector for API version 20300. All results here use the locally modified binary.'


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    run(p.parse_args().folder)
