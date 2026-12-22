"""Cold OpenPLC journal restart for the isolated S1 V2 collector recovery arm.

Only the local emulator receives images. No wet, rigid-body or logistics owner
runs. Use one fresh local program to recover the prefix of an earlier closed
controller instance, with a reconnect bracketing the acknowledged exchange.
"""
import argparse
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'setup'))
import collector_restart_review as source
from sim.materialflow import plc_restart as restart
from sim.materialflow import wet_plc
from sim.materialflow.dry_plc import DryPLCClient,PlantPLCRuntime
from sim.materialflow.collector_worker_v2 import BUILD,BUILD_HASH,preflight

CHECKPOINT=29613
END=29737
READER='771a4895528f61419c9b552614212a1a90240b2469ac05886616b814106a556e'
check=source.check
POOL=ROOT/'outputs/plantarena_plc_20261221'


def emit(f,obj):
    f.write(json.dumps(obj,allow_nan=False,separators=(',',':'))+'\n')


def checked(row,qw,ql):
    check(qw==row['qw'] and ql==row['ql'] and qw[0]==row['seq'] and ql[0]==row['tick'],
          'Controller decision drift '+str(row['tick']))


def link():
    return wet_plc.WetPLCClient(port=restart.WET_PORT,planned_stop=True)


def snapshot(client,prior):
    # This reads the *completed* image without sending any request.
    sequence=client.read(restart.WET_ACK,1)[0]
    check(sequence==prior['seq'],'Sequence continuity')
    words,longs=restart.wet_collect(client,sequence)
    checked(prior,words,longs)
    client.sequence=sequence
    return dict(seq=sequence,tick=longs[0],phase=words[15],drain=words[29],permission=words[30])


def drive(client,row,output):
    check(source.next_seq(client.sequence)==row['seq'],'Discontinuous sequence')
    begin=time.perf_counter_ns()
    words,longs=restart.wet_drive(client,row['written'],row['seq'])
    end=time.perf_counter_ns()
    checked(row,words,longs)
    check(end>begin,'Clock resolution')
    emit(output,dict(seq=words[0],tick=longs[0],qw=words,ql=longs,begin_ns=begin,end_ns=end))
    client.sequence=words[0]


def run(out):
    out=out.resolve()
    check(out.parent==POOL and not out.exists(),'Fresh project output only')
    check(source.sha(Path(source.__file__))==READER and source.sha(ROOT/'sim/materialflow/plc_restart.py')==source.LEGACY,
          'Review or restart logic drift')
    preflight()
    prefix,suffix=source.split_records('recovery',CHECKPOINT)
    prefix=list(prefix)
    suffix=list(suffix)
    check(len(prefix)==CHECKPOINT-1 and len(suffix)==END+1-CHECKPOINT,'Arm length')
    boundary=suffix[0]
    check(prefix[-1]['qw'][15]==7 and prefix[-1]['qw'][29]==0 and boundary['qw'][15]==5
          and boundary['qw'][29]==1 and boundary['written'][10]==1,'Wrong boundary')
    out.mkdir()
    plan=dict(scope='Isolated compiler-matched controller replay only',arm='recovery',
              script=source.sha(Path(__file__)),review=READER,source=source.RECEIPTS['recovery'],
              launcher=source.sha(ROOT/'setup/launch_collector_restart.ps1'),build=BUILD_HASH,
              stop_before=CHECKPOINT,completion=END,controller_only=True,physical_events_issued=0,
              replay_ticks=[1,CHECKPOINT-1],actual_new_physical_pairs=0,whole_testbed_qualified=False)
    (out/'contract.json').write_text(json.dumps(plan,indent=2)+'\n')
    state=dict(verified=False,scope=plan['scope'],whole_testbed_qualified=False,customer_release=False)
    start=time.perf_counter()
    try:
        runtime=PlantPLCRuntime(BUILD,out/'before')
        journal=restart.PLCJournal()
        try:
            runtime.start()
            client=link()
            try:
                check(client.read(restart.WET_ACK,1)==[0],'Unexpected acknowledgement before run')
                with (out/'original.jsonl').open('x',buffering=1) as log:
                    for row in prefix:
                        drive(client,row,log)
                        journal.record('wet',row['seq'],row['written'],row['qw'],row['ql'])
                state['checkpoint']=snapshot(client,prefix[-1])
            finally:
                client.close()
        finally:
            if runtime.process is not None:
                state['before_exit']=runtime.stop()
        check(state['before_exit']==0,'Controlled shutdown failed')
        print('Closed at',CHECKPOINT-1,flush=True)
        # Recovery reconstructs controller memory only. No call to a plant or
        # receiver is allowed for any replayed transaction.
        runtime=PlantPLCRuntime(BUILD,out/'after')
        try:
            runtime.start()
            dry=DryPLCClient()
            try:
                client=link()
                try:
                    check(client.read(restart.WET_ACK,1)==[0] and dry.read(restart.DRY_ACK,1)==[0],
                          'Runtime did not start from empty memory')
                    with (out/'redrive.jsonl').open('x',buffering=1) as log:
                        for row in prefix:
                            drive(client,row,log)
                    state['restored']=snapshot(client,prefix[-1])
                    check(state['restored']==state['checkpoint'],'Wrong restored image')
                    # The next request is applied. Simulate a lost application
                    # response by closing before consuming the complete output.
                    client.write_image(boundary['written'])
                    deadline=time.monotonic()+5
                    while client.read(restart.WET_ACK,1)!=[boundary['seq']]:
                        check(time.monotonic()<deadline,'Exchange was never acknowledged')
                        time.sleep(.001)
                finally:
                    client.close()
                client=link()
                try:
                    record,response=journal.recover(dry,client,inflight=('wet',boundary['seq'],boundary['written']))
                    check(record['inflight']['already_applied'] and record['re_driven']==0
                          and record['re_driven_mismatches']==0,'Reconnect repeated the exchange')
                    checked(boundary,*response)
                    state['reconnect']=record
                    state['resumed']=snapshot(client,boundary)
                    with (out/'suffix.jsonl').open('x',buffering=1) as log:
                        emit(log,dict(seq=response[0][0],tick=response[1][0],qw=response[0],
                                      ql=response[1],received_after_reconnect=True))
                        for row in suffix[1:]:
                            drive(client,row,log)
                    state['last']=snapshot(client,suffix[-1])
                    check(dry.read(restart.DRY_ACK,1)==[0],'Unexpected dry action')
                finally:
                    client.close()
            finally:
                dry.close()
        finally:
            if runtime.process is not None:
                state['after_exit']=runtime.stop()
        check(state['after_exit']==0 and state['last']['permission']==1,'Incomplete restart')
        state.update(verified=True,redriven=len(prefix),suffix=len(suffix),logical_scans=END,
                     application_writes=2*len(prefix)+len(suffix),unchanged_images=True,
                     physical_events_issued=0,first_permit=next(r['tick']-source.J for r in suffix if r['qw'][30]))
    except Exception as exc:
        state['failure']=repr(exc)
        raise
    finally:
        state['elapsed_s']=time.perf_counter()-start
        state['files']={p.relative_to(out).as_posix():source.sha(p) for p in sorted(out.rglob('*')) if p.is_file()}
        (out/'result.json').write_text(json.dumps(state,indent=2,allow_nan=False)+'\n')
    print('Verified',state['logical_scans'],state['redriven'],state['first_permit'])


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    run(ap.parse_args().folder)
