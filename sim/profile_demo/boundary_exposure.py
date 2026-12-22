"""Observed exposure in the frozen local boundary study. No re-selection or scoring.

Run with Python 3.12+ -I -S -B. Defaults read the saved plan, official
verification and the authenticated summary.json member of exam01.zip. A
separate --summary may name the identical uncompressed JSON file. This is a
retrospective census of schedules, not a fresh verifier or a ranking.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT/'docs/evidence/plantarena-boundaries-20261222'
FILES = {
    'plan': '062afc95ac843e45c4aa63f9b0d8f815cc8b96d9a03c0ef4b6a5461e030ddb21',
    'summary': '7c337dd1690476778a4213248f06b66d1d1dfe5ca05346ecf3e26c0c5b92ab55',
    'audit': '6ee2fd3f300e97fa77ac9cb118a9313de3d69deadd5bd8cd4be38afc45e8ea7a',
}
# The API also authenticates already decoded data, preserving JSON types and
# list order while allowing different dictionary insertion order.
CONTENT = {
    'plan': '25df97ad3d728a9cfd917f84d13ef62e94da7ffdeb9fc06c783dce60723c4b79',
    'summary': '5653ee2b60f021e5a0d1bc773e162162aa8dba8869e462b89054dbba03aa548f',
    'audit': '2d0f3cd6c754eb6bf0e16ad189b8f386fbe66a95669e2fc5495cfc242adbac5c',
}
DOMAINS = ('water', 'robot')
RULES = ('rolling', 'inventory', 'candidate', 'always', 'quiet')
METHODS = ('first', 'coverage', 'high_scale', 'trend')
SEEDS = (17, 83, 241)
EXTRAS = ('water_only', 'robot_only', 'extra_history', 'extra_inventory', 'extra_coverage', 'short_budget')
SCOPE = dict(admitted=False, formal_rank=None, held_out=False, new_acquisitions=0,
             causal_effect_established=False, physical_actuation=False, isolated_host=False)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def identity(obj):
    data = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    return sha256(data.encode()).hexdigest()


def ratio(part, total):
    return part/total if total else None


def rule_counts(rows, name):
    values = [r['results'][name] for r in rows]
    return dict(affected=sum(v['timely'] is not None for v in values),
                **{key: sum(v[key] for v in values)
                   for key in ('eligible', 'timely_eligible', 'false_starts', 'clean_s',
                               'occupied_clean_s', 'scored')})


def counts(rows):
    return {d: sum(r['domain'] == d for r in rows) for d in DOMAINS}


def authenticate(plan, summary, audit):
    """Bind each released observation to an authorized slot, audit and prior occurrences."""
    for name, data in [('plan', plan), ('summary', summary), ('audit', audit)]:
        check(type(data) is dict and identity(data) == CONTENT[name], 'Unrecognized '+name)
    check(audit['verified'] is True and audit['plan_sha256'] == FILES['plan']
          and audit['partition'] == plan['partition'] and audit['version'] == plan['config']['version']
          and set(audit['tracks']) == set(summary), 'Inconsistent verifier evidence')
    observed, pairs, scored = {}, 0, 0
    for name, track in summary.items():
        fixed = name == 'fixed'
        catalog = plan['fixed' if fixed else 'diagnostic']
        rows, indices = track['observations'], track['indices']
        check(len(rows) == len(set(indices)) == len(indices), 'Repeated or missing slot')
        if fixed:
            check(indices == [i for i, c in enumerate(catalog) if c['status'] == 'verified'], 'Fixed roster')
        by_domain = {}
        for i, row in zip(indices, rows, strict=True):
            slot = catalog[i]
            check(slot['status'] == 'verified' and slot['physical_id'] == row['physical_id']
                  and slot['domain'] == row['domain'] and slot['observation_sha256'] == row['public_sha256'],
                  'Wrong physical or ordered public pair')
            check(observed.setdefault(slot['physical_id'], row) == row, 'Repeated pair outcomes differ')
            results = row['results']
            check(set(results) == set(RULES) and len({x['scored'] for x in results.values()}) == 1,
                  'Unequal participant exposure')
            for result in results.values():
                check(result['timely_eligible'] is bool(result['eligible'] and result['timely']),
                      'Invalid timely and eligible count')
                scored += result['scored']
                pairs += 1
        for domain in DOMAINS:
            selected = [r for r in rows if r['domain'] == domain]
            if selected:
                by_domain[domain] = dict(pairs=len(selected),
                    participants={rule: rule_counts(selected, rule) for rule in RULES})
        allowance = dict(planned=len(catalog) if fixed else len(rows),
                         withheld=len(catalog)-len(rows) if fixed else 0, episodes=2*len(rows),
                         sim_ticks=sum(r['results']['rolling']['scored'] +
                                       (120 if r['domain'] == 'water' else 2) for r in rows),
                         scored=sum(r['results']['rolling']['scored'] for r in rows), model_calls=0)
        check(track['domains'] == by_domain and track['allowance_per_detector'] == allowance
              and audit['tracks'][name] == dict(domains=by_domain, allowance_per_detector=allowance,
                                                turns=len(rows)), 'Verifier and schedule totals differ')
    check(pairs == audit['participant_pairs'] and scored == audit['checked_decisions'],
          'Inconsistent total decisions')


def population(catalog):
    verified = [r for r in catalog if r['status'] == 'verified']
    return dict(planned=counts(catalog), verified=counts(verified),
                withheld_indices=[i for i, c in enumerate(catalog) if c['status'] == 'withheld'],
                distinct_ordered_public_pairs=len({c['observation_sha256'] for c in verified}))


def per_rule(rows, rule):
    totals = rule_counts(rows, rule)
    usable = [r['results'][rule] for r in rows if r['results'][rule]['eligible']]
    eligible_steps = sum(r['scored'] for r in usable)
    return dict(**totals, timely=sum(r['results'][rule]['timely'] is True for r in rows),
                eligible_pair_share=ratio(totals['eligible'], len(rows)),
                eligible_scored_opportunities=eligible_steps,
                eligible_opportunity_share=ratio(eligible_steps, totals['scored']),
                timely_eligible_per_affected=ratio(totals['timely_eligible'], totals['affected']),
                timely_eligible_per_eligible=ratio(totals['timely_eligible'], totals['eligible']))


def exposure(tracks, available):
    """Count visits for the schedule mix. Count identities separately for support."""
    rows = [row for track in tracks for row in track['observations']]
    visits = Counter(idx for track in tracks for idx in track['indices'])
    steps = sum(t['allowance_per_detector']['scored'] for t in tracks)
    ticks = sum(t['allowance_per_detector']['sim_ticks'] for t in tracks)
    groups = Counter((r['domain'], r['join']) for r in rows)
    domains = {}
    for d in DOMAINS:
        subset = [r for r in rows if r['domain'] == d]
        distinct = len({r['public_sha256'] for r in subset})
        records = {name: per_rule(subset, name) for name in RULES}
        affected = records['rolling']['affected']
        check(all(x['affected'] == affected for x in records.values()), 'Different event exposure')
        opportunities = records['rolling']['scored']
        pair_share = ratio(len(subset), len(rows))
        pool_share = ratio(available[d], sum(available.values()))
        area = dict(pairs=len(subset), distinct_ordered_public_pairs=distinct, affected=affected,
                    verified_pool_pairs=available[d], visited_pool_share=ratio(distinct, available[d]),
                    verified_pool_pair_share=pool_share, scheduled_pair_share=pair_share,
                    pair_share_relative_to_pool=ratio(pair_share, pool_share),
                    scored_per_rule=opportunities, scored_share=ratio(opportunities, steps),
                    releases_per_rule=opportunities+len(subset)*(120 if d == 'water' else 2),
                    support='no_pairs' if not subset else 'no_affected_pairs' if not affected else 'affected',
                    rules=records)
        if d == 'water':
            area['mean_excess_l_per_visit'] = ratio(math.fsum(r['physical']['excess_l'] for r in subset), len(subset))
        else:
            area['mean_excess_misses_per_visit'] = ratio(sum(r['physical']['excess'] for r in subset), len(subset))
        domains[d] = area
    return dict(schedules=len(tracks), pair_visits=len(rows), episodes_per_rule=2*len(rows),
                visits_by_index={str(k): visits[k] for k in sorted(visits)},
                distinct_physical_pairs=len({r['physical_id'] for r in rows}),
                distinct_ordered_public_pairs=len({r['public_sha256'] for r in rows}),
                distinct_coverage_groups=len(groups),
                coverage_group_visits={f'{d}/{join}': n for (d, join), n in sorted(groups.items())},
                releases_per_rule=ticks, scored_per_rule=steps, scored_all_rules=steps*len(RULES),
                zero_support_domains=[d for d in DOMAINS if not domains[d]['pairs']],
                zero_affected_domains=[d for d in DOMAINS if not domains[d]['affected']], domains=domains)


def compare(first, other):
    """Case membership is matched only within a seed. The two schedules may differ in order."""
    def index(t):
        return dict(zip(t['indices'], t['observations'], strict=True))
    left, right = index(first), index(other)
    shared = sorted(left.keys() & right.keys())
    check(all(left[i] == right[i] for i in shared), 'Different outcome on the same observed pair')
    change = {}
    for domain in DOMAINS:
        a, b = [[row for row in m.values() if row['domain'] == domain] for m in (left, right)]
        delta = {}
        for name in RULES:
            old, new = rule_counts(a, name), rule_counts(b, name)
            delta[name] = {k: new[k]-old[k] for k in ('eligible', 'timely_eligible')}
        change[domain] = dict(pair_delta=len(b)-len(a), matched_pairs=sum(left[i]['domain'] == domain for i in shared),
            affected_delta=rule_counts(b, 'rolling')['affected']-rule_counts(a, 'rolling')['affected'],
            scored_per_rule_delta=rule_counts(b, 'rolling')['scored']-rule_counts(a, 'rolling')['scored'],
            rule_deltas=delta)
    return dict(shared_indices=shared, first_only=sorted(left.keys()-right.keys()),
                selector_only=sorted(right.keys()-left.keys()), matched=len(shared),
                overlap_share_of_first=ratio(len(shared), len(left)),
                jaccard=ratio(len(shared), len(left.keys() | right.keys())),
                identical_order=first['indices'] == other['indices'],
                matched_rows_changed=0 if shared else None, selector_minus_first=change)


def describe(plan: dict, summary: dict, audit: dict) -> dict:
    """Use only the three authenticated, historical artifacts named above."""
    authenticate(plan, summary, audit)
    fixed, pool = population(plan['fixed']), population(plan['diagnostic'])
    fixed_result = exposure([summary['fixed']], fixed['verified'])
    controls = {domain: {tag: {k: fixed_result['domains'][domain]['rules'][tag][k]
                              for k in ('eligible', 'timely_eligible', 'false_starts', 'occupied_clean_s', 'clean_s')}
                         for tag in ('always', 'quiet')} for domain in DOMAINS}
    check(all(v['timely_eligible'] == 0 for cases in controls.values() for v in cases.values()),
          'Unexpected null-rule credit')
    standard = {method: [] for method in METHODS}
    schedules, contrasts, extras, baseline = {}, {}, {}, {}
    for i, policy in enumerate(plan['config']['policies'], 1):
        tag = f'diagnostic_{i:02d}'
        t = summary[tag]
        method, seed = policy['method'], policy['seed']
        if i <= 12:
            check((seed, method) == (SEEDS[(i-1)//4], METHODS[(i-1)%4]), 'Wrong registered order')
            standard[method].append(t)
            if method == 'first':
                baseline[seed] = t
            else:
                contrasts.setdefault(str(seed), {})[method] = compare(baseline[seed], t)
        details = dict(track=tag, policy=policy, indices=t['indices'],
                       exposure=exposure([t], pool['verified']))
        if i <= 12:
            schedules[tag] = details
        else:
            details['vs_first'] = compare(baseline[seed], t)
            if 15 <= i <= 17:
                details['transcript_changed'] = baseline[seed]['transcript_sha256'] != t['transcript_sha256']
                details['unchanged_schedule_and_results'] = (details['vs_first']['identical_order']
                                                             and details['vs_first']['matched_rows_changed'] == 0)
            extras[EXTRAS[i-13]] = details
    aggregate = {name: exposure(tracks, pool['verified']) for name, tracks in standard.items()}
    overlap = {}
    for name in METHODS[1:]:
        matches = [contrasts[str(seed)][name] for seed in SEEDS]
        overlap[name] = dict(matched_visits=sum(c['matched'] for c in matches),
                             first_visits=aggregate['first']['pair_visits'],
                             matched_rows_changed=sum(c['matched_rows_changed'] or 0 for c in matches))
        overlap[name]['delta_scored_per_rule'] = aggregate[name]['scored_per_rule']-aggregate['first']['scored_per_rule']
        overlap[name]['domains'] = {}
        for d in DOMAINS:
            old, new = (aggregate[x]['domains'][d] for x in ('first', name))
            overlap[name]['domains'][d] = dict(
                common_visits=sum(m['selector_minus_first'][d]['matched_pairs'] for m in matches),
                visits_delta=new['pairs']-old['pairs'], affected_delta=new['affected']-old['affected'],
                scored_share_delta=new['scored_share']-old['scored_share'],
                timely_eligible_delta={r: new['rules'][r]['timely_eligible']-old['rules'][r]['timely_eligible']
                                       for r in RULES})
    visits = {i for name, t in summary.items() if name != 'fixed' for i in t['indices']}
    pool['unvisited_verified_across_all_18'] = [i for i, row in enumerate(plan['diagnostic'])
                                               if row['status'] == 'verified' and i not in visits]
    return dict(version='plantarena.boundary.exposure.v1', **SCOPE, input_sha256=dict(FILES),
                exam_receipt_sha256=audit['receipt_sha256'], verified_participant_pairs=audit['participant_pairs'],
                verified_decisions=audit['checked_decisions'], partition=audit['partition'],
                denominators=[
                    'Pair visits include repeats. Pool coverage counts unique ordered public pairs among verified '
                    'pairs in the original track. Withheld pairs are shown separately. The reference mix for '
                    'relative shares is the entire verified pool, even when a grant excludes a domain.',
                    'Coverage groups are observed (domain, join) values. The original verifier rejected repeated '
                    'configurations. Private control-group IDs are absent from these files.',
                    'One pair includes two episodes per rule. Releases include warmup. Scored shares divide each '
                    'domain by all scored opportunities for one rule in the same schedule set.',
                    'Eligibility is per pair and rule. Eligible opportunities count all scored seconds of eligible '
                    'pairs. Timely and eligible counts refer to affected pairs. Ratios with zero denominators are null.',
                    'Contrasts subtract first within each seed. A matched visit uses the same diagnostic index, '
                    'physical pair and released readings. Extra grant and budget checks are separate.',
                ],
                fixed_population=fixed, fixed=fixed_result, fixed_negative_controls=controls,
                diagnostic_population=pool, schedules=schedules, by_method=aggregate,
                within_seed_vs_first=contrasts, overlap_vs_first=overlap, extra_policies=extras,
                interpretation=[
                    'These are known historical pairs. Selection seeds change the mix of exposures without '
                    'creating independent physical trials or estimating population uncertainty.',
                    'Every selected water visit had an event and every selected robot visit lacked one. '
                    'Rolling and candidate were timely and eligible on all selected water visits. Their raw '
                    'counts change one for one with the water visit count. Robot warning rates are undefined.',
                    'Water and robot pairs consume different numbers of scored opportunities. A shared pair limit '
                    'does not balance domains, exposure duration or the number of affected pairs.',
                    'Scale is expressed in sensor-specific units. Comparing it across domains can alter domain '
                    'support. No adjustment can recover unobserved robot events from these schedules.',
                    'The original fixed comparison is separate. These observations support neither a ranking '
                    'nor causal attribution to selector knowledge or feedback.',
                ])


def _unique(pairs):
    fields = dict(pairs)
    check(len(fields) == len(pairs), 'Duplicate input field')
    return fields


def _load(path, name):
    if name == 'summary' and path.suffix.lower() == '.zip':
        with ZipFile(path) as archive:
            selected = [x for x in archive.infolist() if x.filename == 'summary.json']
            check(len(selected) == 1 and selected[0].file_size == 186065, 'Missing or duplicate summary')
            data = archive.read(selected[0])
    else:
        data = path.read_bytes()
    check(sha256(data).hexdigest() == FILES[name], 'Changed '+name+' file')
    return json.loads(data, object_pairs_hook=_unique)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--plan', type=Path, default=EVIDENCE/'plan01.json')
    parser.add_argument('--summary', type=Path, default=EVIDENCE/'exam01.zip')
    parser.add_argument('--audit', type=Path, default=EVIDENCE/'audit01.json')
    parser.add_argument('--output', type=Path, help='new JSON file, otherwise stdout')
    args = parser.parse_args()
    try:
        report = describe(*(_load(getattr(args, key), key) for key in ('plan', 'summary', 'audit')))
        raw = (json.dumps(report, indent=2, allow_nan=False, sort_keys=True)+'\n').encode()
        if args.output:
            with args.output.open('xb') as dest:
                dest.write(raw)
            print(json.dumps(dict(sha256=sha256(raw).hexdigest(), bytes=len(raw), **SCOPE)))
        else:
            print(raw.decode().rstrip())
    except (ValueError, OSError, BadZipFile) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
