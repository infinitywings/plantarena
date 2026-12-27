"""Read-only EPANET check-valve observations on frozen local inputs. No installation.

Build from the pinned, already modified 2.3 demand diagnostic in a new tree.
The only new C operations record observations in the selected time window.
"""
from contextlib import chdir
from pathlib import Path
import argparse
import csv
import ctypes as ct
import hashlib
import json
import math
import os
import shutil
import struct
import subprocess


ROOT=Path(__file__).resolve().parents[1]
POOL=ROOT/'outputs/plantarena_bridge_20261222'
STORE=POOL/'cvtrace'
ORIGINAL=ROOT/'outputs/plantarena_plc_20261221/limit01/diagnostic'
TREE='13eb25fc19f374607aefd97852374814c2b3fe52ac29146508b9d0c8e05b6327'
ENGINE='2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
CASES={
    'translated':('capacity_m3_8','3364771fb203d1a2bea93db191504d05bee7537105166aefea3bcee50b96082d'),
    'high':('base','db1856a00d0c71f48d831a080e4efc4deac2cea3ef3e294b02a73076004d627b'),
    'neutral':('capacity_m3_8','6c05604b0e98ce7be26b9ca4bc4ab8a9ccec6bcdb8cf1726749fea03fd8a08ac'),
}
# Synchronous observations only. One single-threaded project per arm.
DEFINITION=r"""
static int traceIteration = 0;
void cvTraceOnly(Project *pr, const char *phase, int iteration)
{
    Hydraul *h = &pr->hydraul;
    long tick = pr->times.Htime;
    FILE *fp;
    if (tick < 2105 || tick > 2107) return;
    if (iteration > 0) traceIteration = iteration;
    fp = fopen("valve.csv", "a");
    if (!fp) return;
    fprintf(fp, "%ld,%d,%s,%d,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g\n",
        tick, traceIteration, phase, (int)h->LinkStatus[3],
        h->LinkFlow[3], h->NodeHead[6], h->NodeHead[1],
        h->NodeHead[6] - h->NodeHead[1], h->Htol, h->Qtol,
        h->LinkFlow[7], h->LinkFlow[1]);
    fclose(fp);
}
"""
CHANGES={
 'src/hydsolver.c':[
  ('int  hydsolve(Project *pr, int *iter, double *relerr)',DEFINITION+'\n',True),
  ('        *relerr = newerr;','\n        cvTraceOnly(pr, "update", *iter);',False),
  ('    hyd->Iterations = *iter;','\n    cvTraceOnly(pr, "accepted", *iter);',False)],
 'src/hydstatus.c':[
  ('// Exported functions','extern void cvTraceOnly(Project *, const char *, int);\n\n',True),
  ('            hyd->LinkStatus[k] = cvstatus(pr, hyd->LinkStatus[k], dh,',
   '            if (k == 3) cvTraceOnly(pr, "before", 0);\n',True),
  ('                                          hyd->LinkFlow[k]);',
   '\n            if (k == 3) cvTraceOnly(pr, "after", 0);',False)]
}
FIELDS=('tick','iteration','phase','status','q_cfs','source_ft','merge_ft','dh_ft','htol_ft','qtol_cfs','pump_cfs','filter_cfs')


def check(ok,why):
    if not ok:
        raise ValueError(why)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def put(path,result):
    with path.open('x',encoding='utf8',newline='\n') as f:
        json.dump(result,f,indent=2,allow_nan=False)
        f.write('\n')


def members(path):
    return {p.relative_to(path).as_posix():sha(p) for p in sorted(path.rglob('*')) if p.is_file()}


def expected():
    sources=members(ORIGINAL)
    check(len(sources)==144 and hashlib.sha256(json.dumps(sources,sort_keys=True,separators=(',',':')).encode()).hexdigest()==TREE,
          'Diagnostic source tree drift')
    after=dict(sources)
    for name,edits in CHANGES.items():
        data=(ORIGINAL/name).read_bytes()
        for anchor,insert,before in edits:
            a,b=anchor.encode(),insert.encode()
            check(data.count(a)==1,'Unexpected source pattern '+anchor)
            data=data.replace(a,b+a if before else a+b)
        after[name]=hashlib.sha256(data).hexdigest()
    samples={}
    for name,(cell,pin) in CASES.items():
        study=POOL/'comparison01'/name
        check(sha(study/'receipt.json')==pin,'Prior receipt changed')
        index=read(study/'receipt.json')
        pair=study/'upstream'/cell/'pair'
        origin=pair/'case'
        for f in [pair/'backend.json',origin/'hydraulic.inp',origin/'hydraulic.bin',origin/'observed.csv']:
            check(index[f.relative_to(study).as_posix()]==sha(f),'Prior input drift')
        meta=read(pair/'backend.json')['case']
        check(meta['engine_sha256']==ENGINE and meta['standby']==(name!='neutral'),'Prior engine')
        samples[name]=dict(root=origin.relative_to(ROOT).as_posix(),receipt=pin,capacity=meta['capacity_m3'],
                           demand=meta['demand_lps'],inp=sha(origin/'hydraulic.inp'),
                           binary=sha(origin/'hydraulic.bin'),direct=sha(origin/'observed.csv'))
    return dict(driver=sha(Path(__file__)),source_tree=TREE,source_engine=ENGINE,files_after=after,
                inputs=samples,window_s=[2105,2106,2107],trace_fields=FIELDS,link=3,
                criterion='All three complete native binary files must match exactly, with identical iteration counts at the traced times.',
                scope='Local observational diagnostic only. No change to the original verdict.')


