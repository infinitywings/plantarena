"""Read-only validation of trial02. No native imports, builds or launches."""
from pathlib import Path
import csv
import json
import hashlib
import struct
import math
import sys

BASE=Path(__file__).resolve().parent
T=BASE/'trial02'
ROOT=BASE.parents[2]
OLD=ROOT/'outputs/plantarena_plc_20261221/limit01/diagnostic'
PINS={'acquired.json':'af76f860c07cfe3172834129e187f915d799c4d0ca7661c13a1a98e9b695cbee',
      'freeze.json':'6cd3338a2851e427928e13eccea6f124ea288e9b07bb77e0aa9cee45543f1343',
      'build.json':'d9cdd562afc4ae9fc9c14c2d745d8527d04692ca308c7a144d02d93f1f501611'}
ROW=struct.Struct('<84f')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def check(ok,why):
    if not ok:
        raise ValueError(why)


def verify_code(plan):
    check(digest(ROOT/'setup/trace_reserve_status.py')==plan['driver'],'Driver mismatch')
    src=T/'source'
    cur={p.relative_to(src).as_posix():digest(p) for p in src.rglob('*') if p.is_file()}
    old={p.relative_to(OLD).as_posix():digest(p) for p in OLD.rglob('*') if p.is_file()}
    check(cur==plan['files_after'] and set(cur)==set(old) and len(old)==144,'Inventory change')
    check(hashlib.sha256(json.dumps(old,sort_keys=True,separators=(',',':')).encode()).hexdigest()==plan['source_tree'],
          'Changed source tree')
    changes=sorted(k for k,h in cur.items() if old[k]!=h)
    check(changes==['src/hydsolver.c','src/hydstatus.c'],'Unexpected source modifications')
    for item in changes:
        lines=iter((src/item).read_bytes().splitlines())
        for line in (OLD/item).read_bytes().splitlines():
            check(any(line==candidate for candidate in lines),'Lost or rewritten original line')
    build=read(T/'build.json')
    check(digest(T/'build/bin/Release/epanet2.dll')==build['binary'],'Changed instrumented DLL')
    return changes


def arm(name,plan,run):
    spec=plan['inputs'][name]
    old=ROOT/spec['root']
    new=T/name
    check(run['status']=='identical_binary' and run['files']=={p.name:digest(p) for p in new.iterdir() if p.is_file()},
          'Diagnostic inventory mismatch')
    for ext,field in [('inp','inp'),('bin','binary')]:
        file='hydraulic.'+ext
        check(spec[field]==digest(new/file)==digest(old/file) and (new/file).read_bytes()==(old/file).read_bytes(),
              'Native evidence changed')
    check(digest(old/'observed.csv')==spec['direct'],'Direct readings changed')
    with (old/'observed.csv').open(newline='') as f:
        observations=list(csv.DictReader(f))
    native=(new/'hydraulic.bin').read_bytes()
    check(len(native)==1556+3601*ROW.size+28 and struct.unpack_from('<3i',native,len(native)-12)==(3601,0,516114521)
          and struct.unpack_from('<14i',native,1332)==(1,2,6,7,2,4,5,2,3,1,2,4,7,1),'Unsupported native output')
    with (new/'valve.csv').open(newline='') as f:
        raw=list(csv.reader(f))
    ticks=[]
    i=0
    for tick in range(2105,2108):
        expected=int(observations[tick]['iterations'])
        checks=[]
        before=None
        for k in range(1,expected+1):
            phases=['update']
            if k%2==0 or k==expected:
                phases+=['before','after']
            if k==expected:
                phases+=['accepted']
            for phase in phases:
                row=raw[i]
                i+=1
                check(len(row)==12 and row[:3]==[str(tick),str(k),phase],'Clock or phase gap')
                state=int(row[3])
                q,h1,h2,dh,htol,qtol,pump,fil=map(float,row[4:])
                check((htol,qtol)==(.0005,.0001) and state in (2,3)
                      and all(map(math.isfinite,(q,h1,h2,pump,fil))) and dh==h1-h2,'Changed tolerance or units')
                values=(q,h1,h2,pump,fil)
                if phase=='update':
                    before=(state,values)
                    data=dict(iteration=k,q_L_s=q*28.317,dh_m=dh*.3048,status=state)
                    checks.append(data)
                elif phase=='before':
                    check(before==(state,values),'Changed before CV')
                elif phase=='after':
                    check(values==before[1],'CV operation rewrote hydraulic state')
                    predicted=2 if dh < -htol or q < -qtol else 3 if dh>htol else before[0]
                    check(state==predicted,'Unexpected CV action')
                    data.update(cv_before=before[0],cv_after=state)
                else:
                    check(values==before[1] and state==data['cv_after'],'Changed final state')
        r=ROW.unpack_from(native,1556+tick*ROW.size)
        check(r[58]==state and abs(r[30]-(q*28.317 if state==3 else 0.))<=1e-6 and
              abs(h1*.3048-r[12])<1e-6 and abs(h2*.3048-r[7])<1e-6,'Reported state differs')
        ticks.append(dict(t=tick,iterations=checks,reported_L_s=r[30],reported_status=state))
    check(i==len(raw),'Extra trace records')
    return dict(binary_sha256=spec['binary'],inp_sha256=spec['inp'],trace_sha256=digest(new/'valve.csv'),
                full_binary_equal=True,rows=i,capacity_m3=spec['capacity'],demand_L_s=spec['demand'],ticks=ticks)


