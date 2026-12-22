"""Read sealed rail01 without changing acquisition code, tests or motion gates."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import run_s1_rail_force as original

ROOT=original.ROOT
ARCHIVE=ROOT/'outputs/plantarena_plc_20261221/rail01'
PIN='f29ece4809e9b78e6915ca6a3ddfb55b449a11a556ac2112073182fc9acff9f1'
check,sha,read=original.check,original.digest,original.read


def evaluate(folder):
    protocol,packets=original.registration()
    check(sha(folder/'protocol.json')==PIN and read(folder/'protocol.json')==protocol,
          'Frozen protocol changed')
    cfg=protocol['config']
    station=original.station(cfg)
    # The motion reader takes only (tick, delta). The independent force
    # calculation also needs the third component, the recorded density.
    pairs,load=original.reader.source(cfg)
    check({k:v[:2] for k,v in packets.items()}==pairs,'Disputed loads')
    arms={}
    for key in original.ARMS:
        base=folder/key
        r=read(base/'result.json')
        check(r['registration']==PIN and r['arm']==key and r['status']=='complete'
              and r['frames']==2881 and r['physics_engine']=='physx' and r['solver_attribute']=='TGS'
              and r['rigid_api']==original.API and r['whole_testbed_qualified'] is False,
              'Acquisition incomplete')
        for name in ['clock.json','scene.usda','frames.jsonl']+(['forces.jsonl'] if key=='point' else []):
            check(sha(base/name)==r[name.split('.')[0]+'_sha256'],'Changed '+name)
        check((base/'scene.usda').read_text(encoding='utf8')==original.scene(key),'Wrong scene')
        rows=list(original.reader.lines(base/'frames.jsonl'))
        cleaned,clock=original.witness.clocks(rows,read(base/'clock.json'))
        check(clock['clock_consistent'],'Physics clock mismatch')
        reference=list(original.reader.lines(original.ORIGINAL/'frames.jsonl'))
        projected,commands=original.compare.commands(cleaned,reference,False)
        report=dict(clocks=clock,commands=commands,
                    metrics=original.reader.trajectory(projected,pairs,station),
                    velocity=original.compare.consistency(projected),receipt=sha(base/'result.json'))
        if key=='point':
            report['forces']=original.check_forces(original.reader.lines(base/'forces.jsonl'),rows,cfg,packets)
        else:
            check(not (base/'forces.jsonl').exists(),'Forces in baseline')
            expected=list(original.reader.lines(original.PREVIOUS/'frames.jsonl'))
            report['baseline_matches']=original.compare.encode(rows)==original.compare.encode(expected)
        arms[key]=report
    joint,point=arms['joint'],arms['point']
    check(joint['commands']==point['commands'],'Different command profiles')
    baseline=joint['baseline_matches'] and not joint['velocity']['velocity_passed']
    candidate=baseline and point['velocity']['velocity_passed'] and point['forces']['impulse_passed']
    return dict(verified=True,registration=PIN,source=load,reader=sha(Path(__file__)),
                first_reader=sha(folder/'review.json'),arms=arms,baseline_reproduced=baseline,
                component_candidate=candidate,whole_testbed_qualified=False,live_wet=False,
                customer_release=False,formal_rank=None)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        try:
            r=evaluate(ARCHIVE)
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc),reader=sha(Path(__file__))),f)
            raise
        json.dump(r,f,indent=2,allow_nan=False)
        f.write('\n')
    print(r['baseline_reproduced'],r['component_candidate'])
