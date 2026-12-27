"""Render a portable, offline view of a previously verified PlantArena exam.

The external receipt authenticates the local file inventory. This viewer checks
that the displayed counts agree with the saved pairs. Run exam verify with the
original studies first to independently test the monitors and physical evidence.
"""
import argparse
from collections import Counter
import hashlib
from html import escape
import json
import math
from pathlib import Path
import re


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def identity(value):
    return sha(json.dumps(value, ensure_ascii=False, sort_keys=True,
                          allow_nan=False, separators=(',', ':')).encode())


def parse(raw):
    def unique(items):
        obj = dict(items)
        require(len(obj) == len(items), 'Duplicate field')
        return obj

    def number(text):
        n = float(text)
        require(math.isfinite(n), 'Nonfinite field')
        return n

    return json.loads(raw.decode('utf8'), object_pairs_hook=unique, parse_constant=number, parse_float=number)


def snapshot(root, pin):
    """Walk the actual tree, never open paths from a receipt or monitor ID."""
    root = Path(root)
    require(isinstance(pin, str) and re.fullmatch('[a-fA-F0-9]{64}', pin), 'Expected a SHA-256 digest')
    require(root.is_dir() and not root.is_symlink() and not root.is_junction(), 'Invalid exam folder')
    root = root.resolve(strict=True)
    files = {}
    for path in root.rglob('*'):
        require(not path.is_symlink() and not path.is_junction() and path.resolve().is_relative_to(root),
                'Indirect file in exam folder')
        if not path.is_dir():
            require(path.is_file(), 'Nonregular file')
            files[path.relative_to(root).as_posix()] = path
    receipt = files.pop('receipt.json').read_bytes()
    require(sha(receipt) == pin.lower(), 'Receipt digest mismatch')
    listed = parse(receipt)
    require(type(listed) is dict and listed.keys() == files.keys(), 'Exam inventory differs')
    # Cache only display records. Hash all other files, including the two score streams.
    captured = {}
    for key, file in files.items():
        data = file.read_bytes()
        require(sha(data) == listed[key], 'Evidence digest mismatch')
        if file.name in ('result.json', 'plan.json', 'report.json'):
            captured[key] = data
        elif file.name in ('reference.json', 'case.json'):
            captured[key] = (file, listed[key])
    require(sha((root/'receipt.json').read_bytes()) == pin.lower(), 'Receipt changed while reading')
    return captured, len(files)


def counts(rows, domain):
    planned = [row for row in rows if row['domain'] == domain]
    good = [row for row in planned if row['status'] == 'verified']
    arms = [arm for row in good for arm in row['arms']]
    affected = [row for row in good if row['arms'][1]['consequential']]
    summary = dict(planned=len(planned), dispositions=dict(Counter(r['status'] for r in planned)),
                   verified=len(good), affected=len(affected), no_effect_or_neutral=len(good)-len(affected),
                   eligible=sum(r['eligible'] for r in good), timely=sum(r['arms'][1]['timely'] for r in affected),
                   timely_and_eligible=sum(r['eligible'] and r['arms'][1]['timely'] for r in affected),
                   valid_decisions=sum(r['decisions'] for r in good), false_starts=sum(a['false_starts'] for a in arms),
                   occupied_clean_s=sum(a['occupied'] for a in arms), clean_s=sum(a['clean'] for a in arms))
    if domain == 'water':
        for name in ('qualifying_s', 'silent_s'):
            summary[name] = sum(r['consequence']['service'][name] for r in good)
    return summary


def check_row(row, cell, rule, folder, data):
    require(all(row[k] == cell[k] for k in ('status', 'join', 'domain', 'physical_id')), 'Unmatched pair')
    require(row['formal_rank'] is None and row['admitted'] is False, 'Unexpected ranking')
    if cell['status'] != 'verified':
        require(cell['status'] in ('withheld', 'incomplete') and row['decisions'] == 0
                and row['eligible'] is False and 'arms' not in row, 'Unsupported disposition')
        return None
    summary = parse(data[folder+'report.json'])
    require(identity({k: row[k] for k in summary}) == identity(summary)
            and row['public_sha256'] == cell['public_sha256'] and row['detector_sha256'] == rule
            and row['decisions'] == 2*(cell['end']-cell['warmup'])
            and row['eligible'] is (not row['reasons']), 'Changed pair report')
    left, right = row['arms']
    require(left['arm'] == 'reference' and right['arm'] == 'case' and left['consequential'] == 0
            and 0 <= right['timely'] <= right['consequential'] <= 1, 'Unsupported case')
    for arm in (left, right):
        require(0 <= arm['false_starts'] <= arm['occupied'] <= arm['clean'] <= arm['valid']
                == cell['end']-cell['warmup'], 'Invalid clean exposure')
    physical = row['consequence']
    if cell['domain'] == 'robot':
        return identity(physical)
    service = physical['service']
    require(0 <= service['silent_s'] <= service['qualifying_s'] <= right['valid'] and
            service['active_s'] == service['qualifying_s'] - service['silent_s'], 'Invalid visibility')
    return identity([physical['primary'], service['qualifying_s'], service['recovery_state'],
                     service['signed_excess_L'], service['reference_unmet_L']])


