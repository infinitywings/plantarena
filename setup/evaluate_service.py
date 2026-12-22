"""Run an elevated-service profile and check it again after the original hour.

All unextended service commands still use the existing water and robot entry.
The recovery command runs a fresh local model. Only JSON rule trees are accepted.
"""
import argparse
import json
from pathlib import Path
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'setup'), str(ROOT)]
import observe_duration as duration
import extend_gravity_reference as reference
from sim.profile_demo import gravity_study as gs, gravity_duration as gd, passive_rules, layout_request
from sim.profile_demo.study_fairness import check, identity, digest, read

VERSION = 'plantarena.extended_delivery.v1.1'


class Primary:
    """Expose only the one-hour files to the existing independent physical check."""
    def __init__(self, path):
        self.root = path

    def read(self, label):
        path = (self.root/label).resolve(strict=True)
        check(path.is_relative_to(self.root.resolve()) and path.is_file(), 'Unexpected primary path')
        return path.read_bytes()


def protocol(plan, intake):
    from sim.profile_demo import recovery_report
    gs.check_plan(plan)
    check(not plan['registered'] and len(plan['panels']) == 1 and 1 <= plan['primary'] <= 2,
          'Expected a newly generated study')
    check(gd.source(gd.DESIGN) == gd.POLICY, 'Unexpected duration policy')
    cfg = read(gd.DESIGN)
    additions = [Path(__file__), Path(layout_request.__file__), Path(reference.__file__), Path(reference.ref.__file__),
                 Path(recovery_report.__file__), Path(passive_rules.__file__)]
    return dict(version=VERSION, seconds=gd.END, windows=list(duration.WINDOWS),
                intake=layout_request.validate(intake, plan),
                assignment=identity(plan), rules=plan['rules'], engine=cfg['engine'],
                budget=cfg['per_rule_pair'], design_sha256=gd.POLICY,
                scope='Run the one-hour plan, then a separate matched pair of four-hour arms for each physically valid layout.',
                maximum_native_seconds_per_layout=2*(3600+gd.END),
                field_calibrated=False,
                sources={**duration.pins(), **{p.relative_to(ROOT).as_posix(): gd.source(p) for p in additions}},
                admitted=False, formal_rank=None)


def forecast(spec):
    arms = {}
    for role in gd.ROLES:
        first = reference.ref.solve(spec, role=='case', .25)
        arms[role] = reference.extend(spec, first, .25)
    if not any(arms['case'][1][t]-v >= .1 for t,v in arms['reference'][1].items()):
        return dict(onset_s=None, incremental_clear_s=None, absolute_clear_s=None,
                    baseline_impaired_s=10*sum(v>=.1 for v in arms['reference'][1].values()),
                    first_baseline_impairment_s=next((t for t,v in arms['reference'][1].items() if v>=.1),None),
                    incremental_relapse_s=[], absolute_relapse_s=[], clearance_followup='not_observed',
                    extra_l=arms['case'][2]['unmet_l']-arms['reference'][2]['unmet_l'])
    return reference.measure(spec, arms, {}, gd.END)


def extend_pair(inputs, raw, key, spec, protocol_data):
    from sim.profile_demo import checked_hydraulics as engine
    with engine._LOCK:
        path = engine.engine_path()
        check(digest(path) == protocol_data['engine'], 'Unknown engine')
        simulator = gd.toolkit(path)
        records = {}
        for role in gd.ROLES:
            old = gd.original_bytes(inputs, key, role, spec)
            target = (raw/key/role).resolve()
            target.mkdir(parents=True)
            (target/'hydraulic.inp').write_bytes(old['hydraulic.inp'].replace(gd.MARK, gd.NEW))
            start = perf_counter_ns()
            try:
                peak = simulator.solve(target, spec)
                record = dict(complete=True, direct_peak_lps=peak, engine=protocol_data['engine'], api=20300)
            except (ValueError, OSError, ArithmeticError) as err:
                record = dict(complete=False, error=type(err).__name__, reason=str(err)[:200])
            records[role] = dict(record, elapsed_ns=perf_counter_ns()-start)
        gd.write(raw/key/'acquisition.json', records)


