"""Verify the local OpenPLC cold restart without launching any native runtime."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import collector_restart_review as history

ROOT,BASE,read,sha,check = history.ROOT,history.D,history.read,history.sha,history.check
SPLIT,END=29613,29737
DRIVER='e6a7b6cfc63d0b70c6b6728abe69677536a079e4f9f7590e3d7f319fc4848344'
PARSER='771a4895528f61419c9b552614212a1a90240b2469ac05886616b814106a556e'
LAUNCHER='412efa07fe953b0aebc0fe6ee0ae35f3d8e308ea639d16bf6040ef4697628191'
BUILD='d6bbb9d63158fa3e33dff32f25e72cbb53f4249722d5143ef696fc3166fe7895'


def runtime(folder):
    check(sha(folder/'build_receipt.json')==BUILD and read(folder/'exit.json')=={'runtime_exit':0},
          'Wrong build or shutdown')
    ready=read(folder/'ready.json')
    check(ready['runtime_revision']==read(folder/'build_receipt.json')['runtime_revision']
          and ready['port']==15205 and ready['pid']>0,'Malformed startup')
    for name in ['build/libplc_plant.so','build/cps_wet.so','build/cps_modbus.so','plugins.conf']:
        check(sha(folder/name)==sha(BASE/'build02'/name),'Different executable')
    log=(folder/'runtime.log').read_text(encoding='utf8')
    check(log.count('PLC State: RUNNING')==log.count('PLC State: STOPPED')==1 and
          log.index('PLC State: RUNNING')<log.index('PLC State: STOPPED') and
          '[CPS_WET_IO] Modbus/TCP loopback:15206' in log,'Missing interval')
    messages=Counter(line.split('[ERROR] ',1)[1] for line in log.splitlines() if '[ERROR] ' in line)
    return dict(pid=ready['pid'],log_sha256=sha(folder/'runtime.log'),diagnostics=dict(messages))


def compare(observed,expected,previous,reconnected):
    keys={'seq','tick','qw','ql'}|({'received_after_reconnect'} if reconnected else {'begin_ns','end_ns'})
    check(set(observed)==keys and all(type(observed[k]) is int for k in ('seq','tick')),'Wrong fields')
    for name,size,bits,signed in (('qw',122,16,False),('ql',21,64,True)):
        history.v1.validate_words(observed[name],size,bits,signed)
    check(all(observed[k]==expected[k] for k in ('seq','tick','qw','ql')),
          'Output differs at '+str(expected['tick']))
    if reconnected:
        check(observed['received_after_reconnect'] is True and observed['tick']==SPLIT,'Wrong reconnect')
        return previous
    check(type(observed['begin_ns']) is type(observed['end_ns']) is int and
          previous<=observed['begin_ns']<observed['end_ns'],'Overlapping calls')
    return observed['end_ns']


def series(path,expected):
    last=0
    count=0
    digest=hashlib.sha256()
    for obs,ref in zip(history.records(path),expected,strict=True):
        last=compare(obs,ref,last,ref['tick']==SPLIT)
        digest.update(json.dumps([obs[k] for k in ('tick','seq','qw','ql')],separators=(',',':')).encode()+b'\n')
        count+=1
    return dict(images=count,output_sha256=digest.hexdigest(),words=143*count)


def audit(root):
    root=root.resolve()
    check(root.parent==BASE and sha(Path(history.__file__))==PARSER and
          sha(ROOT/'setup/restart_collector_plc.py')==DRIVER and
          sha(ROOT/'setup/launch_collector_restart.ps1')==LAUNCHER,'Changed code')
    plan=read(root/'contract.json')
    check(plan['script']==DRIVER and plan['review']==PARSER and plan['launcher']==LAUNCHER and
          plan['build']==BUILD and plan['source']==history.RECEIPTS['recovery'] and plan['arm']=='recovery'
          and plan['stop_before']==SPLIT and plan['replay_ticks']==[1,SPLIT-1] and plan['completion']==END
          and plan['physical_events_issued']==plan['actual_new_physical_pairs']==0 and
          plan['controller_only'] is True and plan['whole_testbed_qualified'] is False,'Contract drift')
    result=read(root/'result.json')
    files={p.relative_to(root).as_posix():sha(p) for p in root.rglob('*') if p.is_file() and p!=root/'result.json'}
    check(result['files']==files and result['verified'] is True and result['unchanged_images'] is True and
          'failure' not in result and result['customer_release'] is result['whole_testbed_qualified'] is False,
          'Incomplete run or inventory')
    before,after=runtime(root/'before'),runtime(root/'after')
    check(before['pid']!=after['pid'],'Controller identity did not change')
    data,metadata=history.validated_data('recovery')
    prefix=series(root/'original.jsonl',map(history.v1.decode,data[:SPLIT-1]))
    restore=series(root/'redrive.jsonl',map(history.v1.decode,data[:SPLIT-1]))
    tail=series(root/'suffix.jsonl',map(history.v1.decode,data[SPLIT-1:]))
    check(prefix==restore and prefix['images']==result['redriven']==29612 and
          tail['images']==result['suffix']==125 and result['logical_scans']==END and
          result['application_writes']==END+SPLIT-1 and result['before_exit']==result['after_exit']==0 and
          result['physical_events_issued']==0 and result['first_permit']==metadata['permit_scan']==388,
          'Incorrect interval count or process outcome')
    check(result['restored']==result['checkpoint']==dict(tick=29612,seq=29612,phase=7,drain=0,permission=0)
          and result['resumed']==dict(tick=29613,seq=29613,phase=5,drain=1,permission=0)
          and result['last']==dict(tick=END,seq=END,phase=6,drain=0,permission=1),'Boundary mismatch')
    resumed=result['reconnect']
    check(resumed['retained_acks']==dict(dry=0,wet=SPLIT) and
          resumed['journal_length']==resumed['retained_prefix']==SPLIT-1 and
          resumed['re_driven']==resumed['re_driven_mismatches']==0 and
          resumed['inflight']==dict(channel='wet',seq=SPLIT,already_applied=True),'Duplicate execution')
    return dict(verified=True,reader=sha(Path(__file__)),result=sha(root/'result.json'),
                prefix=prefix,redrive=restore,suffix=tail,checkpoint=result['checkpoint'],
                resumed=result['resumed'],final=result['last'],runtime_before=before,runtime_after=after,
                acknowledgement_reused=True,application_writes=result['application_writes'],
                logical_images=END,physical_events_issued=0,actual_new_physical_pairs=0,
                scope='Isolated V2 wet PLC restart and acknowledgement recovery on recorded inputs.',
                whole_testbed_qualified=False,customer_release=False,formal_rank=None)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--output',required=True,type=Path)
    a=p.parse_args()
    check(a.output.resolve().parent==BASE,'Save the receipt outside the raw directory')
    with a.output.open('x',encoding='utf8',newline='\n') as out:
        try:
            summary=audit(a.folder)
        except Exception as e:
            json.dump(dict(verified=False,error=repr(e)),out)
            raise
        json.dump(summary,out,indent=2,allow_nan=False)
        out.write('\n')
    print(summary['logical_images'],summary['application_writes'],summary['resumed'])