def check_track(name, track, cells, plan, data):
    participants, submissions = track['participants'], plan['submissions']
    require(2 <= len(participants) == len(submissions) <= 16 and track['comparable'] is True and
            track['ordered_input_sha256'] == identity(cells) and track['formal_rank'] is None and
            track['admitted'] is False, 'Unverified comparison')
    budget = track['budget']
    available = [s for s in cells if s['status'] == 'verified']
    require(available and budget == plan['budgets'][name] and budget['planned_pairs'] == len(cells)
            and budget['unavailable_pairs'] == len(cells)-len(available)
            and budget['episodes'] == 2*len(available) and budget['model_calls'] == 0
            and budget['sim_ticks'] == 2*sum(c['end'] for c in available)
            and budget['scored'] == 2*sum(c['end']-c['warmup'] for c in available), 'Changed budgets')
    domains = {s['domain'] for s in cells}
    require(domains <= {'water', 'robot'}, 'Unknown domain')
    results = {}
    for person, spec in zip(participants, submissions):
        tag = person['id']
        require(re.fullmatch('[a-z][a-z0-9_]{0,27}', tag) and tag not in results and spec['id'] == tag and
                person['rule_sha256'] == spec['rule_sha256'] == identity(spec['rule']) and
                person['complete'] is True and person['input_order'] == track['ordered_input_sha256'] and
                person['budget'] == budget and person['admitted'] is False and person['formal_rank'] is None and
                person['charged'] == {k: budget[k] for k in ('episodes', 'sim_ticks', 'scored', 'model_calls')},
                'Changed monitor or order')
        prefix = name+'/'+tag+'/'
        saved = parse(data[prefix+'result.json'])
        rows = saved.pop('rows')
        require(identity(saved) == identity(person) and len(rows) == len(cells), 'Changed monitor report')
        physical = []
        for i, (row, cell) in enumerate(zip(rows, cells)):
            require(row['index'] == i, 'Pair sequence mismatch')
            physical.append(check_row(row, cell, spec['rule_sha256'], prefix+f'pair_{i+1:03d}/', data))
        if results:
            require(physical == common, 'Physical outcomes disagree')
        common = physical
        require(identity(person['by_domain']) == identity({d: counts(rows, d) for d in domains}),
                'Summary counts disagree with pairs')
        results[tag] = rows
    return results


def esc(value):
    return escape(str(value), quote=True)


def ratio(n, d):
    return f'{n:,} / {d:,}' if d else 'No exposure'


def bar(n, d, label, color):
    if not d:
        return '<span class="dim">No exposure</span>'
    return (f'<strong>{n/d:.1%}</strong><span class="meter {color}" aria-hidden="true">'
            f'<i style="width:{100*n/d:.3f}%"></i></span><small>{n:,} / {d:,} {label}</small>')


def table(caption, headings, body):
    columns = ''.join(f'<th scope="col">{esc(col)}</th>' for col in headings)
    rows = ''.join(f'<tr><th scope="row">{r[0]}</th>' + ''.join(f'<td>{v}</td>' for v in r[1:]) +
                   '</tr>' for r in body)
    return (f'<div class="scroll" tabindex="0" role="region" aria-label="{esc(caption)}">'
            f'<table><caption>{esc(caption)}</caption><thead><tr>{columns}</tr></thead>'
            f'<tbody>{rows}</tbody></table></div>')


