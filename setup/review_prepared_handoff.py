"""Attach an extended calendar review to an already completed guided pair.

The assignment must be externally pinned before review. This reader does
not launch a simulator or change the input study. The new monitor tapes
are diagnostics with disclosed workloads. The physical program, scores
and hardware history in the earlier assignment remain authoritative.
"""
import argparse
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent)]
import recovery_study as service
from sim.profile_demo import guided_handoff, handoff_recovery, recovery_alarms
from sim.profile_demo.study_fairness import check, digest, identity, read
from sim.profile_demo.gravity_duration import source, inventory


def review(plan_path, plan_sha256, existing, receipt, out, verify=None):
    check(not existing.is_symlink() and existing.is_dir() and not existing.is_junction()
          and digest(existing/'receipt.json')==receipt, 'Original native receipt required')
    check(digest(plan_path)==plan_sha256 and not out.resolve().is_relative_to(existing.resolve()),
          'Use separate evidence and the approved extension')
    candidate = read(plan_path)
    plan = service.check_plan(candidate)
    base = plan['base']
    check(identity(base)==identity(read(existing/'plan.json')), 'Different originating experiment')
    run = verify is None
    binding = dict(assignment=plan_sha256,inner_plan=digest(existing/'plan.json'),
                   receipt=receipt, reader=source(Path(__file__)),extra_acquisition=False,**service.SCOPE)
    if run:
        out.mkdir(parents=True,exist_ok=False)
        guided_handoff.put(out/'binding.json',binding)
    else:
        check(digest(out/'receipt.json')==verify and read(out/'receipt.json')['files']==inventory(out),
              'Different recovery receipts')
    check(identity(read(out/'binding.json'))==identity(binding),'Mismatched two-stage assignment')
    service.guided.portable(existing,receipt,binding['inner_plan'])
    folder=existing/'study'
    settings=base['plan']
    physical, values = handoff_recovery.pair(folder/'pair',settings['design']['profiles']['base'],cohort='guided')
    data = dict(physical=dict(**physical,key='handoff',status='verified'),values=values)
    roster = dict(settings['rules'])
    roster.update({k:service.passive_rules.example(k) for k in plan['controls']})
    check(len({identity(v['rules']['inspection_fixture_occupancy']) for v in roster.values()})==len(roster),
          'Duplicate participant expression')
    results = recovery_alarms.assess(out/'review',data,roster,run)
    original = read(folder/'summary.json')
    check(physical['public_group']==original['public_group'] and
          physical['relative_first_s']==original['primary']['first_incremental'] and
          physical['calendar']['4500']['new_misses']==original['calendar']['new_misses'],
          'Contradictory service results')
    for k,mon in original['monitors'].items():
        check(mon['score_sha256']==results[k]['scores_sha256'] and
              mon['eligible']==results[k]['eligible'] and mon['decisions']==results[k]['scored'],
              'Unreproducible first-stage monitor')
    rows=[dict(**data['physical'],monitors=results)]
    summary=dict(version=service.VERSION,rows=rows,overview=recovery_alarms.summarize(rows,roster),
                 brief=plan['brief'],assumptions=service.present(plan),source_receipt=receipt,source=plan['source'],
                 selected_cadence_ticks=plan['selected_cadence_ticks'],**service.SCOPE)
    html=service.viewer.render(summary).encode('utf8')
    if run:
        guided_handoff.put(out/'summary.json',summary)
        with (out/'report.html').open('xb') as f:
            f.write(html)
        guided_handoff.put(out/'receipt.json',dict(files=inventory(out),**binding))
    check(identity(read(out/'summary.json'))==identity(summary) and
          (out/'report.html').read_bytes()==html and digest(plan_path)==plan_sha256 and
          digest(existing/'receipt.json')==receipt and identity(read(out/'receipt.json'))==
          identity(dict(files=inventory(out),**binding)) and (run or digest(out/'receipt.json')==verify),
          'Report or measurement changed')
    return dict(receipt_sha256=digest(out/'receipt.json'),source=plan['source'],
                additional_acquisitions=0,reviewed=True,**service.SCOPE)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan',type=Path)
    parser.add_argument('plan_sha256')
    parser.add_argument('existing',type=Path)
    parser.add_argument('receipt_sha256')
    parser.add_argument('output',type=Path)
    parser.add_argument('--verify')
    args=parser.parse_args()
    print(json.dumps(review(args.plan,args.plan_sha256,args.existing,args.receipt_sha256,args.output,args.verify)))