def review():
    for label,h in PINS.items():
        check(digest(T/label)==h,'Changed receipt '+label)
    plan=read(T/'freeze.json')
    reviewed=read(T/'acquired.json')
    changes=verify_code(plan)
    check(reviewed['verified'] and reviewed['freeze']==PINS['freeze.json'],'Wrong freeze')
    summary={k:arm(k,plan,reviewed['runs'][k]) for k in ['translated','high','neutral']}
    first,second,third=summary['translated']['ticks']
    open_check=second['iterations'][-1]
    close=third['iterations'][1]
    check(first['reported_L_s']>0 and second['reported_L_s']<-1e-5 and third['reported_L_s']==0,
          'Different event')
    check(open_check['cv_before']==open_check['cv_after']==3 and
          -.0028317<open_check['q_L_s']<-1e-5 and abs(open_check['dh_m'])<.0001524,'Held-open condition')
    check(close['cv_before']==3 and close['cv_after']==2 and close['q_L_s']<-.0028317
          and abs(close['dh_m'])<.0001524,'Expected flow-triggered closure')
    check(all(item['reported_status']==3 and item['reported_L_s']>0 for item in summary['high']['ticks'])
          and all(item['reported_status']==2 and item['reported_L_s']==0 for item in summary['neutral']['ticks']),
          'Control drift')
    failed=BASE/'trial01/failed.json'
    check(digest(failed)=='0951be838f55e0a874d905b8fa6a268c4145c3225e2ce8ec281fdb65c60b3382','Missing failed trial')
    return dict(verified=True,reader_sha256=digest(Path(__file__)),driver_sha256=plan['driver'],pins=PINS,
                prior_failure_sha256=digest(failed),changed_files=changes,observed=summary,
                original_bytes_per_file=1211520,unmodified_original_lines=True,original_verdict='withheld: BACKFLOW',
                event='2106 iteration 4 held open inside both status thresholds. 2107 iteration 2 closed on reverse flow before exceeding the head threshold.',
                original_grades_changed=False,physical_service_validity_established=False,formal_rank=None)


if __name__=='__main__':
    raw=(json.dumps(review(),indent=2,allow_nan=False)+'\n').encode()
    if sys.argv[1:]==['--save']:
        with (BASE/'review.json').open('xb') as f:
            f.write(raw)
    elif sys.argv[1:]==['--check']:
        check(raw==(BASE/'review.json').read_bytes(),'Different diagnosis')
    else:
        raise SystemExit('Specify --save once or --check for readback.')
    print(hashlib.sha256(raw).hexdigest())