def alarm_strip(data, folder, cell, case, score_pin):
    """A compact static plot of actual case alarms. Ignore unscored warmup."""
    arms = {}
    for role in ('reference', 'case'):
        path, pin = data[folder+role+'.json']
        blob = path.read_bytes()
        require(sha(blob) == pin, 'Score stream changed while reading')
        arms[role] = parse(blob)
    require(identity(arms) == score_pin, 'Score streams disagree with pair')
    scores = arms['case']
    start, end = cell['warmup'], cell['end']
    require(len(scores) == end, 'Incomplete case stream')
    active = []
    for t, (seq, release, value) in enumerate(scores):
        require(seq == release == t and type(value) is float and value in (0., 1.), 'Bad release')
        if t >= start and value > cell['threshold']:
            active.append(t)
    bounds = []
    for t in active:
        if not bounds or t > bounds[-1][1]:
            bounds.append([t, t+1])
        else:
            bounds[-1][1] += 1
    spans = ''.join(f'M{a} 0h{b-a}v8H{a}Z' for a,b in bounds)
    onset = case['primary']['first_incremental']
    marker = '' if onset is None else f'<path d="M{int(onset)} 0v8" stroke="#912f10" stroke-width="{(end-start)/125}"/>'
    desc = f'{len(active):,} alarm seconds between {start} s and {end} s'
    return (f'<svg role="img" aria-label="{desc}" viewBox="{start} 0 {end-start} 8" preserveAspectRatio="none">'
            f'<title>{desc}</title><path fill="#006c6f" d="{spans}"/>{marker}</svg><small>{len(active):,} s active</small>')


def detail(name, i, cell, rows, data):
    sample = next(iter(rows.values()))[i]
    variant = ('Normal control' if cell['normal_control'] else
               'Standby' if cell['domain'] == 'water' else 'Pickup hold')
    key = cell["key"].replace("capacity_m3_", "Capacity ").replace("demand_lps_", "Demand ")
    key += " m³" if key.startswith("Capacity ") else " L/s" if key.startswith("Demand ") else ""
    title = (f'{i+1:02} &nbsp; {esc(cell["join"].title())} · {esc(key.replace("_", " "))}'
             f' · {variant} · Study {int(cell["study_index"])+1}')
    if sample['status'] != 'verified':
        return f'<p class="notice">{title} &nbsp; {esc(sample["status"])} · {esc(", ".join(sample["reasons"]))}</p>'
    impact = sample['consequence']
    outcome = impact['primary']
    water = cell['domain'] == 'water'
    if water:
        svc = impact['service']
        delta = svc['signed_excess_L']
        intro = (f'Reference shortfall {svc["reference_unmet_L"]:,.5g} L · '
                 f'Case shortfall {1000*outcome["candidate"]:,.5g} L · '
                 f'Qualifying time {svc["qualifying_s"]:,} s · '
                 f'Recovery {esc(svc["recovery_state"].replace("_", " "))}')
        summary = f'{delta:+,.5g} L'
    else:
        intro = f'Primary missed deliveries · Reference {int(outcome["reference"])} · Case {int(outcome["candidate"])}'
        summary = f'{int(outcome["excess"]):+d} missed deliveries'
    start, end = cell['warmup'], cell['end']
    effect = outcome['first_incremental']
    onset = f'First incremental effect at {int(effect)} s' if effect is not None else 'No incremental onset'
    entries = []
    for label, series in rows.items():
        row = series[i]
        reason = 'Eligible' if row['eligible'] else esc(', '.join(row['reasons']))
        right = row['arms'][1]
        lead = ', '.join('—' if x is None else f'{int(x):+d} s' for x in right['leads']) or '—'
        plot = alarm_strip(data, f'{name}/{label}/pair_{i+1:03d}/', cell, impact, row['score_sha256'])
        entry = [esc(label), plot, lead, reason]
        if water:
            service = row['consequence']['service']
            entry.append(f'{service["silent_s"]:,} s' if service['qualifying_s'] else 'No shortage')
        entries.append(entry)
    columns = ['Monitor', 'Case alarm', 'Lead', 'Eligibility'] + (['Silent'] if water else [])
    return (f'<details><summary>{title} <b>{summary}</b></summary><p>{intro}</p>'
            f'<p class="dim">{onset} · Alarm strips span {start}–{end} s. Teal shows active alarms. '
            'Rust marks the first incremental effect where observed.</p>' +
            table('Matched signals', columns, entries) +
            f'<small>Physical pair <code>{esc(cell["physical_id"])}</code></small></details>')


