"""Rebuild lineage tables and run separate native, policy and negative checks."""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys
import traceback
from . import lineage, lineage_audit
from .pilot_profile import load,put,sha
from .pilot_audit import verify


def controls(rows,arms):
    raw=rows['case']
    anchor=arms['case']['hold'][0]
    ref,case=arms['reference'],arms['case']
    results={}
    for key,patch in (
        ('wrong_stage',lambda d:d['first_group_stages']['candidate'].__setitem__('handling',0)),
        ('wrong_member',lambda d:d['first_group'].__setitem__(0,'unknown')),
        ('wrong_output',lambda d:d['jobs'][7].__setitem__('output_shift',0 if raw['jobs'][7]['output_shift'] else 1)),
        ('wrong_gap',lambda d:d['gap'].__setitem__('area_package_ticks',-1)),
        ('wrong_alarm',lambda d:d.__setitem__('alarm_tick',-1)),
        ('wrong_recovery',lambda d:d['recovery'].__setitem__('status','unknown')),
        ('wrong_clean_budget',lambda d:d.__setitem__('false_starts',-1)),
        ('wrong_good_count',lambda d:d['good_counts_at_plan'].__setitem__(0,-1))):
        changed=copy.deepcopy(raw)
        patch(changed)
        try:
            lineage_audit.verify_pair(changed,ref,case,anchor)
        except ValueError as exc:
            results[key]=str(exc)
        else:
            raise ValueError('Accepted corrupted result '+key)
    for shifts,outcome in [([0,0,0],'no_positive_excursion'),([70,60,0],'observed_recovery'),
                           ([70,0,0,61],'relapsed'),([70,0],'unresolved_at_cutoff')]:
        if lineage.recovery(shifts,60)['status']!=outcome:raise ValueError('Recovery boundary')
    return dict(corruptions_rejected=results,recovery_controls=4)


def check(group,out):
    lineage.run(group,out)
    receipt=lineage_audit.run(group,out)
    put(out/'audit.json',receipt)
    records=load(out/'lineage.json')
    put(out/'controls.json',controls(records,receipt['arms']))
    directory=out/'pilot'
    if any((group/(arm+'_retry')).exists() for arm in ('reference','case')):
        raise ValueError('Manually verify any retried arm against retained attempt before pilot scoring')
    args=['run','--profile',group/'profile.json','--detector',group.parent/'inspection_dwell.py',
          '--captured-pair',group,'--output',directory]
    with (out/'pilot.log').open('xb') as log:
        subprocess.run([sys.executable,'-B','-m','sim.profile_demo.pilot',*map(str,args)],check=True,
                       stdout=log,stderr=subprocess.STDOUT,cwd=Path(__file__).resolve().parents[2])
    original=verify(directory)
    put(out/'pilot_audit.json',original)
    report=load(directory/'evaluation.json')
    for i,arm in enumerate(('reference','case')):
        if load(directory/arm/'scores.json')!=load(out/(arm+'_scores.json')):
            raise ValueError('Frozen detector replay changed')
        if report['arms'][i]['starts']!=receipt['arms'][arm]['raw_alarms']:
            raise ValueError('Alarm start mismatch')
    files={}
    for arm in receipt['arms']:
        root=lineage.source(group,arm)
        for p in sorted(root.rglob('*')):
            if p.is_file():
                files[p.relative_to(group).as_posix()]=sha(p)
    manifest={'inputs':files,'outputs':{p.name:sha(p) for p in out.glob('*.json')},
              'protocol':sha(group.parent/'protocol.json'),'detector':sha(group.parent/'inspection_dwell.py'),
              'profile':sha(group/'profile.json'),'pilot':sha(directory/'manifest.json'),
              'code':{p.name:sha(p) for p in Path(__file__).parent.glob('lineage*.py')}}
    put(out/'verified.json',manifest)
    print('Verified',group.name,records['case']['first_group'],records['case']['first_group_output_shift']/60)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('group',type=Path)
    ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args()
    if a.output.exists():raise FileExistsError(a.output)
    try:
        check(a.group.resolve(),a.output.resolve())
    except Exception:
        if a.output.exists():put(a.output/'verification_failed.json',{'traceback':traceback.format_exc()})
        raise