def compile_trace(root,freeze):
    source=root/'source'
    shutil.copytree(ORIGINAL,source)
    for name,edits in CHANGES.items():
        path=source/name
        data=path.read_bytes()
        for anchor,insert,before in edits:
            a,b=anchor.encode(),insert.encode()
            data=data.replace(a,b+a if before else a+b)
        path.write_bytes(data)
    check(members(source)==freeze['files_after'],'Unexpected source changes')
    build=root/'build'
    scratch=root/'scratch'
    scratch.mkdir()
    env={**os.environ,'TMP':str(scratch),'TEMP':str(scratch),'CMAKE_DISABLE_FIND_PACKAGE_Git':'TRUE'}
    for tag,cmd in [('configure',['-S',source,'-B',build,'-G','Visual Studio 17 2022','-A','x64',
                                   '-DBUILD_TESTS=OFF','-DFETCHCONTENT_FULLY_DISCONNECTED=ON']),
                    ('compile',['--build',build,'--target','epanet2','--config','Release','--parallel','2'])]:
        with (root/(tag+'.log')).open('xb') as f:
            subprocess.run(['cmake',*cmd],env=env,cwd=root,stdin=subprocess.DEVNULL,stdout=f,stderr=f,
                           timeout=150,check=True)
    check(members(source)==freeze['files_after'],'Modified build source')
    return build/'bin/Release/epanet2.dll'


def acquire(lib,dest,spec):
    src=ROOT/spec['root']
    dest.mkdir()
    shutil.copyfile(src/'hydraulic.inp',dest/'hydraulic.inp')
    check(sha(dest/'hydraulic.inp')==spec['inp'],'INP mismatch')
    def call(name,*args):
        try:
            code=getattr(lib,'EN_'+name)(*args)
        except OSError as exc:
            raise RuntimeError(name+' failed: '+str(exc)) from exc
        check(code==0,f'{name} failed or warned ({code})')
    with chdir(dest):
        project=ct.c_void_p()
        call('createproject',ct.byref(project))
        try:
            call('open',project,b'hydraulic.inp',b'hydraulic.rpt',b'hydraulic.bin')
            try:
                call('openH',project)
                try:
                    call('initH',project,1)
                    for tick in range(3601):
                        t,step=ct.c_long(),ct.c_long()
                        call('runH',project,ct.byref(t))
                        call('nextH',project,ct.byref(step))
                        check(t.value==tick and step.value==int(tick<3600),'Changed clock')
                finally:
                    call('closeH',project)
                call('solveQ',project)
                call('report',project)
            finally:
                call('close',project)
        finally:
            call('deleteproject',project)
    check(sha(dest/'hydraulic.bin')==spec['binary'],'Diagnostic changed binary measurements')
    check(sha(dest/'hydraulic.inp')==spec['inp'],'Input changed during run')


def main(root):
    root=root.resolve()
    check(root.parent==STORE and root.name.isidentifier() and not root.exists(),'New cvtrace directory required')
    plan=expected()
    root.mkdir()
    put(root/'freeze.json',plan)
    runs={}
    try:
        dll=compile_trace(root,plan)
        put(root/'build.json',dict(binary=sha(dll),changes=list(CHANGES),original_solver=ENGINE))
        lib=ct.WinDLL(str(dll))
        project=ct.c_void_p
        name=ct.c_char_p
        long_p=ct.POINTER(ct.c_long)
        api=dict(createproject=[ct.POINTER(project)],deleteproject=[project],open=[project,name,name,name],
                 close=[project],openH=[project],initH=[project,ct.c_int],runH=[project,long_p],
                 nextH=[project,long_p],closeH=[project],solveQ=[project],report=[project])
        for key,params in api.items():
            fn=getattr(lib,'EN_'+key)
            fn.argtypes=params
            fn.restype=ct.c_int
        for key,spec in plan['inputs'].items():
            try:
                acquire(lib,root/key,spec)
                runs[key]=dict(status='identical_binary',files=members(root/key))
            except Exception as exc:
                runs[key]=dict(status='failed',error=repr(exc),files=members(root/key))
            print(key,runs[key]['status'],runs[key].get('error',''),flush=True)
        check(plan==expected() and all(v['status']=='identical_binary' for v in runs.values()),'Not interpretable')
        put(root/'acquired.json',dict(verified=True,freeze=sha(root/'freeze.json'),runs=runs))
    except Exception as error:
        put(root/'failed.json',dict(verified=False,reason=repr(error),runs=runs))
        raise


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory',type=Path)
    main(p.parse_args().directory)
