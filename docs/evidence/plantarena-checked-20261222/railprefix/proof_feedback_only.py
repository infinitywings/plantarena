"""Second handoff, one-second pull feedback, and PLC comparison at a fixed cut."""
from pathlib import Path
from itertools import islice
import gzip
import hashlib
import json
import math
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import check as prior

read,sha,require = prior.read,prior.sha,prior.check
END = 47076
ITEM = 'B000'


def measured(folder, baseline):
    axes = read(folder/'q502_hardware.json')['axes']
    plan = read(folder/'manifest.json')['q502_proof_plan']
    require(axes['FineZ']['parent']=='CoarseZ' and plan['proof_hold_s']==1.,'Wrong pull stage')
    values = []
    snapshots = []
    with gzip.open(folder/'q502_physics_witnesses.jsonl.gz','rb') as stream:
        for n,raw in enumerate(islice(stream,END),1):
            if n<46955:
                continue
            row = json.loads(raw)
            data = row['raw']
            require(row['frame']==data['frame']==n and row['tick']==5*n and abs(row['sim_s']-n/120)<1e-7,'Clock')
            axes_now = data['axis_states']
            def stroke(name):
                return axes_now[name]['p'][2]-axes[name]['reference_m'][2]
            encoder = stroke('FineZ')-stroke('CoarseZ')
            require(encoder==data['encoders_m']['FineZ'],'Inconsistent encoder')
            if n>=46956:
                velocity = (encoder-last)*120
                require(abs(velocity-data['fine_encoder_velocity_m_s'])<1e-10
                         and data['fine_velocity_m_s']==data['fine_encoder_velocity_m_s'],'Wrong feedback')
                lid = data['lid_states']['LB000']
                body = row['body']
                require(body['body_path']=='/World/Bodies/B000','Wrong fixture')
                delta,gap = prior.proof.geometry(dict(p=body['position_world_m'],q=body['orientation_wxyz']),
                                                 lid,baseline['package'])
                change = abs(delta-baseline['z'])
                loads = data['hook_normal_forces_N']
                friction = data['hook_friction_forces_N']
                pulls = [-math.fsum(loads[j][i][2]+friction[j][i][2] for j in range(2))
                         for i in range(len(data['lid_states']))]
                pull = math.fsum(pulls)
                require(abs(pull-data['lid_pull_N'])<1e-6 and all(abs(f)<1e-6 for uid,f in zip(data['lid_states'],pulls)
                        if uid!='LB000'),'Unbound hook load')
                speed = math.hypot(*body['velocity'][:3])
                solver = data['fine_solver_relative_velocity_m_s']
                values.append([n,encoder,velocity,solver,pull,change,gap,speed])
                if n%6==0:
                    image = row['image']
                    require(image['body_tag']==ITEM and image['lid_tag']=='LB000'
                            and abs(image['fine_velocity_m_s']-velocity)<1e-10
                            and abs(image['lid_pull_N']-pull)<1e-6 and abs(speed-image['body_speed_m_s'])<1e-9,
                            'Lost measurement on PLC endpoint')
                    snapshots.append(values[-1])
            last = encoder
    require(n==END and len(values)==121 and len(snapshots)==21, 'Incomplete held proof interval')
    return dict(start_frame=46956,end_frame=END,physical_endpoints=len(values),plc_endpoints=len(snapshots),
                peak_gap_m=max(v[6] for v in values),max_relative_motion_m=max(v[5] for v in values),
                pull_range_N=[min(v[4] for v in values),max(v[4] for v in values)],
                max_encoder_speed_m_s=max(abs(v[2]) for v in values),max_solver_speed_m_s=max(abs(v[3]) for v in values),
                holding_encoder_samples=sum(abs(v[2])<=.001 for v in snapshots),
                holding_solver_samples=sum(abs(v[3])<=.001 for v in snapshots),
                raw_force_in_range=sum(abs(v[4]-2.)<=.15 for v in values),
                observations_sha256=hashlib.sha256(json.dumps(values).encode()).hexdigest())


def main():
    label = sys.argv[1]
    require(label.isidentifier(),'Fresh filename required')
    require(sha(HERE/'handoff01.json')=='9a152b535b410038fecb455dab71ae8ed018a55641e51798d19ce5b8966c19f7',
            'Previous handoff unbound')
    out = HERE/(label+'.json')
    report = dict(verified=False,reader=sha(Path(__file__)),prior_reader=sha(Path(prior.__file__)),
                  parent=sha(HERE/'handoff01.json'),end=END,scope='Second proof feedback only, no shipment credit')
    with out.open('x',encoding='utf8',newline='\n') as stream:
        try:
            folders=[]
            for i in (0,1):
                folder = prior.GROUP/f'plant0{i+1}/short/run01/attempt_1'
                require(not (folder/'failure.json').exists(),'Abandoned acquisition')
                manifest = read(folder/'manifest.json')
                proof = prior.proof.assess(folder,ITEM,END,pin=prior.PINS[i])
                report[f'plant0{i+1}'] = dict(result=proof['result'], reason=proof['reason'],
                    baseline=proof['baseline'],proof_frame=proof['frames'],prefix_sha256=proof['raw_prefix_sha256'],
                    feedback=measured(folder, dict(z=proof['baseline']['lid_z_m'],package=manifest['package'])))
                print(i,report[f'plant0{i+1}'],flush=True)
                folders.append(folder)
            report['command_replay_after_handoff'] = 'separate pending check'
            require(report['plant01']['result']==report['plant02']['result']=='PASS','Changed proof')
            extra=[]
            for folder in folders:
                row=next(islice(prior.stream(folder,'quality_events.jsonl',11),10,None))
                require(row['tick']==233160 and row['item_id']=='A005' and row['event']=='grant','Grant changed')
                extra.append(row)
            report.update(verified=True,additional_grants=extra,
                same_feedback=report['plant01']['feedback']==report['plant02']['feedback'])
        except Exception as exc:
            report['failure']=repr(exc)
            raise
        finally:
            json.dump(report,stream,indent=2,allow_nan=False)
    print(sha(out),report['same_feedback'])


if __name__=='__main__':
    main()