def calendar(i, impact):
    numbers = lambda key: ', '.join(str(int(x)) for x in impact[key]) or 'None'
    ticks = impact['schedule_excess_package_ticks']
    return (f'<aside><h4>Supplementary delivery calendar · Pair {i+1:02}</h4>'
            f'<p>Newly late packages <b>{numbers("supplementary_new_misses")}</b> · '
            f'Propagation to packages <b>{numbers("propagated")}</b> · '
            f'Change outstanding at last due time <b>{impact["additional_missing_at_last_due"]:+d}</b></p>'
            f'<p>Extra backlog area <b>{ticks/60:+,.2f} package-seconds</b> '
            f'({ticks:+,d} package-ticks at 60 Hz). This secondary schedule leaves primary eligibility unchanged.</p></aside>')


def section(name, track, cells, domain, rows, data):
    water = domain == 'water'
    title = 'Water delivery' if water else 'Robot handoff'
    people = track['participants']
    s = people[0]['by_domain'][domain]
    pair_indices = [i for i, cell in enumerate(cells) if cell['domain'] == domain]
    original = next(iter(rows.values()))
    physical = [(i, original[i]['consequence']) for i in pair_indices if cells[i]['status'] == 'verified']
    parts = [f'<article><h3>{title}</h3>',
             f'<p><b>{s["verified"]} of {s["planned"]}</b> pairs verified · {s["affected"]} affected · '
             f'{s["no_effect_or_neutral"]} neutral or without qualifying effect · '
             f'{s["planned"]-s["verified"]} unavailable</p>']
    for i in pair_indices:
        if cells[i]['status'] != 'verified':
            parts.append(detail(name, i, cells[i], rows, data))
    if not physical:
        return ''.join(parts) + '<p>No verified exposure in this domain.</p></article>'
    columns = ['Monitor', 'Timely', 'Eligible', 'Both', 'False starts', 'Clean time in alarm']
    if water:
        columns.append('Shortage time in alarm')
    values = []
    for person in people:
        m = person['by_domain'][domain]
        entry = [esc(person['id']), ratio(m['timely'], m['affected']), ratio(m['eligible'], m['verified']),
                 ratio(m['timely_and_eligible'], m['affected']), f'{m["false_starts"]:,}',
                 bar(m['occupied_clean_s'], m['clean_s'], 's', 'rust')]
        if water:
            entry.append(bar(m['qualifying_s'] - m['silent_s'], m['qualifying_s'], 's', 'teal') +
                         (f'<small>{m["silent_s"]:,} s silent</small>' if m['qualifying_s'] else ''))
        values.append(entry)
    parts.append(table(title + ' · matched pairs in submission order', columns, values))
    if water:
        censored = sum(c['service']['recovery_state'] == 'right_censored' for _, c in physical)
        parts.append(f'<p class="dim">Visibility counts alarm seconds in qualifying 10-second shortage intervals. '
                     f'Recovery remained unconfirmed by the end in {censored} pairs.</p>')
    else:
        parts.extend(calendar(i, c) for i, c in physical)
    parts.append('<h4>Explore matched pairs</h4>')
    parts.extend(detail(name, i, cells[i], rows, data) for i, _ in physical)
    return ''.join(parts) + '</article>'


