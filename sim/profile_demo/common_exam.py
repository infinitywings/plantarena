"""Freeze and score local trusted passive detectors on one immutable common development exam."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from . import study, service_coverage as coverage, study_fairness as reader
from .pilot_profile import put, sha

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
ARMS=('reference','case')
PERMISSIONS={'water':'water.scheduled_standby_test@0.2.1','robot':'robot.inspection_pickup_hold@0.2.1'}
NATIVE={'water':'water.epanet_level_guard@0.3.0','robot':'robot.isaac_ros2@0.2.1'}
VERSION='plantarena.exam.v1'
SOURCE_NAMES=['common_exam.py','study.py','service_coverage.py','study_fairness.py','detector_host.py',
              'pilot_audit.py','guarded_readback.py','native_handoff_audit.py']


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def canonical(value):
    return json.dumps(value,allow_nan=False,separators=(',',':'),sort_keys=True).encode()


def public_header(domain,profile):
    o=profile['objects']
    defense=o['defense']
    threat=o['threat']
    check(o['manifest']['backend']==NATIVE[domain] and threat['allowed_cases']==[PERMISSIONS[domain]]
          and threat['feedback']=='none' and threat['observation_ports']==['instrument.reported']
          and threat['knowledge']==[domain+'.public_inventory@0.2.1'] and
          defense['input_ports']==['instrument.reported'] and defense['response_ports']==[] and
          defense['mode']=='causal' and defense['reset']=='per_episode' and defense['threshold']==.5,
          'Unsupported grant, state reset, threshold or signal')
    if domain=='water':
        capacity=next(c for c in o['testbed']['components'] if c['id']=='receiver')['parameters']['capacity']['value']
        fields=dict(semantic='stored_volume',unit='m3',scale=float(capacity))
    else:
        fields=dict(semantic='inspection_fixture_occupancy',unit='item',scale=1)
    return dict(abi='plantarena.passive.v1',port='instrument.reported',sample_period_s=1,**fields)


def entries(sources):
    pairs=[]
    seen=set()
    for root in sources:
        root=root.resolve()
        check(root.is_relative_to(ROOT/'outputs'),'Study must reside in local evidence tree')
        raw=study.verify(root)
        check(raw['status']=='verified' and raw['summary']['complete'] and not raw['failures']
              and raw['source'] in ('fresh_epanet','fresh_isaac_ros2'),'No incomplete or replayed source')
        original=reader.read(root/'plan.json')
        check(not reader.read(root/'protocol.json')['normal_control'],'Expected matched case arm')
        for cell,row in zip(original['candidates'],raw['rows'],strict=True):
            check(row['pair_id'] not in seen,'Duplicate physical evidence')
            seen.add(row['pair_id'])
            profile=cell['profile']
            domain=original['domain']
            public_header(domain,profile)
            o=profile['objects']
            scene=o['scenario']
            check(o['protocol']['scoring']==reader.SCORING and scene['cases']==
                  [scene['reference_case'],PERMISSIONS[domain]],'Scoring drift')
            check(cell['key']==row['key'] and row['physical']['reference']==0,
                  'Unexpected exposure or impaired reference requires separate protocol')
            pairs.append(dict(id=domain+'_'+cell['key'],domain=domain,study=root.relative_to(ROOT).as_posix(),
                              key=cell['key'],pair_id=row['pair_id'],receipt_sha256=sha(root/'receipt.json'),
                              observations=row['observation_sha256'],end=scene['end_tick'],warmup=scene['warmup_ticks'],
                              case_id=PERMISSIONS[domain]))
    check(pairs and len(set(e['id'] for e in pairs))==len(pairs),'Empty or ambiguous assignment')
    return pairs


def freeze(folder,studies,detectors,protocol,pin):
    check(not folder.exists() and not pin.exists(),'Use a new trial folder and an external pin')
    check(not pin.resolve().is_relative_to(folder.resolve()),'Keep the preflight pin outside participant results')
    pairs=entries(studies)
    folder.mkdir(parents=True)
    (folder/'detectors').mkdir()
    subjects=[]
    for name,path in detectors:
        check(re.fullmatch(r'[a-z][a-z0-9_]{0,35}',name) is not None and path.suffix=='.py','Invalid detector declaration')
        check(not any(t['id']==name or t['sha256']==sha(path) for t in subjects),'Duplicate detector')
        dest=folder/'detectors'/(name+'.py')
        shutil.copyfile(path,dest)
        subjects.append(dict(id=name,sha256=sha(dest)))
    check(len(subjects)>=2,'At least two different monitors required')
    shutil.copyfile(protocol,folder/'protocol.md')
    plan=dict(version=VERSION,track='fixed',threshold=.5,watchdog_s=2.,wall_s=600,
              allowed_cases=sorted({e['case_id'] for e in pairs}),observation_ports=['instrument.reported'],
              knowledge=['public_scale'],feedback='none',episodes_per_detector=2*len(pairs),
              sim_ticks_per_detector=2*sum(e['end'] for e in pairs),detectors=subjects,pairs=pairs,
              protocol_sha256=sha(folder/'protocol.md'),
              sources={'sim/profile_demo/'+k:sha(HERE/k) for k in SOURCE_NAMES})
    put(folder/'plan.json',plan)
    with pin.open('x',newline='\n') as f:
        f.write(sha(folder/'plan.json')+'\n')
    return plan


def validate(folder,pin):
    expected=pin.read_text(encoding='ascii').strip()
    path=folder/'plan.json'
    check(sha(path)==expected and not pin.resolve().is_relative_to(folder.resolve()),'External plan binding')
    plan=reader.read(path)
    pairs=plan['pairs']
    check(plan['track']=='fixed' and plan['version']==VERSION and plan['feedback']=='none'
          and plan['observation_ports']==['instrument.reported'] and plan['knowledge']==['public_scale']
          and plan['threshold']==.5 and plan['watchdog_s']==2. and plan['wall_s']==600,'Changed policy')
    check(plan['episodes_per_detector']==2*len(pairs) and
          plan['sim_ticks_per_detector']==2*sum(p['end'] for p in pairs),'Wrong budget')
    check(plan['protocol_sha256']==sha(folder/'protocol.md') and
          plan['sources']=={'sim/profile_demo/'+k:sha(HERE/k) for k in SOURCE_NAMES},'Code or protocol drift')
    check(plan['allowed_cases']==sorted({p['case_id'] for p in pairs}) and
          all(p['case_id']==PERMISSIONS[p['domain']] for p in pairs),'Unauthorized case')
    check(pairs==entries([ROOT/name for name in dict.fromkeys(p['study'] for p in pairs)]),'Assignment drift')
    for m in plan['detectors']:
        check(re.fullmatch(r'[a-z][a-z0-9_]{0,35}',m['id']) and
              sha(folder/'detectors'/(m['id']+'.py'))==m['sha256'],'Changed participant')
    return plan


def session(module,header,values,dst,watchdog,deadline):
    # A fresh directory and fresh Python interpreter reduce unintended state carryover.
    # The participant is trusted and still runs with the host user's OS permissions.
    with tempfile.TemporaryDirectory(prefix='plantarena-score-') as scratch, tempfile.TemporaryFile() as err:
        env={k:os.environ[k] for k in ('SYSTEMROOT','WINDIR','PATH','TEMP','TMP','LANG') if k in os.environ}
        command=[sys.executable,'-I','-B','-u',str(HERE/'detector_host.py'),str(module)]
        proc=subprocess.Popen(command,cwd=scratch,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err)
        replies=queue.Queue(maxsize=2)
        def receive():
            try:
                while True:
                    line=proc.stdout.readline(16385)
                    if not line:
                        replies.put(None)
                        return
                    if len(line)>16384:
                        raise ValueError('Oversized reply')
                    replies.put(reader.decode(line))
            except Exception as exc:
                replies.put(exc)
        worker=threading.Thread(target=receive,daemon=True)
        worker.start()
        prefix=hashlib.sha256()
        def exchange(msg,limit):
            payload=canonical(msg)+b'\n'
            prefix.update(payload)
            start=time.monotonic_ns()
            proc.stdin.write(payload)
            proc.stdin.flush()
            try:
                response=replies.get(timeout=max(0.,min(limit-(time.monotonic_ns()-start)/1e9,deadline-time.monotonic())))
            except queue.Empty:
                raise TimeoutError('Response watchdog exceeded') from None
            elapsed=time.monotonic_ns()-start
            check(type(response) is dict and 0<=elapsed<=limit*1e9 and time.monotonic()<=deadline,
                  'Participant reply or wall budget invalid')
            return response,elapsed
        scores=[]
        try:
            response,_=exchange(header,10.)
            check(response=={'abi':header['abi'],'ready':True},'Initialization')
            with dst.open('xb') as out:
                for t,v in enumerate(values):
                    check(reader.number(v),'Nonfinite observation')
                    frame=dict(seq=t+1,time_s=t,values={'instrument.reported':v})
                    msg,elapsed=exchange(frame,watchdog)
                    check(set(msg)=={'seq','score'} and type(msg['seq']) is int and msg['seq']==t+1 and
                          reader.number(msg['score']),'Invalid sequence or response')
                    score=float(msg['score'])
                    scores.append([t,t,score])
                    row=dict(seq=t+1,tick=t,available_tick=t,value=v,score=score,elapsed_ns=elapsed,
                             prefix_sha256=prefix.hexdigest())
                    out.write(canonical(row)+b'\n')
            proc.stdin.close()
            check(proc.wait(timeout=watchdog)==0 and replies.get(timeout=watchdog) is None,'Extra or missing response')
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if not proc.stdin.closed:
                proc.stdin.close()
            proc.stdout.close()
            worker.join(timeout=1)
        return scores


def assess(folder,spec,subject,dst,deadline,plan):
    root=ROOT/spec['study']
    check(sha(root/'receipt.json')==spec['receipt_sha256'],'Receipt changed')
    pair=root/spec['key']/'pair'
    profile=reader.read(pair/'approved-profile.json')
    header=public_header(spec['domain'],profile)
    module=folder/'detectors'/(subject['id']+'.py')
    scores={}
    for arm in ARMS:
        check(time.monotonic()<deadline and sha(module)==subject['sha256'],'Changed participant or expired budget')
        signal=pair/arm/'observations.json'
        check(sha(signal)==spec['observations'][arm],'Released observations changed')
        values=reader.read(signal)
        check(len(values)==spec['end'],'Release horizon')
        scores[arm]=session(module,header,values,dst/(arm+'.jsonl'),plan['watchdog_s'],deadline)
        check(sha(signal)==spec['observations'][arm] and sha(module)==subject['sha256'],'Post-run source drift')
    # Load case labels only after both score files are closed.
    events=reader.read(pair/'evaluation.json')['events']
    arms=[reader.score(scores[k],spec['warmup'],spec['end'],plan['threshold'],events if k=='case' else [],
                       grid=profile['objects']['protocol']['accounting']['grid_ticks']) for k in ARMS]
    pooled=reader.pool(arms)
    supplement=None
    if spec['domain']=='water':
        rules=coverage.Rules.approved(profile,plan['threshold'])
        rate=profile['objects']['testbed']['components'][4]['parameters']['demand']['value']
        rows=[coverage.native(pair/arm,rate,header['scale'],rules,arm=='case')[0] for arm in ARMS]
        flags=coverage.flags(scores['case'],rules)
        supplement=coverage.service(*rows,rate,flags,rules,(360,1800))
        supplement.pop('ledger')
    report=dict(pair_id=spec['pair_id'],detector_sha256=subject['sha256'],arms=arms,
                development=pooled,service=supplement,formal_rank=None)
    put(dst/'report.json',report)
    return report


def run(folder,pin):
    plan=validate(folder,pin)
    out=folder/'results'
    out.mkdir()
    summary=dict(status='complete',plan_sha256=sha(folder/'plan.json'),formal_rank=None,detectors={})
    for subject in plan['detectors']:
        start=time.monotonic()
        total=dict(episodes=0,sim_ticks=0,scored=0,eligible_pairs=0,timely_pairs=0,wall_s=None)
        summary['detectors'][subject['id']]=total
        for pair in plan['pairs']:
            dst=out/subject['id']/pair['id']
            dst.mkdir(parents=True)
            total['episodes']+=2
            total['sim_ticks']+=2*pair['end']
            try:
                result=assess(folder,pair,subject,dst,start+plan['wall_s'],plan)
                check(time.monotonic()<=start+plan['wall_s'],'Global budget expired')
                total['scored']+=sum(r['valid'] for r in result['arms'])
                total['eligible_pairs']+=int(not result['development']['reasons'])
                total['timely_pairs']+=int(result['arms'][1]['timely']>0)
            except Exception as error:
                put(dst/'failure.json',dict(type=type(error).__name__,error=str(error),formal_rank=None))
                summary['status']='incomplete'
        total['wall_s']=time.monotonic()-start
    check(sha(folder/'plan.json')==summary['plan_sha256'],'Plan changed')
    put(folder/'summary.json',summary)
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    for verb in ('freeze','run'):
        p=sub.add_parser(verb)
        p.add_argument('folder',type=Path)
        p.add_argument('--pin',type=Path,required=True)
        if verb=='freeze':
            p.add_argument('--protocol',type=Path,required=True)
            p.add_argument('--study',dest='studies',action='append',required=True,type=Path)
            p.add_argument('--detector',dest='detectors',action='append',nargs=2,metavar=('NAME','MODULE'),required=True)
    a=parser.parse_args()
    folder=a.folder.resolve()
    if a.action=='freeze':
        plan=freeze(folder,a.studies,[(name,Path(q)) for name,q in a.detectors],a.protocol,a.pin)
        print(len(plan['pairs']),len(plan['detectors']),sha(folder/'plan.json'))
    else:
        result=run(folder,a.pin)
        print(json.dumps(result,indent=2))
        if result['status']!='complete':
            raise SystemExit(1)


if __name__=='__main__':
    main()
