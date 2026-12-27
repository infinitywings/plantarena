"""Extract unmodified JTC jobs and measured capper CPU inputs. Offline only."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow import s1_delta

SELECTION = ('PICK_CLEAR:A000','PICK_CLEAR:A001','PICK_HOVER:A015','PICK_HOVER:A016',
             'U_OUT_HOVER:unload:A016','U_OUT_HOVER:unload:A017')
FRAMES = {'run01': [21821], 'run02': [592246,641706]}


def verify(condition, msg):
    if not condition:
        raise ValueError(msg)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    with path.open('x', encoding='utf-8') as out:
        json.dump(data, out, allow_nan=False)


def check_trace(folder, series):
    source = folder/series
    client = source/'attempt_1_motion_client_trace.jsonl'
    trace = source/'attempt_1/ros2_control_trace.jsonl.gz'
    jobs = {}
    with client.open('rb') as f:
        for raw in f:
            if b'"job_reply"' not in raw or b'"points":[' not in raw:
                continue
            event = json.loads(raw)
            job = event['job']
            if job['token'] in SELECTION:
                verify(event['accepted'] and job['token'] not in jobs, 'unaccepted or duplicate job')
                verify(job['decided_frame']+30 == job['start_frame'] and len(job['points']) == job['frames']+1,
                       'wrong lead time or length')
                jobs[job['token']] = job
    verify(set(jobs)==set(SELECTION), 'missing archived controls')
    counts = dict.fromkeys(jobs,0)
    failures = []
    cutoff = max(j['start_frame']+j['frames'] for j in jobs.values())
    prev = None
    with gzip.open(trace,'rb') as stream:
        for frame, raw in enumerate(stream,1):
            row = json.loads(raw)
            verify(row['frame']==frame,'frame gap')
            if row['token'] in jobs:
                job = jobs[row['token']]
                index = frame-job['start_frame']
                if 0<=index<=job['frames']:
                    ref = job['points'][index]
                    verify(ref==row['reference'] and abs(row['sim_s']-job['start_s']-index/120)<1e-7,'reference mismatch')
                    counts[row['token']]+=1
                    err = max(abs(x-y) for x,y in zip(ref,row['target'],strict=True))
                    if err>1e-6:
                        failures.append(dict(token=row['token'],frame=frame,point=index,rad=err,
                                             repeated_command=prev['target']==row['target']))
            prev=row
            if frame==cutoff:
                break  # run01 is a prefix. Never treat the missing suffix as a complete acquisition.
    verify(all(counts[k]==len(jobs[k]['points']) for k in jobs), 'incomplete selected job')
    verify([e['frame'] for e in failures]==FRAMES[series], 'unexpected event set')
    return jobs, dict(selected_points=counts, failures=failures, verified_through=cutoff,
                      client_sha256=digest(client), target_sha256=digest(trace))


def extract(root, out):
    out.mkdir(exist_ok=False,parents=True)
    folder = root/'optimized/campaign'
    src = folder/'run02/attempt_1'
    m = read(src/'manifest.json')
    data, diagnostics = {}, {}
    for series in FRAMES:
        data[series], diagnostics[series] = check_trace(folder,series)
    identical = [name for name in SELECTION if data['run01'][name]['points']==data['run02'][name]['points']]
    verify(SELECTION[0] in identical, 'identical geometry control missing')
    write(out/'jobs.json',[data['run02'][k] for k in SELECTION])
    write(out/'history.json',dict(archives=diagnostics,exact_point_matches=identical))
    print(diagnostics, identical,flush=True)
    # Record one capper snapshot every 0.1s of each archived action, including the lead.
    wanted = {}
    for name,job in data['run02'].items():
        lo = job['decided_frame']//12
        hi = (job['start_frame']+job['frames'])//12+1
        wanted.update({k:name for k in range(lo,hi+1)})
    total = 0
    with gzip.open(out/'capper.jsonl.gz','xb',compresslevel=1) as f:
        for i,line in enumerate(s1_delta.restored(src/'trace.jsonl.gz'),1):
            if i in wanted:
                r=json.loads(line)
                verify(r['tick']==60*i,'wrong macro sample')
                f.write(json.dumps([i,wanted[i],r['capper']],allow_nan=False).encode()+b'\n')
                total+=1
    verify(total==len(wanted),'capper samples incomplete')
    pins = {k:m['source_sha256'][k] for k in ['sim/materialflow/'+v+'.py' for v in
            ('native_capping','ros2_arm','frame_fastpath','robot_motion_client','arm_feedforward')]+
            ['configs/design/robot_handling_v5.json','configs/robot/ur10_cell.json']}
    verify(all(digest(ROOT/k)==v for k,v in pins.items()), 'controller or capper source changed')
    write(out/'recipe.json',dict(pins=pins, samples=total, yaml=digest(src/'ros2_controllers.yaml'),
                                  package=m['package'], capper_plan=m['capper_plan'],
                                  zones={z['lane']:z for z in m['zones'] if z['id'] in ('CAP_A','CAP_B')},
                                  hashes={k:digest(out/k) for k in ('jobs.json','capper.jsonl.gz','history.json')}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    extract(args.root,args.out)