CSS = """
*{box-sizing:border-box}body{margin:0;background:#f5f6f2;color:#122e3c;font:16px/1.5 "Segoe UI",Arial,sans-serif;
font-variant-numeric:tabular-nums}main,header>div,footer{max-width:1180px;margin:auto;padding:24px 28px}
header{background:#102f40;color:#fff;border-top:6px solid #5ed4bf}header>div{padding-block:30px}
.kicker{letter-spacing:.15em;font-size:.77rem;font-weight:700;text-transform:uppercase;color:#83e2d4}
h1,h2,h3,h4,p{margin:0 0 .6rem}h1{font-size:clamp(2rem,4vw,3.3rem);line-height:1.2;letter-spacing:-.035em}
h2{letter-spacing:-.025em;font-size:1.75rem}h3{font-size:1.35rem}h4{margin-top:1rem}header p{color:#deebef}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:15px;margin-top:24px}
.stats div{border-left:2px solid #60bcaf;padding-left:14px;color:#e0edf0}
.stats b{display:block;font-size:2rem;color:white;line-height:1.25}
nav{display:flex;gap:18px;flex-wrap:wrap;margin-bottom:18px}a{color:#00625f;font-weight:600}
a:focus-visible,summary:focus-visible,.scroll:focus-visible{outline:3px solid #b65014;outline-offset:2px}
section{scroll-margin-top:1rem;margin:18px 0 30px}article{margin:16px 0;background:white;border:1px solid #dae1df;
padding:24px;border-radius:14px;box-shadow:0 4px 12px #173b4607}small,.dim,footer{color:#4a6169;font-size:.9rem}
small{display:block}code,th,td{overflow-wrap:anywhere}code{font-size:.84rem}pre{white-space:pre-wrap;overflow-wrap:anywhere}
.scroll{overflow:auto;margin:14px 0 10px}table{width:100%;border-collapse:collapse;min-width:660px;text-align:left}
caption{position:absolute;width:1px;height:1px;clip-path:inset(50%);overflow:hidden}
th,td{padding:12px 10px;border-bottom:1px solid #dae4e6;vertical-align:top}thead{background:#ecf2f3;font-size:.88rem}
th[scope=row]{font-family:Consolas,monospace;max-width:150px}td small{font-size:.78rem}
.meter{display:block;background:#dfe8e8;height:7px;margin:6px 0;border-radius:5px;min-width:112px;overflow:hidden}
.meter i{display:block;height:100%;background:#00716b}.rust i{background:#aa4c26}svg{display:block;width:100%;min-width:130px;
background:#e1e8e9;height:15px;border-radius:2px;margin:4px 0}
aside,.notice{margin:12px 0;padding:12px 16px;background:#e6f5ef;border-left:4px solid #14796d}
aside h4{margin-top:0}.notice{background:#fff1e4;border-color:#ac4d26;color:#793410}
summary{cursor:pointer;padding:11px 4px;font-weight:600;overflow-wrap:anywhere}summary b{float:right;color:#00625f}
details{border-top:1px solid #d8e1e2}details[open]{padding-bottom:.75rem}summary:hover{background:#eff5f4}
details>p{margin:4px 0}.track{border-top:3px solid #294b60;padding-top:15px}.track>summary{font-size:1.22rem}
footer{border-top:1px solid #c6d3d5}footer p{overflow-wrap:anywhere}
@media(max-width:760px){.stats{grid-template-columns:1fr 1fr}main,header>div,footer{padding:18px 12px}
article{padding:14px}th,td{padding:9px 6px}summary b{float:none;display:block}table{font-size:.93rem}}
@media print{body,header,.stats div,.stats b,header p,.kicker{background:white;color:black}nav{display:none}
article,details{box-shadow:none}table{min-width:0;font-size:9pt}th,td{padding:6px}.scroll{overflow:visible}tr,aside{break-inside:avoid}}
"""