def assess(folder, run):
    home = folder/'primary'
    inputs = Primary(home)
    primary = read(home/'summary.json')
    plan = read(home/'plan.json')
    policy = protocol(plan, read(folder/'extension.json')['intake'])
    check(identity(policy) == identity(read(folder/'extension.json')), 'Changed extended plan')
    rows = []
    for original in primary['rows']:
        key, spec = original['id'], original['spec']
        if original['status'] != 'verified':
            rows.append(dict(id=key, spec=spec, status=original['status'], rules={},
                             reasons=original['reasons'] or ['Primary study did not clear the physical checks']))
            continue
        if run:
            extend_pair(inputs, folder/'native', key, spec, policy)
        # Use an independent continuous solution of the new profile. No development
        # row, fixed study tape or projected result is looked up by similarity.
        try:
            projection = forecast(spec)
        except (ValueError, ArithmeticError) as exc:
            result = dict(id=key, spec=spec, status='withheld', rules={},
                          reasons=['Continuous reference outside scope: '+str(exc)])
        else:
            result = duration.run_pair(folder/'native', folder/'evaluation', run, inputs, key,
                                       spec, policy, projection, original, [])
            result['projection'] = projection
        rows.append(result)
    report = dict(scope='generated', brief=policy['intake']['original']['brief'], assumptions=primary['assumptions'],
                  layout_review=policy['intake']['uncertainty'],
                  version=VERSION, rows=rows, **duration.matched_summary(rows, plan['rules']),
                  primary_sha256=digest(home/'receipt.json'), extension_sha256=digest(folder/'extension.json'),
                  admitted=False, formal_rank=None, field_calibrated=False)
    from sim.profile_demo import recovery_report
    html = recovery_report.render(report).encode('utf-8')
    if run:
        gd.write(folder/'summary.json', report)
        with (folder/'report.html').open('xb') as f:
            f.write(html)
    check(identity(report) == identity(read(folder/'summary.json')) and
          (folder/'report.html').read_bytes() == html, 'Changed summary or report')
    return report


def verify(folder, seal, rebuild=False):
    check(digest(folder/'receipt.json') == seal, 'Wrong receipt SHA-256')
    record = read(folder/'receipt.json')
    check(record['files'] == gd.inventory(folder), 'Changed files')
    home = folder/'primary'
    check(set(record) == {'version','primary_plan','primary_receipt','files','admitted','formal_rank'} and
          record['version'] == VERSION and record['admitted'] is False and record['formal_rank'] is None,
          'Invalid status or release')
    gs.verify(home, record['primary_plan'], record['primary_receipt'], regenerate=rebuild)
    report = assess(folder, False)
    check(digest(folder/'receipt.json') == seal and gd.inventory(folder) == record['files'],
          'Study changed while reading')
    return dict(reconstructed=True, attempts=report['attempts'], verified_pairs=report['verified'],
                plan_regenerated=rebuild, receipt_sha256=seal, admitted=False, formal_rank=None)


