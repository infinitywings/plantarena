"""Read-only bounded handoff and joint feedback comparison for two V3 recordings."""
from pathlib import Path
import argparse
from collections import Counter
import gzip
import hashlib
from itertools import islice
import json
import math
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/'setup'),str(ROOT)]
import review_plant_handoff as support
import review_plant_proof as proof

GROUP = ROOT/'outputs/plantarena_plc_20261221'
HERE = Path(__file__).resolve().parent
PINS = (support.MANIFEST,support.POINT)
RECORDS = ('6e2c3d5f311a60dae13d2ba955edd54eb66ee62aa228a4faa381e78118c611c1',
           'e381dd212c0843211372c6ee12069a5c9e772d4731179eb18c03f894c5b79b7a')
check = support.check


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def collect(i,n,do_proof):
    trial = GROUP/f'plant0{i+1}'
    folder = trial/'short/run01/attempt_1'
    receipt = trial/('review07.json' if i==0 else 'review02.json')
    check(sha(receipt)==RECORDS[i] and sha(folder/'manifest.json')==PINS[i], 'Wrong acquisition')
    check(not any((folder/k).exists() for k in ('failure.json','result_partial.json','identity_refusal.json'))
          and not (folder.with_name('attempt_1_timing')/'rejected_step.json').exists(),'Failure flags')
    evidence = support.review(folder,n,'B000',pin=PINS[i],archive=receipt)
    check(evidence['observer_states']==evidence['clock_steps']==n, 'Incomplete feedback')
    evidence['fill'] = read(receipt)['receipts']['measured_after_station_exit']['B000']
    if do_proof:
        observed = proof.assess(folder,'B000',47076 if i==0 else n,pin=PINS[i])
        check(observed['frames']<=n,'Proof outside fixed prefix')
        records = [q for q in observed.pop('observations') if q['force_hold']]
        observed.update(held_count=len(records), min_pull=min(q['contact_pull_N'] for q in records),
                        max_pull=max(q['contact_pull_N'] for q in records),
                        max_body_shift=max(q['body_shift_m'] for q in records),
                        max_relative=max(q['displacement_m'] for q in records),
                        first_held=records[0]['frame'],last_held=records[-1]['frame'])
        evidence['proof'] = observed
    return folder,evidence


def stream(folder,name,limit):
    with (gzip.open(folder/name,'rb') if name.endswith('.gz') else (folder/name).open('rb')) as f:
        for n in range(limit):
            raw = f.readline()
            check(raw.endswith(b'\n'),'Missing '+name+' at '+str(n))
            yield json.loads(raw)


def compare(folders,n):
    differences = {}
    transitions = [[],[]]
    armed = [[],[]]
    def mismatch(key,index,a,b):
        r = differences.setdefault(key,dict(count=0,first=None,last=None))
        if a!=b:
            r['count']+=1
            r['first']=r['first'] or index
            r['last']=index
    for channel,k,expected in [('ros2_control_trace.jsonl.gz','robot',n),
                               ('dry_plc_journal.jsonl','dry',n*5//12),
                               ('native_line/wet_plc_trace.jsonl','wet',29317+n//12)]:
        digest = [hashlib.sha256(),hashlib.sha256()]
        for idx,(a,b) in enumerate(zip(*(stream(f,channel,expected) for f in folders),strict=True),1):
            if k=='robot':
                check(a['frame']==b['frame']==idx,'Robot frame')
                keys = ('token','target','reference')
            else:
                check(a['seq']==b['seq']==(idx-1)%65535+1 and a['tick']==b['tick']==a['ql'][0]==b['ql'][0]
                      and a['qw'][0]==b['qw'][0]==a['seq'],'PLC acknowledgement')
                if k=='dry':
                    block='KCKCS'[(idx-1)%5]
                    frame=(idx-1)//5*12+(6 if (idx-1)%5<2 else 12)
                    check(a['block']==b['block']==block and a['frame']==b['frame']==frame
                          and frame*5==a['tick'] and all(not r['mismatch'] and r['rebuilt_ok']
                          and not any(r['qw'][2:4]) for r in (a,b)),'Invalid dry command')
                    keys=('written','qw','ql','decoded')
                    for i,r in enumerate((a,b)):
                        if block=='C':
                            state=r['qw'][366]
                            if not transitions[i] or transitions[i][-1][1]!=state:
                                transitions[i].append([frame,state])
                else:
                    check(a['tick']==idx and all(not r['diff'] and r['qw'][1:4]==[0,1,0] and not r['qw'][31]
                                                 for r in (a,b)), 'Wet failure or tick')
                    keys=('written','qw','ql','req','dose')
            for key in keys:
                mismatch(k+'.'+key,idx,a[key],b[key])
            for h,row in zip(digest,(a,b)):
                h.update(json.dumps([row[key] for key in keys],separators=(',',':')).encode())
        differences[k+'_hash']=[h.hexdigest() for h in digest]
    # Read exactly the ten historical contract grants through the fixed endpoint.
    # Determine the number from the frozen reference and check against both arms.
    for i,folder in enumerate(folders):
        for rec in stream(folder,'quality_events.jsonl',10):
            check(rec['event']=='grant' and rec['tick']<=5*n,'Premature QA credit')
            armed[i].append((rec['item_id'],rec['tick'],rec['batch'],rec['first'],rec['recipe']))
    check(armed[0]==armed[1] and [e[0] for e in armed[0] if e[3]]==['A000','B000'],'Changed grant')
    return dict(joint_and_plc=differences, first_grants=armed[0],stop=transitions)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('name')
    parser.add_argument('frames',type=int)
    parser.add_argument('--proof',action='store_true')
    args=parser.parse_args()
    n=args.frames
    check(n>=43440 and n%12==0 and (not args.proof or n>=47076) and args.name.isidentifier(),'Fixed cut')
    check(sha(Path(support.__file__))=='9ac76c06fa9d5baa8df26a04b28712ed0ab75c42bced9259518b701e55dcd849'
          and sha(Path(proof.__file__))=='41a01ff023033f7c417f1ab7f8ec473210ca180a60bf975b824e37e06a4874bc',
          'Unexpected reader source')
    out = HERE/(args.name+'.json')
    report=dict(complete=False,frames=n,seconds=n/120,reader=sha(Path(__file__)),inspection_in_scope=args.proof,
                customer_release=False,whole_testbed_qualified=False,scope='Fixed prefix only')
    with out.open('x',encoding='utf8',newline='\n') as f:
        try:
            folders=[]
            for i in (0,1):
                folder,arm=collect(i,n,args.proof)
                folders.append(folder)
                report[f'plant0{i+1}']=arm
                print(i,arm['pickup']['owner_changes'],flush=True)
            control=compare(folders,n)
            a,b=[report[k]['pickup'] for k in ('plant01','plant02')]
            report.update(control, complete=True,shifts_frames={k:b[k]-a[k] for k in (
                'first_lift','first_table_force','first_no_jaw_contact','table_owner')},
                same_mass=a['shell_and_liquid_kg']==b['shell_and_liquid_kg'],
                end_pose_change_m=math.dist(a['destination_m'],b['destination_m']))
        except Exception as e:
            report['failure']=repr(e)
            raise
        finally:
            json.dump(report,f,allow_nan=False,indent=2)
            f.write('\n')
    print(sha(out),report['shifts_frames'],report['end_pose_change_m'])


if __name__=='__main__':
    main()
