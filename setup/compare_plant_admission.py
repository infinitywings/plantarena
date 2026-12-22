"""Account for the matched QA reference and V3 commissioning stop at 400 s.

A fixed common prefix shows why the terminal and in-process counts differ.
Do not infer throughput or causal attribution to a single changed variable.
"""
import argparse
import gzip
import hashlib
from itertools import islice
import json
import math
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
REFERENCE=ROOT/'outputs/s1_release_20261221/trial01/short/run01/attempt_1'
CURRENT=ROOT/'outputs/plantarena_plc_20261221/plant01/short/run01/attempt_1'
ARCHIVE=ROOT/'docs/evidence/plantarena-qa-20261221/custody.json'
CURRENT_PIN='76fea51b6e27a55b4ef2fa03499a9f8bf33c5498b98fee135747e0a52f2087b6'
COUNT=5000
ISSUE=4000


def check(ok,reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def safe_exit(row,key):
    code=row['qw'][171+(key=='B')]
    return key+f'{code%1000-1:03d}' if code else None


def capture(folder):
    images=hashlib.sha256()
    seen={}
    received={}
    position={}
    stop_state={}
    active={}
    lastcommand={}
    with (folder/'quality_events.jsonl').open('rb') as stream:
        for raw in stream:
            event=json.loads(raw)
            if event['tick']>COUNT*60:
                break
            if event['event']=='grant':
                uid=event['item_id']
                check(uid not in seen,'Repeated wet grant')
                seen[uid]=event['tick']/600
    cutoff={}
    with (folder/'dry_plc_journal.jsonl').open('rb') as f, gzip.open(folder/'trace.delta.jsonl.gz') as rows:
        for n in range(1,COUNT+1):
            for j,block in enumerate('KCKCS'):
                raw=f.readline()
                dry=json.loads(raw)
                check(dry['block']==block and dry['tick']==60*n-(30 if j<2 else 0)
                      and dry['rebuilt_ok'] and not dry['mismatch'],'Dry sequence')
                images.update(raw)
            if n<ISSUE-1:
                continue
            if n==ISSUE-1:
                for _ in islice(rows,ISSUE-2):
                    pass
            raw=rows.readline()
            images.update(raw)
            index,_,_,row=json.loads(raw)
            check(index==n-1 and row['tick']==60*n and dry['qw'][366]==int(n>=ISSUE),'Different stop timing')
            if n==ISSUE:
                for uid in ('A006','B005','B006'):
                    body=row['items'][uid]
                    cutoff[uid]=dict(location=row['controller_locations'][uid],x_m=body['position_world_m'][0],
                                     support_N={k:f[2] for k,f in body['support_forces_N'].items() if f[2]>0})
                stop_state={lane:safe_exit(dry,lane) for lane in 'AB'}
            if n>=ISSUE:
                for lane,ix in [('A',74),('B',90)]:
                    key='EXT_'+lane
                    check(dry['ql'][ix]/2**40==row['commands_m_s'][key],'Drive mismatch')
                    if dry['ql'][ix]:
                        lastcommand[key]=n/10
                for uid in ('A006','B005','B006'):
                    x=row['items'][uid]['position_world_m'][0]
                    initial=cutoff[uid]['x_m']
                    position[uid]=max(position.get(uid,0.),abs(x-initial))
                    if uid in seen and n==round(seen[uid]*10) and n>=ISSUE:
                        check(row['controller_locations'][uid]=='FILL_'+uid[0] and
                              abs(x-3.15)<.015,'No supported fill station at grant')
                        received[uid]=dict(time_s=n/10,x_m=x)
    return dict(digest=images.hexdigest(),on_stop=cutoff,station=stop_state,post_stop_fill=received,
                max_displacement_after_issue=position,last_nonzero_external=lastcommand,
                grants=seen, started_by_cut=len(seen))


def compare():
    check(digest(CURRENT/'manifest.json')==CURRENT_PIN,'Changed V3 run')
    old=read(REFERENCE/'manifest.json')
    new=read(CURRENT/'manifest.json')
    check(old['plan']==new['plan'] and old['order_count']==new['order_count']==2
          and old['s1_quality_release']==new['s1_quality_release'],'Unmatched workload')
    for key in ('quality_events.jsonl','dry_plc_journal.jsonl'):
        check(digest(REFERENCE/key)==read(ARCHIVE)['input_sha256'][key],'Changed historical input')
    before,after=map(capture,(REFERENCE,CURRENT))
    check(before['started_by_cut']==14 and after['started_by_cut']==13 and
          set(before['grants'])-set(after['grants'])=={'B006'},'Wrong fixed-cut difference')
    check(after['on_stop']['B006']['location']=='EXT_B' and
          after['on_stop']['B006']['support_N'].get('EXT_B',0)>.25 and
          after['max_displacement_after_issue']['B006']<.002 and
          'EXT_B' not in after['last_nonzero_external'],'No evidence of held admission')
    check({uid:v['location'] for uid,v in after['on_stop'].items()}==
          {'A006':'IN_A','B005':'IN_B','B006':'EXT_B'} and set(after['post_stop_fill'])=={'A006','B005'},
          'Claimed work in process was not already admitted')
    return dict(verified=True,scope='Physical positions, admission and grants through 500 s only.',
                source=digest(Path(__file__)),issue_s=ISSUE/10,through_s=COUNT/10,reference=before,current=after,
                shift_s={k:round(v-before['grants'][k],5) for k,v in after['grants'].items()},
                whole_testbed_qualified=False,customer_released=[],formal_rank=None)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True,type=Path)
    a=p.parse_args()
    with a.output.open('x',encoding='utf8',newline='\n') as f:
        try:
            result=compare()
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc)),f)
            raise
        json.dump(result,f,indent=2,allow_nan=False)
        f.write('\n')
    print(result['shift_s'])
