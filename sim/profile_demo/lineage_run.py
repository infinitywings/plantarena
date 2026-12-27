"""Acquire native handoff triples serially. The native launcher owns the runtime lock."""
from datetime import datetime, timezone
from pathlib import Path
import argparse
import json
import shutil
import sys
import traceback
from .native_handoff import HandoffSettings, capture, project
from .pilot_profile import prepare, validate, put, load, sha

def now():
    return datetime.now(timezone.utc).isoformat()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('directory',type=Path)
    ap.add_argument('--select',nargs='+',help='Exact run labels, including arm')
    ap.add_argument('--retry',action='store_true',help='One explicitly diagnosed infrastructure retry')
    args=ap.parse_args()
    folder=args.directory.resolve()
    protocol=folder/'protocol.json'
    data=load(protocol)
    detector=folder/data['detector']
    if not detector.exists():
        shutil.copyfile(folder.parent/'handoff_one_factor_20261211'/data['detector'],detector)
    if sha(detector)!=data['detector_sha256']:
        raise ValueError('Frozen detector does not match')
    allowed=[]
    for entry in data['runs']:
        settings=HandoffSettings(entry['n'],data['hold_job'],data['hold_s'],entry['seed'])
        tag=f's{settings.seed}_n{settings.jobs}'
        group=folder/tag
        group.mkdir(exist_ok=True)
        result=prepare('Evaluate robot handoff at the machine station','handoff',live=True,handoff=settings)
        if result['status']!='ready':raise ValueError(result)
        profile=result['profile']
        validate(profile)
        if profile['objects']['defense']['threshold']!=data['observer']['threshold']:raise ValueError('threshold')
        path=group/'profile.json'
        if not path.exists():put(path,profile)
        if load(path)!=profile:raise ValueError('Changed approved profile')
        for arm in entry['arms']:
            label=tag+'_'+arm
            allowed.append(label)
            if args.select and label not in args.select:continue
            target=group/arm
            if args.retry:
                if not args.select or not (target/'failed.json').exists():raise ValueError('Require explicit failed arm')
                target=group/(arm+'_retry')
            if target.exists():
                if not (target/'completed.json').exists():raise ValueError('Retained interrupted attempt '+str(target))
                previous=load(target/'completed.json')
                if previous['protocol_sha256']!=sha(protocol) or previous['profile_sha256']!=sha(path):
                    raise ValueError('Prior protocol or profile changed')
                continue
            start={'tag':tag,'arm':arm,'started':now(),'protocol_sha256':sha(protocol),
                   'profile_sha256':sha(path),'python':sys.executable}
            put(group/(target.name+'_start.json'),start)
            print(now(),label,'starting',flush=True)
            try:
                capture(target,settings.seed,arm=='case',settings=settings)
                obs,receipt=project(target,arm=='case',settings=settings)
                put(target/'observations.json',obs)
                put(target/'robot-witness.json',receipt)
                put(target/'completed.json',{**start,'finished':now(),'trace_sha256':sha(target/'native/server/part_trace.jsonl'),
                                            'manifest_sha256':sha(target/'native/manifest.json')})
                print(now(),label,'verified delivery',len(receipt['receipts']),flush=True)
            except Exception:
                target.mkdir(exist_ok=True)
                put(target/'failed.json',{**start,'finished':now(),'error':traceback.format_exc()})
                print(now(),label,'failed',traceback.format_exc(),flush=True)
                # Preserve the independent normal arms even if a case fails.
    if args.select and set(args.select)-set(allowed):raise ValueError('Unknown run label')
    print('Acquisition pass ended. Check each outcome before scoring.',flush=True)

if __name__=='__main__':main()
