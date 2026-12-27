"""Recover physical timelines directly from digest-bound Isaac / ROS 2 recordings."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE),str(ROOT)]
import collect_handoff_recovery as pack
from sim.profile_demo import handoff_recovery as study
from sim.profile_demo.study_fairness import check, read, digest, identity
from sim.profile_demo.gravity_duration import inventory, source

RECEIPT = '58e9c2e1736cca20aadc421db5df46317ea9311b50be4f02928c015694a32461'
LIMITS = dict(admitted=False,formal_rank=None,causal_effect_established=False,source='recorded_isaac_ros2')


def pins():
    paths = [Path(__file__),Path(pack.__file__),pack.DESIGN]
    paths += [ROOT/'sim/profile_demo'/(k+'.py') for k in ('study_fairness','guided_review',
              'guided_handoff','calendar_review','gravity_duration','handoff_recovery','handoff_recovery_witness')]
    return {f.relative_to(ROOT).as_posix():source(f) for f in paths}


def check_volume(root, name, item):
    path = root/name
    check(path.is_file() and not path.is_symlink() and not path.is_junction()
          and path.stat().st_size==item['bytes'] and digest(path)==item['sha256'], 'Untrusted volume '+name)


def confirm(root):
    p = pack.policy()
    check(root.is_dir() and not root.is_symlink() and not root.is_junction()
          and digest(root/'recordings.json')==RECEIPT, 'Unknown recording index')
    manifest = read(root/'recordings.json')
    check(manifest['policy']==pack.POLICY and digest(root/'selection.json')==manifest['selection'],
          'Recording selection changed')
    selected = read(root/'selection.json')
    rows = list(pack.layout(p))
    check(identity(selected)==identity(dict(policy=pack.POLICY,rows=rows,admitted=False,formal_rank=None)),
          'Unexpected assignment')
    check(set(manifest['volumes'])=={v['volume']+'.zip' for v in rows}, 'Missing registration')
    for name, item in manifest['volumes'].items():
        check_volume(root,name,item)
    return rows,manifest


def materialize(z, folder, row, volume):
    prefix = row['key']+'/'
    allowed = ['source.json','approved-profile.json'] + [r+'/'+n for r in row['roles'] for n in pack.FILES]
    check({f for f in volume['members'] if f.startswith(prefix)} == {prefix+f for f in allowed},
          'Physical inputs are not the reviewed subset')
    for name in allowed:
        k = prefix+name
        file = folder/name
        data = z.read(k)
        check(sha256(data).hexdigest()==volume['members'][k], 'Damaged raw record')
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open('xb') as f:
            f.write(data)
    meta = read(folder/'source.json')
    check({n:meta[n] for n in row}==row and meta['admitted'] is False
          and meta['original_index_sha256']==pack.policy()['sources'][row['family']]['index'],
          'Different record selection')
    for role in row['roles']:
        check(meta['native'][role]['source_map_sha256']==pack.policy()['source_maps'][
              'lineage' if row['family']=='lineage' else 'matched'],'Unexpected simulator source lineage')


def coverage(rows):
    check(len(rows)==len({r['key'] for r in rows}), 'Duplicate attempt')
    result = {}
    for cohort, n in pack.policy()['denominators'].items():
        matched = [x for x in rows if x['cohort']==cohort]
        check(len(matched)==n, 'Changed denominator')
        valid = [x for x in matched if x['status']=='verified']
        result[cohort] = dict(attempts=n,verified=len(valid), cycles=sum(x['settings']['jobs']*2 for x in valid),
             distinct_pairs=len({x['public_group'] for x in valid}),
             distinct_streams=len({v for x in valid for v in x['public_arms'].values()}),
             prehold_differences=sum(x['diverged_before_hold'] is True for x in valid),
             changed_contents=sum(bool(x['changed_generations']) for x in valid),
             positive_birth_relative_pairs=sum(bool(x['relative_incremental']) for x in valid),
             paired_lag=dict(Counter(x['timing']['status'] for x in valid)),
             calendars={str(t):dict(
                 new_misses=sum(len(x['calendar'][str(t)]['new_misses']) for x in valid),
                 any_new_miss=sum(bool(x['calendar'][str(t)]['new_misses']) for x in valid),
                 recurrence=sum(bool(x['calendar'][str(t)]['catch_up']['recurrence_ticks']) for x in valid),
                 follow=dict(Counter(x['calendar'][str(t)]['catch_up']['status'] for x in valid)))
                 for t in study.PERIODS})
    return result


def process(root, out, verify=None):
    chosen,index = confirm(root)
    run = verify is None
    if run:
        out.mkdir(parents=True)
    else:
        check(digest(out/'receipt.json')==verify and inventory(out)==read(out/'receipt.json')['files'],
              'Physical evidence changed')
    meta = dict(version='plantarena.handoff.physical_recovery.v1',raw_sha256=RECEIPT,
                policy_sha256=pack.POLICY, sources=pins(), **LIMITS)
    if run:
        pack.emit(out/'assignment.json',meta)
    check(identity(read(out/'assignment.json'))==identity(meta), 'Changed review implementation')
    accounts = []
    for name, volume in index['volumes'].items():
        with ZipFile(root/name) as archive:
            check(archive.namelist()==list(volume['members']), 'Unexpected archive members')
            for row in chosen:
                if name!=row['volume']+'.zip':
                    continue
                with TemporaryDirectory() as tmp:
                    folder = Path(tmp)
                    materialize(archive,folder,row,volume)
                    profile = read(folder/'approved-profile.json')
                    for variant in row['roles'][1:]:
                        key = row['key']+('-control' if variant=='repeat' else '')
                        cohort = 'repeat' if variant=='repeat' else row['family']
                        try:
                            data,values = study.pair(folder,profile,variant=variant,
                                                    cohort=row['family'],recorded=row)
                            record = dict(key=key,status='verified',profile_sha256=identity(profile),**data)
                            result = dict(physical=record, values=values)
                        except (OSError,KeyError,ValueError,ArithmeticError,TypeError,IndexError) as err:
                            record = dict(key=key,cohort=cohort,status='withheld',error=type(err).__name__,
                                          reason=str(err)[:180],**LIMITS)
                            result = dict(physical=record,values=None)
                        if run:
                            pack.emit(out/(key+'.json'),result)
                        check(identity(read(out/(key+'.json')))==identity(result), 'Independent reread failed '+key)
                        print(key,record['status'],record.get('reason',''),flush=True)
                        accounts.append(record)
    totals = dict(**meta,scope=coverage(accounts),order=[r['key'] for r in accounts])
    if run:
        pack.emit(out/'summary.json',totals)
        pack.emit(out/'receipt.json',dict(**meta,files=inventory(out)))
    check(pins()==meta['sources'] and confirm(root)==(chosen,index), 'Source drift')
    check(identity(read(out/'summary.json'))==identity(totals) and
          identity(read(out/'receipt.json'))==identity(dict(**meta,files=inventory(out)))
          and (run or digest(out/'receipt.json')==verify),'Changed physical summary')
    print(json.dumps(dict(receipt_sha256=digest(out/'receipt.json'),
                  verified=sum(r['status']=='verified' for r in accounts),attempted=len(accounts))))
    return all(r['status']=='verified' for r in accounts)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('raw',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--verify')
    args=parser.parse_args()
    sys.exit(0 if process(args.raw,args.out,args.verify) else 3)
