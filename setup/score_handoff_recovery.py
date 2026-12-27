"""Fixed paired handoff service diagnostics, with separately pinned raw and score checks."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE),str(ROOT)]
import read_handoff_recovery as review
from sim.profile_demo import passive_rules as rules, recovery_alarms as alarms
from sim.profile_demo.study_fairness import check, identity, read, digest
from sim.profile_demo.gravity_duration import inventory, source

PHYSICAL = 'fea772c42e5ca7998eea38f44b8d7b4f16317513b770555008cecd8f4d906177'
GUEST = ROOT/'docs/evidence/plantarena-duration-20261222/guest/detector.json'
PRIOR = ROOT/'docs/evidence/plantarena-fixed-20261222/guest/sustained.json'


def approved():
    p = review.pack.policy()
    check(digest(GUEST)==p['guest_sha256'] and digest(PRIOR)==p['prior_sha256'],'Changed user rule')
    result = {k:rules.example(k) for k in ('rolling','inventory')}
    result.update(prior=rules.parse(PRIOR.read_bytes()),guest=rules.parse(GUEST.read_bytes()))
    result.update({k:rules.example(k) for k in ('always','quiet')})
    for k, v in p['rules'].items():
        tree = result[k]['rules'][rules.ROBOT]
        expected = dict(op='constant',value=v) if k in ('always','quiet') else dict(op='occupied_for',samples=v)
        check(identity(tree)==identity(expected),'Wrong participant expression')
    return result


def inputs(physical):
    check(digest(physical/'receipt.json')==PHYSICAL, 'Unknown physical receipt')
    sealed = read(physical/'receipt.json')
    check(sealed['files']==inventory(physical) and sealed['sources']==review.pins()
          and sealed['raw_sha256']==review.RECEIPT,'Changed physical records')
    info = read(physical/'summary.json')
    cases = [read(physical/(key+'.json')) for key in info['order']]
    check(info['scope']==review.coverage([c['physical'] for c in cases]), 'Revised enrollment')
    return cases


def make(physical):
    roster = approved()
    entries = []
    for item in inputs(physical):
        d = item['physical']
        entries.append(dict(key=d['key'],cohort=d['cohort'],status=d['status'],
                            release=d.get('public_group'),horizon_ticks=d.get('observed_ticks')))
    sources = [Path(__file__),*(ROOT/'sim/profile_demo'/(k+'.py') for k in
             ('passive_rules','boundary_worker','passive_readback','handoff_alarm_witness','recovery_alarms'))]
    return dict(protocol=review.pack.POLICY, source_receipt_sha256=PHYSICAL,
                scoring_sources={f.relative_to(ROOT).as_posix():source(f) for f in sources},
                entries=entries, rules=roster, allowance=review.pack.policy()['budget'], **review.LIMITS)


def execute(physical, out, verify=None):
    run = verify is None
    plan = make(physical)
    if run:
        out.mkdir(parents=True)
        review.pack.emit(out/'plan.json',plan)
    else:
        check(digest(out/'receipt.json')==verify and read(out/'receipt.json')['files']==inventory(out),
              'Changed detector or incomplete result inventory')
    check(identity(plan)==identity(read(out/'plan.json')), 'Altered score plan or raw assignment')
    rows, known = [], {}
    for item in inputs(physical):
        row = item['physical']
        key = row['key']
        results = {}
        if row['status']=='verified':
            results = alarms.assess(out/key, item, plan['rules'], run)
            for n, recorder in results.items():
                streams = read(out/key/(n+'.json'))['scores']
                for r in alarms.ROLES:
                    group = (identity(plan['rules'][n]),row['public_arms'][r])
                    fingerprint = identity(streams[r])
                    check(known.setdefault(group,fingerprint)==fingerprint,
                          'Different answers on repeated public stream')
                check(n not in ('always','quiet') or not (recorder['eligible'] and recorder['timely']),
                      'Unjustified constant reward')
        rows.append(dict(**row,monitors=results))
        print(key,row['status'],flush=True)
    result = dict(rows=rows, overview=alarms.summarize(rows,plan['rules']),
                  unique_rule_streams=len(known), source_receipt=PHYSICAL, **review.LIMITS)
    if run:
        review.pack.emit(out/'summary.json',result)
        review.pack.emit(out/'receipt.json',dict(files=inventory(out),plan=digest(out/'plan.json'),**review.LIMITS))
    check(make(physical)==plan and identity(read(out/'summary.json'))==identity(result)
          and identity(read(out/'receipt.json'))==identity(dict(files=inventory(out),plan=digest(out/'plan.json'),
             **review.LIMITS)) and (run or digest(out/'receipt.json')==verify),'Mismatched reconstruction')
    count = sum(m['scored'] for r in rows for m in r['monitors'].values())
    print(json.dumps(dict(receipt_sha256=digest(out/'receipt.json'), attempts=len(rows), decisions=count,
                          checked='score replay' if verify else 'worker and independent readback',admitted=False)))
    return all(r['status']=='verified' for r in rows)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('physical',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--verify')
    args=parser.parse_args()
    sys.exit(0 if execute(args.physical,args.out,args.verify) else 3)