def generate(folder, plan, intake):
    cfg = protocol(plan, intake)
    folder.mkdir(parents=True)
    gd.write(folder/'extension.json', cfg)
    primary = folder/'primary'
    plan_id, seal = gs.execute(primary, plan)
    gs.verify(primary, plan_id, seal)
    (folder/'evaluation').mkdir()
    report = assess(folder, True)
    check(cfg == protocol(plan, intake), 'Sources changed during execution')
    gd.write(folder/'receipt.json', dict(version=VERSION, primary_plan=plan_id, primary_receipt=seal,
             files=gd.inventory(folder), admitted=False, formal_rank=None))
    return dict(attempts=report['attempts'], verified_pairs=report['verified'],
                receipt_sha256=digest(folder/'receipt.json'), report='report.html',
                primary_plan_sha256=plan_id, primary_receipt_sha256=seal, admitted=False, formal_rank=None)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'run':
        probe = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
        probe.add_argument('--plan',type=Path)
        args, _ = probe.parse_known_args(sys.argv[2:])
        if args.plan and read(args.plan).get('version') == VERSION:
            sys.argv[1] = 'recovery'
        elif not args.plan and '--brief' in sys.argv:
            import service_study
            if service_study.mode(sys.argv[1:]) == 'gravity':
                sys.argv[1] = 'recovery'
    if len(sys.argv) > 1 and sys.argv[1] == 'plan':
        import service_study
        if service_study.mode(sys.argv[1:]) != 'gravity':
            return service_study.main()
    elif len(sys.argv) > 1 and sys.argv[1] not in ('recovery', '-h', '--help'):
        import service_study
        return service_study.main()
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument('command', choices=['recovery','plan'], help='Plan, run or check an extended water study')
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument('--brief')
    source.add_argument('--plan', type=Path)
    source.add_argument('--verify', type=Path)
    cli.add_argument('--receipt-sha256')
    cli.add_argument('--rebuild-plan', action='store_true')
    cli.add_argument('--plan-sha256')
    cli.add_argument('--candidate', type=Path)
    cli.add_argument('--layout', choices=('direct','trunk','both'))
    cli.add_argument('--outlets', type=int, choices=(1,2))
    cli.add_argument('--capacity-m3')
    cli.add_argument('--demand-lps')
    cli.add_argument('--alternatives', action='store_true')
    cli.add_argument('--output', type=Path)
    args = cli.parse_args()
    physical = {k:v for k,v in vars(args).items()
                if k in ('brief','layout','outlets','capacity_m3','demand_lps','alternatives')
                and v is not None and v is not False}
    if args.verify:
        check(args.command == 'recovery' and args.receipt_sha256 and not any([physical,args.output,args.candidate,args.plan_sha256]),
              'Use only --verify, --receipt-sha256 and optionally --rebuild-plan')
        result = verify(args.verify.resolve(), args.receipt_sha256, args.rebuild_plan)
    else:
        check(args.output and not args.output.exists() and not args.receipt_sha256 and not args.rebuild_plan,
              'Use a new --output folder for acquisition')
        if args.plan:
            check(args.command == 'recovery' and not physical and not args.candidate and digest(args.plan) == args.plan_sha256,
                  'Use only the reviewed plan, its SHA-256 and a new output folder')
            selected = read(args.plan)
            if selected.get('version') == VERSION:
                plan = gs.approve(selected['primary'])
                intake = selected['extension']['intake']
                check(identity(selected) == identity(dict(version=VERSION, primary=plan,
                      extension=protocol(plan,intake))), 'Inconsistent extended plan')
            else:
                plan = gs.approve(selected)
                intake = layout_request.resolve(plan['panels'][0]['request'])
            check(digest(args.plan) == args.plan_sha256, 'Plan changed during loading')
        else:
            check(not args.plan_sha256, 'Use --plan with --plan-sha256')
            candidate = passive_rules.parse(args.candidate.read_bytes()) if args.candidate else None
            intake = layout_request.resolve(physical)
            plan = gs.make(intake['effective'], candidate)
            layout_request.validate(intake, plan)
        print(json.dumps(dict(assumptions=plan['panels'][0]['assumptions'],
                              layout_review=intake['uncertainty'],
                              comparisons=plan['primary'], windows_s=duration.WINDOWS)), flush=True)
        if args.command == 'plan':
            gd.write(args.output, dict(version=VERSION, primary=plan, extension=protocol(plan,intake)))
            print(json.dumps(dict(plan_sha256=digest(args.output))))
            return 0
        result = generate(args.output.resolve(), plan, intake)
    print(json.dumps(result))
    return 0 if result['attempts'] == result['verified_pairs'] else 3


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, KeyError, OSError, TypeError, ArithmeticError, ImportError, RuntimeError) as exc:
        print(json.dumps(dict(error=str(exc), admitted=False, formal_rank=None)))
        sys.exit(2)
