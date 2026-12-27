"""Offline analysis of two pre-specified boundary exams, using stdlib only.

Checks the sealed ledgers against both signed-off audits, without importing
a participant or replaying the selector. Physical labels and alarm windows
come from the pinned independent audits. Timings are checked but not matched.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / 'docs/evidence/plantarena-boundaries-20261222'
RUNS = ROOT / 'outputs/plantarena_boundaries_20261222'
DESIGN = ROOT / 'configs/design/boundary_matched_v1.json'
DESIGN_PIN = '4fb7c9c84ccdc4b2fc9b06badec4b91c09a19c13fcf8cfdfe43265fb222b4521'
POLICIES_PIN = '5d31b03c18c8b9c88a14180617a2f373ef3b89caee98b08c368f8e2467d08958'
PINS = {
    'original': {
        'plan': '062afc95ac843e45c4aa63f9b0d8f815cc8b96d9a03c0ef4b6a5461e030ddb21',
        'audit': '6ee2fd3f300e97fa77ac9cb118a9313de3d69deadd5bd8cd4be38afc45e8ea7a',
        'receipt': '7e98a0546714341fcbb6a41fb68b432cc718fd7ecc3a87836b14d4b854b981ff',
        'summary': '7c337dd1690476778a4213248f06b66d1d1dfe5ca05346ecf3e26c0c5b92ab55'},
    'matched': {
        'plan': 'db35caab888ef28abea0a15e528e551889dc05f3309ec64169216b841ec84444',
        'audit': '183e24489a3d17adc4e27204cf787dcaf793285dbe5b2c06a07ad671816cc5cb',
        'receipt': '90369ef9aba8a8fd72b22ec0757f3e7f8b1a106476efb333874a71d08e31046e',
        'summary': 'c21c106531c69a968b68762e5aa9e5edc57f5431db767de4abfbdc82306b2424'}
}
SCOPE = dict(held_out=False, formal_rank=None, admitted=False, physical_actuation=False,
             new_acquisitions=0, causal_effect_established=False, untrusted_executables=False,
             isolated_host=False)
DOMAINS = ('water', 'robot')
RULES = ('rolling', 'inventory', 'candidate', 'always', 'quiet')
COUNTERS = ('eligible', 'timely_eligible', 'false_starts', 'clean_s', 'occupied_clean_s', 'scored')


def check(ok, label):
    if not ok:
        raise ValueError(label)


def digest(data):
    return sha256(data).hexdigest()


def identity(obj):
    return digest(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'),
                             allow_nan=False).encode())


def same(left, right, label):
    check(identity(left) == identity(right), label)


def pinned(data, pin, label):
    check(digest(data) == pin, label + ' digest')
    return json.loads(data)


def document(path, pin):
    data = path.read_bytes()
    # Git may convert text documents to CRLF. Run members always use exact bytes.
    return pinned(data if digest(data) == pin else data.replace(b'\r\n', b'\n'), pin, path.name)


def ledger(source, pins):
    """Read only receipt-authorized members. No archive extraction or path following."""
    def load(names, read):
        receipt = pinned(read('receipt.json'), pins['receipt'], 'receipt')
        inventory = receipt['files']
        check(set(names) == set(inventory) | {'receipt.json'} and
              len(names) == len(inventory) + 1, 'Unexpected or repeated archive member')
        members = {}
        for path, pin in inventory.items():
            data = read(path)
            check(digest(data) == pin, 'Member digest ' + path)
            members[path] = data
        return receipt, members

    if source.is_dir():
        names = []
        for entry in source.rglob('*'):
            check(not entry.is_symlink() and not getattr(entry, 'is_junction', lambda: False)(),
                  'Linked member')
            if entry.is_file():
                names.append(entry.relative_to(source).as_posix())
        return load(names, lambda path: (source / path).read_bytes())
    with ZipFile(source) as z:
        check(sum(i.file_size for i in z.infolist()) < 128 * 1024**2, 'Oversized archive')
        return load(z.namelist(), z.read)


def protocol(old, new, policies, design):
    """Require the same catalog, software, grants and rules except the specified quotas."""
    same(new, dict(old, config=dict(old['config'], policies=policies)), 'Unexpected plan change')
    same(design['source_plan_sha256'], PINS['original']['plan'], 'Wrong design parent')
    same(design['source_receipt_sha256'], PINS['original']['receipt'], 'Wrong pilot receipt')
    p = design['diagnostic']
    labels = [(seed, method) for seed in p['seeds'] for method in p['methods']]
    prior = old['config']['policies']
    check(len(prior) == len(labels) + 6 and set(old['config']['rules']) == set(RULES),
          'Original schedules or rule set')
    check([s['domain'] for s in p['strata']] == list(DOMAINS), 'Unexpected strata')
    expected = []
    for j, (seed, method) in enumerate(labels):
        policy = prior[j]
        check((policy['seed'], policy['method']) == (seed, method), 'Selector changed')
        for case, stratum in zip(policy['allowed_cases'], p['strata'], strict=True):
            check(case.startswith(stratum['domain'] + '.'), 'Unexpected grant')
            expected.append(dict(policy, allowed_cases=[case], budget=dict(
                episodes=stratum['episodes'], sim_ticks=stratum['sim_ticks'], model_calls=0)))
    same(policies, expected, 'Mismatch in permitted policy changes')
    return labels


def score_record(data, row, name, end, warm, wall_s):
    """Recover the decision digest and paired counters from the original per-rule member."""
    record = json.loads(data)
    elapsed = record.pop('elapsed_ns')
    check(type(elapsed) is int and 0 < elapsed <= wall_s * 10**9, 'Pair wall budget')
    metrics, scores, wire = record['metrics'], record['scores'], record['wire']
    check(wire['streams'] == 2 and wire['samples_per_stream'] == end and
          set(scores) == {'reference', 'case'}, 'Missing stream or unequal length')
    check(not metrics['prefix_score_mismatch_s'] and metrics['formal_rank'] is None
          and metrics['admitted'] is False, 'Prefix or scope')
    output = []
    for arm, key in zip(metrics['arms'], ('reference', 'case'), strict=True):
        check(arm['arm'] == key and arm['status'] == 'COMPLETE' and
              arm['required'] == arm['valid'] == end - warm, 'Unequal scored opportunities')
        stream = scores[key]
        check(len(stream) == end and all(t == u == i and type(v) is float and v in (0., 1.)
              for i, (t, u, v) in enumerate(stream)), 'Incomplete decision clock')
        output.append(b''.join(b'1.0\n' if s[2] else b'0.0\n' for s in stream))
    same(wire['stdout'], dict(bytes=8*end, sha256=digest(b''.join(output)),
                              stream_sha256=list(map(digest, output))), 'Decision wire')
    ref, case = metrics['arms']
    event = row['physical']['onset_s' if row['domain'] == 'water' else 'first_incremental']
    affected = event is not None
    check(ref['consequential'] == 0 and case['consequential'] == int(affected)
          and 0 <= case['timely'] <= int(affected), 'Event support')
    false = ref['false_starts'] + case['false_starts']
    occupied = ref['occupied'] + case['occupied']
    clean = ref['clean'] + case['clean']
    check(0 <= occupied <= clean and clean > 0, 'Clean time')
    reasons = [tag for tag, flag in [('FALSE_STARTS', false*3600 > clean),
               ('OCCUPANCY', occupied*50 > clean), ('NO_EVENTS', not affected)] if flag]
    same([metrics['eligible'], metrics['reasons']], [not reasons, reasons], 'Eligibility')
    result = dict(eligible=not reasons, timely=bool(case['timely']) if affected else None,
                  timely_eligible=bool(case['timely'] and not reasons), reasons=reasons,
                  clean_s=clean, occupied_clean_s=occupied, false_starts=false,
                  scored=2*(end-warm), scores_sha256=identity(scores))
    same(row['results'][name], result, 'Decision summary ' + name)
    return identity([result['scores_sha256'], wire]), identity(metrics)


def counters(rows, name):
    values = [r['results'][name] for r in rows]
    return dict(affected=sum(v['timely'] is not None for v in values),
                **{k: sum(v[k] for v in values) for k in COUNTERS})


def allowance(n, ticks, scored, withheld=0):
    return dict(planned=n+withheld, withheld=withheld, episodes=2*n, sim_ticks=ticks,
                scored=scored, model_calls=0)


def track_check(name, plan, track, members, policy, quota, seen):
    fixed = name == 'fixed'
    catalog = plan['fixed' if fixed else 'diagnostic']
    rows, slots = track['observations'], track['indices']
    check(len(rows) == len(slots) == len(set(slots)), 'Duplicate or missing visit')
    if fixed:
        same(slots, [j for j, c in enumerate(catalog) if c['status'] == 'verified'], 'Fixed roster')
        check(track['transcript_sha256'] is None, 'Unexpected selector on fixed track')
    else:
        transcript = pinned(members.pop(name + '/transcript.json'), track['transcript_sha256'], name)
        same(transcript['indices'], slots, 'Selected order')
        check(len(transcript['turns']) == len(rows), 'Missing choice')
    ticks = scored = 0
    rules = {k: identity(rule) for k, rule in plan['config']['rules'].items()}
    for j, (idx, row) in enumerate(zip(slots, rows, strict=True), 1):
        base = f'{name}/turn_{j:03d}/'
        check(type(idx) is int and 0 <= idx < len(catalog), 'Slot outside catalog')
        cell, domain = catalog[idx], row['domain']
        check(cell['status'] == 'verified' and cell['physical_id'] == row['physical_id']
              and cell['observation_sha256'] == row['public_sha256'] and cell['domain'] == domain
              and domain in DOMAINS and set(row['results']) == set(RULES), 'Exposure mismatch')
        end, warm = (3600, 60) if domain == 'water' else (310 if fixed else 301, 1)
        charge = allowance(1, 2*end, 2*(end-warm))
        same(json.loads(members.pop(base+'reservation.json')),
             dict(index=idx, cell=cell, participants=rules, charge=charge), 'Unequal reservation')
        if not fixed:
            choice = json.loads(members.pop(base+'choice.json'))
            same(choice, transcript['turns'][j-1], 'Choice')
            check(choice['turn'] == j and choice['episodes'] == 2 and choice['sim_ticks'] == 2*end
                  and any(c.startswith(domain + '.') for c in policy['allowed_cases']), 'Turn charge')
        ticks += charge['sim_ticks']
        scored += charge['scored']
        evidence = {}
        for rule in RULES:
            wire, evidence[rule] = score_record(members.pop(base+rule+'.json'), row, rule,
                                                end, warm, plan['config']['wall_per_pair_s'])
            key = row['public_sha256'], rule
            check(seen['public'].setdefault(key, wire) == wire, 'Different scores or wire on same pair')
        signature = identity([row, evidence])
        check(seen['physical'].setdefault(row['physical_id'], signature) == signature,
              'Different paired results or raw metrics on repeated evidence')
    bill = allowance(len(rows), ticks, scored, len(catalog)-len(rows) if fixed else 0)
    if fixed:
        same(bill, plan['fixed_allocation'], 'Fixed allocation')
    else:
        check(all(transcript[k] == bill[k] for k in ('episodes', 'sim_ticks', 'scored', 'model_calls'))
              and all(bill[k] <= limit for k, limit in policy['budget'].items()), 'Transcript budget')
        if quota:
            same(bill, allowance(quota['pairs'], quota['sim_ticks'], quota['opportunities']),
                 'Incomplete domain allocation')
            check(transcript['stop'] == 'episodes' and all(r['domain'] == quota['domain'] for r in rows),
                  'Wrong stratum')
    domains = {}
    for d in DOMAINS:
        rr = [r for r in rows if r['domain'] == d]
        if rr:
            domains[d] = dict(pairs=len(rr), participants={r: counters(rr, r) for r in RULES})
    totals = dict(domains=domains, allowance_per_detector=bill)
    same(track, dict(**totals, observations=rows, indices=slots,
                     transcript_sha256=track['transcript_sha256'], **SCOPE), 'Track summary')
    return dict(**totals, turns=len(rows))


def verify(source, version, plan, audit, design, seen):
    pins = PINS[version]
    receipt, members = ledger(source, pins)
    labels = dict(version=plan['config']['version'], plan_sha256=pins['plan'], **SCOPE)
    same({k: v for k, v in receipt.items() if k not in ('files', 'elapsed_ns')},
         labels, 'Receipt provenance')
    summary = pinned(members.pop('summary.json'), pins['summary'], 'Summary')
    policies = [None, *plan['config']['policies']]
    same(json.loads(members.pop('enrollment.json')),
         dict(plan_sha256=pins['plan'], tracks=len(policies), order=['fixed', 'diagnostic'], **SCOPE),
         'Enrollment')
    tracks = {}
    for j, policy in enumerate(policies):
        key = f'diagnostic_{j:02d}' if j else 'fixed'
        quota = design['strata'][(j-1) % 2] if j and version == 'matched' else None
        tracks[key] = track_check(key, plan, summary[key], members, policy, quota, seen)
    check(not members and set(summary) == set(tracks), 'Unaccounted record')
    pairs = len(RULES)*sum(t['turns'] for t in tracks.values())
    decisions = len(RULES)*sum(t['allowance_per_detector']['scored'] for t in tracks.values())
    same(audit, dict(**labels, verified=True, receipt_sha256=pins['receipt'], tracks=tracks,
                     participant_pairs=pairs, checked_decisions=decisions, partition=plan['partition']),
         'Mismatch against external audit')
    return summary, dict(tracks=len(tracks), participant_pairs=pairs, checked_decisions=decisions,
                         sealed_files=len(receipt['files']), **pins)


def span(values):
    data = list(values)
    return [min(data), max(data)] if data else None


def support(rows, domain):
    subset = [r for r in rows if r['domain'] == domain]
    data = [r['physical']['excess_l' if domain == 'water' else 'excess'] for r in subset]
    rules = {}
    for rule in RULES:
        totals = counters(subset, rule)
        n = totals['affected']
        totals.update(timely=sum(r['results'][rule]['timely'] is True for r in subset),
                      timely_eligible_per_affected=totals['timely_eligible']/n if n else None)
        rules[rule] = totals
    affected = rules[RULES[0]]['affected']
    return dict(visits=len(subset), affected=affected, no_event=len(subset)-affected,
                distinct_physical=len({r['physical_id'] for r in subset}),
                distinct_public=len({r['public_sha256'] for r in subset}),
                by_join=dict(Counter(r['join'] for r in subset)),
                excess_unit='L' if domain == 'water' else 'additional_misses',
                excess_range=span(data), mean_excess=math.fsum(data)/len(data) if data else None,
                support='unvisited' if not subset else 'no_event' if not affected else 'affected',
                rules=rules)


def slots(*tracks):
    return [(idx, row) for track in tracks for idx, row in
            zip(track['indices'], track['observations'], strict=True)]


def exposure(items):
    rows = [r for _, r in items]
    domains = {d: support(rows, d) for d in DOMAINS}
    return dict(visits=len(rows), visits_by_slot=dict(Counter(str(idx) for idx, _ in items)),
                scored_per_rule=counters(rows, RULES[0])['scored'],
                timely_eligible={rule: counters(rows, rule)['timely_eligible'] for rule in RULES},
                domains=domains)


def schedule(items):
    s = exposure(items)
    counts = s['domains']
    return dict(indices=[i for i, _ in items], water=counts['water']['visits'],
                robot=counts['robot']['visits'], scored_per_rule=s['scored_per_rule'],
                affected_ceiling=sum(d['affected'] for d in counts.values()),
                water_excess_l_range=counts['water']['excess_range'],
                timely_eligible=s['timely_eligible'])


def difference(left, right):
    """Signed right minus left. Never treat a repeated visit as a new record."""
    a, b = dict(left), dict(right)
    check(len(a) == len(left) and len(b) == len(right), 'Repeated pair within a schedule')
    common = sorted(a.keys() & b.keys())
    for k in common:
        same(a[k], b[k], 'Changed pair on overlap')
    av, bv = schedule(left), schedule(right)
    return dict(shared=common, removed=sorted(a.keys() - b.keys()), added=sorted(b.keys() - a.keys()),
                checked_pair_rules=len(common)*len(RULES), disagreements=0 if common else None,
                scored_per_rule_delta=bv['scored_per_rule']-av['scored_per_rule'],
                affected_delta=bv['affected_ceiling']-av['affected_ceiling'],
                timely_eligible_delta={r: bv['timely_eligible'][r]-av['timely_eligible'][r]
                                       for r in RULES})


def observed_bounds(items, sessions):
    """Ceilings use only observed physical events. No credit forecasts for unseen inputs."""
    distinct = dict(items)
    strata = {}
    for d in DOMAINS:
        rows = [r for r in distinct.values() if r['domain'] == d]
        strata[d] = dict(distinct=len(rows), affected=counters(rows, RULES[0])['affected'],
                         timely_eligible_per_distinct_pair_range={
                             name: span(int(r['results'][name]['timely_eligible']) for r in rows)
                             for name in RULES})
    visits = [schedule(s) for s in sessions.values()]
    return dict(observed_distinct=strata, water_slots_per_session=span(v['water'] for v in visits),
                affected_ceiling_per_session=span(v['affected_ceiling'] for v in visits),
                scored_per_rule_per_session=span(v['scored_per_rule'] for v in visits),
                timely_eligible_per_session={
                    r: span(v['timely_eligible'][r] for v in visits) for r in RULES},
                timely_eligible_equals_water_slots=[
                    r for r in RULES if all(v['timely_eligible'][r] == v['water'] for v in visits)])


def describe(sessions, design):
    items = [item for values in sessions.values() for item in values]
    by_method, contrasts = {}, {}
    for method in design['methods']:
        data = [item for seed in design['seeds'] for item in sessions[seed, method]]
        by_method[method] = exposure(data)
        if method != 'first':
            contrasts[method] = {str(seed): difference(sessions[seed, 'first'], sessions[seed, method])
                                 for seed in design['seeds']}
    return dict(overall=exposure(items), observed_bounds=observed_bounds(items, sessions),
                methods=by_method,
                method_total_timely_eligible_range={
                    r: span(v['timely_eligible'][r] for v in by_method.values()) for r in RULES},
                method_minus_first_by_seed=contrasts)


def analyze(old, new, labels, design, catalog):
    same(old['fixed'], new['fixed'], 'Fixed observations changed')
    prior, matched, comparisons = {}, {}, []
    for j, key in enumerate(labels):
        prior[key] = slots(old[f'diagnostic_{j+1:02d}'])
        matched[key] = slots(new[f'diagnostic_{2*j+1:02d}'], new[f'diagnostic_{2*j+2:02d}'])
        a, b = schedule(prior[key]), schedule(matched[key])
        check(len(prior[key]) == len(matched[key]) == 4 and
              b['scored_per_rule'] == design['expected_opportunities_per_method_per_seed'],
              'Matched budget mismatch')
        comparisons.append(dict(seed=key[0], method=key[1], original=a, matched=b,
                                matched_minus_original=difference(prior[key], matched[key])))
    fixed = exposure(slots(old['fixed']))
    fixed.update(summary_identity=identity(old['fixed']), checked_pair_rules=fixed['visits']*len(RULES),
                 disagreements=0, allowance=old['fixed']['allowance_per_detector'])
    pool = {d: dict(verified=sum(c['status'] == 'verified' and c['domain'] == d for c in catalog),
                    withheld_indices=[k for k, c in enumerate(catalog)
                                      if c['status'] == 'withheld' and c['domain'] == d])
            for d in DOMAINS}
    before, after = describe(prior, design), describe(matched, design)
    deltas = {}
    for method in design['methods']:
        a, b = before['methods'][method], after['methods'][method]
        deltas[method] = dict(scored_per_rule=b['scored_per_rule']-a['scored_per_rule'],
                              timely_eligible={r: b['timely_eligible'][r]-a['timely_eligible'][r]
                                               for r in RULES},
                              visits={d: b['domains'][d]['visits']-a['domains'][d]['visits']
                                      for d in DOMAINS})
    a = dict(item for v in prior.values() for item in v)
    b = dict(item for v in matched.values() for item in v)
    return dict(fixed=fixed, diagnostic_catalog=pool, original=before, matched=after,
                matched_minus_original_by_method=deltas, per_schedule=comparisons,
                distinct_shared_slots=sorted(a.keys() & b.keys()),
                shared_pair_rule_checks=len(a.keys() & b.keys()) * len(RULES),
                shared_pair_disagreements=0 if a.keys() & b.keys() else None,
                all_contrasts_distinct=exposure(sorted((a | b).items())))


def default_source(name):
    run = RUNS / name
    return run if run.is_dir() else DOC / (name + '.zip')


def compare(original=None, matched=None):
    sources = [Path(original) if original else default_source('exam01'),
               Path(matched) if matched else default_source('matched01')]
    plans = [DOC/'plan01.json', DOC/'matched-plan.json']
    audits = [DOC/'audit01.json', DOC/'matched-audit.json']
    files = [DESIGN, DOC/'matched-policies.json', *plans, *audits,
             *(p/'receipt.json' if p.is_dir() else p for p in sources)]
    missing = [str(p) for p in files if not p.is_file()]
    if missing:
        return dict(status='pending', verified=False, missing=missing, **SCOPE)
    spec = document(DESIGN, DESIGN_PIN)
    policies = document(DOC/'matched-policies.json', POLICIES_PIN)
    loaded = [document(p, PINS[k]['plan']) for k, p in zip(PINS, plans, strict=True)]
    labels = protocol(*loaded, policies, spec)
    summaries, checked = [], {}
    seen = dict(public={}, physical={})
    for key, path, plan, audit in zip(PINS, sources, loaded, audits, strict=True):
        summary, checked[key] = verify(path, key, plan, document(audit, PINS[key]['audit']),
                                       spec['diagnostic'], seen)
        summaries.append(summary)
    result = analyze(*summaries, labels, spec['diagnostic'], loaded[0]['diagnostic'])
    total = sum(c['participant_pairs'] for c in checked.values())
    return dict(version='plantarena.boundary.matched.review.v1', verified=True, status='verified',
                design_sha256=DESIGN_PIN, matched_policies_sha256=POLICIES_PIN, evidence=checked,
                audit_including_controls=dict(distinct_physical_pairs=len(seen['physical']),
                    distinct_public_pair_rules=len(seen['public']),
                    repeated_pair_rule_checks=total-len(seen['public']), disagreements=0),
                interpretation=[
                    'All six additional original controls are verified and excluded from contrasts.',
                    'Indices are zero-based. Each visit includes reference and case. Rates are null without an event.',
                    'Shortage ranges are observed excess over reference in litres. The ceiling counts visits with a consequential event.',
                    'Identical physical outcomes, metrics and public decisions are required on overlap. Elapsed time can differ.',
                    'Strata restart selection. A single robot slot cannot measure within-stratum adaptation.',
                    'This is a census of reused public schedules. It supports no causal, population or ranking claim.'],
                **result, **SCOPE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--original', type=Path, help='Original exam directory or ZIP')
    parser.add_argument('--matched', type=Path, help='Matched exam directory or ZIP')
    parser.add_argument('--output', type=Path, help='Fresh JSON file, otherwise stdout')
    args = parser.parse_args()
    try:
        result = compare(args.original, args.matched)
        text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        if result['status'] == 'pending':
            print(text)
            return 2
        if args.output:
            with args.output.open('x', encoding='utf-8', newline='\n') as f:
                f.write(text + '\n')
            print(json.dumps(dict(verified=True, sha256=digest(args.output.read_bytes()))))
        else:
            print(text)
        return 0
    except (OSError, BadZipFile, ValueError, TypeError, KeyError, IndexError) as exc:
        parser.exit(1, f'Matched comparison failed: {exc}\n')


if __name__ == '__main__':
    raise SystemExit(main())