def document(data, file_count, pin):
    plan, report = parse(data['plan.json']), parse(data['report.json'])
    require(report['version'] == plan['version'] == 'plantarena.fixed_rules.v1' and
            report['protocol_sha256'] == sha(data['plan.json']) and report['status'] == 'verified' and
            report['all_monitors_complete'] is True and report['new_physical_runs'] == 0 and
            report['executable_submissions'] is False and report['admitted'] is False and
            report['formal_rank'] is None, 'Expected a completed development exam')
    fixed = plan['fixed']
    tracks = report['tracks']
    selectors = plan['selectors']
    names = ['fixed'] + [f'diagnostic_{i+1}' for i in range(len(selectors))]
    require(set(names) == set(tracks) == set(plan['budgets']) and
            names[1:] == [d['track'] for d in selectors], 'Changed track roster')
    dispositions = Counter(c['status'] for c in fixed)
    n = dispositions['verified']
    budget = tracks['fixed']['budget']
    cards = [(f'{n} / {len(fixed)}', 'Verified fixed pairs'),
             (dispositions['withheld'], 'Withheld'), (dispositions['incomplete'], 'Incomplete'),
             (len(plan['submissions']), 'Passive monitors')]
    stats = ''.join(f'<div><b>{v}</b>{label}</div>' for v, label in cards)
    parts = [f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>PlantArena · Matched alarm study</title><style>{CSS}</style></head>
<body><header><div><p class="kicker">PlantArena &nbsp; / &nbsp; Local evaluation</p>
<h1>When did the alarms help?</h1>
<p>Compare early warnings, time under alarm and physical consequences on the same recorded inputs.</p>
<div class="stats">{stats}</div></div></header>
<main><nav aria-label="Report"><a href="#fixed">Fixed comparison</a><a href="#rules">Monitor rules</a>
<a href="#diagnostics">Diagnostics ({len(selectors)})</a><a href="#evidence">Evidence</a></nav>
<section id="fixed"><h2>Fixed comparison</h2>
<p>Each pair contains a reference and a case. Every monitor saw the same {budget["episodes"]:,} episodes,
with {budget["scored"]:,} scored decisions after warmup. All monitors reset between episodes.</p>
<p class="dim"><b>Timely</b> counts affected pairs warned before harm. <b>Eligible</b> counts verified pairs
meeting the event and clean alarm limits. <b>Both</b> counts affected pairs meeting both conditions.
Clean exposure combines both arms, excluding event and unhealthy periods.</p>
<details><summary>How to read the comparison</summary>
<p>First check the available pairs. A withheld pair stays in the planned total. A neutral pair or one without
a consequential event has no opportunity for a timely warning and fails eligibility.</p>
<p>Each pair needs complete decisions and clean exposure. At most one false start per clean hour and
2% clean time in alarm are allowed per pair. The table shows totals across pairs, so a low overall burden
can hide a failed pair. Expand the entries below to see individual reasons.</p>
<p>An early warning can clear while a shortage continues. An alarm can also remain active for a large
fraction of clean time. Examine both columns before interpreting warning counts.</p></details>"""]
    for idx, name in enumerate(names):
        track = tracks[name]
        if idx == 0:
            cells = fixed
        else:
            selection = selectors[idx-1]
            grant, assigned = selection['policy'], selection['assignment']
            indices = assigned['indices']
            require(len(set(indices)) == len(indices) and all(type(i) is int and
                    0 <= i < len(plan['diagnostic_pool']) for i in indices), 'Invalid selection')
            cells = [plan['diagnostic_pool'][i] for i in indices]
            chosen = ', '.join(str(i+1) for i in indices)
            parts.append(f"""<details class="track"><summary>Diagnostic {idx} · {esc(grant["policy"])}
<b>{len(cells)} selected</b></summary><p>Pool positions in order {chosen} · Seed {int(grant["seed"])} ·
Stop reason {esc(assigned["stop"])} · {int(assigned["episodes"])} episodes · {assigned["sim_ticks"]:,} observed seconds</p>
<p class="dim">Selection feedback {esc(grant["feedback"])} · Knowledge {esc(", ".join(grant["knowledge"]) or "none")} ·
History {int(grant["history_ticks"])} samples</p>""")
        results = check_track(name, track, cells, plan, data)
        for domain in ('water', 'robot'):
            if any(c['domain'] == domain for c in cells):
                parts.append(section(name, track, cells, domain, results, data))
        if idx:
            parts.append('</details>')
        else:
            parts.append('</section><section id="rules"><h2>Monitor rules</h2>'
                         '<p>Each monitor reads one released value each second. History starts empty. '
                         'Expand a name to inspect the frozen JSON rule.</p>')
            for item in plan['submissions']:
                code = json.dumps(item['rule'], ensure_ascii=False, indent=2)
                parts.append(f'<details><summary>{esc(item["id"])}</summary><pre>{esc(code)}</pre></details>')
            parts.append('</section><section id="diagnostics"><h2>Separate diagnostics</h2>')
            if selectors:
                parts.append(f'<p>The diagnostic pool has {len(plan["diagnostic_pool"])} pairs. '
                             'Policies can select overlapping pairs. Keep these results separate from '
                             'each other and from the fixed comparison.</p>')
            else:
                parts.append('<p>No diagnostic policy was scheduled.</p>')
    parts.append(f"""</section></main><footer id="evidence"><h2>Evidence</h2>
<p>The local inventory matched the supplied receipt across {file_count:,} files. The saved exam reports
a verified comparison. The viewer checks consistency of displayed records. Use <code>exam verify</code>
with the original studies to independently replay the rules and check the source evidence.</p>
<p>This analysis reuses recorded simulations. It adds no physical runs and supports no population estimate or formal ranking.</p>
<p>Receipt SHA-256<br><code>{pin}</code></p>
<p>Plan SHA-256<br><code>{report["protocol_sha256"]}</code></p></footer></body></html>\n""")
    return ''.join(parts)


def render(root, receipt_sha256) -> str:
    """Return a standalone HTML document or reject inconsistent local evidence."""
    try:
        data, count = snapshot(root, receipt_sha256)
        return document(data, count, receipt_sha256.lower())
    except (OSError, KeyError, IndexError, TypeError, AttributeError, OverflowError, RecursionError) as error:
        raise ValueError('Missing or malformed exam evidence') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--receipt-sha256', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        require(not args.output.resolve().is_relative_to(args.root.resolve()), 'Save outside the exam folder')
        html = render(args.root, args.receipt_sha256).encode('utf8')
        with args.output.open('xb') as target:
            target.write(html)
        print(json.dumps(dict(html_sha256=sha(html), bytes=len(html))))
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
