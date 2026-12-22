"""Exact fixed stop and feedback checks without extrapolating buffered data."""
from pathlib import Path
import json
import sys
from itertools import islice
import gzip

outputs = Path(__file__).resolve().parent
sys.path.insert(0,str(outputs))
import check as h

paths = [h.GROUP/x/'short/run01/attempt_1' for x in ('plant01','plant02')]
stop = 48000
def compare(through):
    h.check(43440<=through<=stop and through%12==0,'Unsupported prefix')
    first = h.read(outputs/'handoff01.json')
    h.check(first['complete'] and first['frames']==43440,'No previous evidence')
    report = h.compare(paths,through)
    governors = []
    for i,folder in enumerate(paths):
        h.check(h.sha(folder/'manifest.json')==h.PINS[i],'Input identity')
        timing=folder.with_name('attempt_1_timing')
        origin = h.read(timing/'origin.json')
        iterator=h.stream(timing,'guard.jsonl',through)
        for g in iterator:pass
        states,clocks,extra = h.support.observer(timing/'observer.jsonl',origin,through,g['offset'])
        previous=origin['initial_target']
        worst=0.
        names=[(timing,'clock_samples.jsonl.gz'),(folder,'ros2_control_trace.jsonl.gz'),
               (timing,'guard.jsonl'),(folder,'handling_physics_witnesses.delta.jsonl.gz')]
        streams=[h.stream(path,name,through) for path,name in names]
        phases=[]
        for n,(sample,cmd,gate,physical) in enumerate(zip(*streams,strict=True),1):
            row = physical[3]
            h.check(physical[0]==n-1 and sample['frame']==gate['frame']==row['frame']==cmd['frame']==n,
                    'Changed chronology')
            sa,msg=states[n]
            ca,clock=clocks[n]
            h.check(gate['offset']==max(sa,ca) and gate['state_ns']==msg['state_ns'] and
                    gate['clock_ns']==clock and 0<=gate['wait_ns']<=2e9,'Missing clock credit')
            worst=max(worst,h.support.joint(sample,cmd,gate,row,msg,previous))
            previous=sample['after']
            if n>=43326:
                ctrl=row['control']
                h.check(ctrl['fault'] is None,'Handling fault')
                phase=(ctrl['state'],ctrl['item_id'],row['physical_owners']['B000']['owner'])
                if not phases or phases[-1][1]!=phase:phases.append([n,phase])
        governed=dict(confirmed=through,peak_target_error_rad=worst,phases=phases,
                      camera_repeats=sum(extra.values()))
        governors.append(governed)
    report['governors']=governors
    if through>=47076:
        for folder in paths:
            rec=next(islice(h.stream(folder,'quality_events.jsonl',11),10,None))
            h.check(rec['item_id']=='A005' and rec['tick']==233160,'Next first-article event')
    if through==stop:
        h.check(report['stop']==[[[6,0],[48000,1]]]*2,'Stop transition')
        for folder in paths:
            records=[json.loads(line) for line in islice((folder/'dry_plc_journal.jsonl').open(),19997,20000)]
            h.check([r['block'] for r in records]==list('KCS') and
                    [r['qw'][366] for r in records]==[0,1,1] and
                    all(r['tick']==240000 and r['qw'][369]==259 for r in records),'Stop scan mismatch')
            w = [json.loads(line) for line in islice((folder/'native_line/wet_plc_trace.jsonl').open(),33315,33317)]
            h.check([r['qw'][121] for r in w]==[0,1],'Hold log')
    report.update(complete=True,through=through,customer_release=False,whole_testbed_qualified=False,
                  scope='Fixed command and handling prefix only',reader=h.sha(Path(__file__)))
    return report


if __name__=='__main__':
    frame,name = int(sys.argv[1]),sys.argv[2]
    h.check(name.isidentifier(),'Fresh output')
    out=outputs/(name+'.json')
    with out.open('x',encoding='utf8',newline='\n') as f:
        try:result=compare(frame)
        except Exception as e:
            json.dump(dict(complete=False,reason=repr(e)),f)
            raise
        json.dump(result,f,indent=2,allow_nan=False)
    print(result['governors'],h.sha(out))
