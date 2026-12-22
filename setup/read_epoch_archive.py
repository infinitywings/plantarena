"""Export or read a small receipt-bound subset of the registered timing pilot.

Use CPython 3.12 with -I -S -B. Only completed arms and enumerated raw inputs
are read. This reader never loads a simulator, a participant or an input module.
Verification covers the subset, not controller streams or the entire receipt.
"""
import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

HELPER = Path(__file__).resolve().with_name('review_epoch_durations.py')
SPEC = importlib.util.spec_from_file_location('duration_arithmetic', HELPER)
d = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(d)
require = d.require
PREVIEW = d.FIRST+(
    '6c9982efe84eea2b957931c609c37811e7607d6eae1d4f39a115f91fc8f182d0',
    '5d04cb6b928b10393177feb4289084a7b5c7b218917497717e160e4c5c0acfbd',
    '6dac6f2cccc317500c88ef6a63eef359cd4e81f60c5c64a6360cbbb7040eae04',
    'f40912cd578425cee5599c302f3ddcf258dc078bfb46e2e548764b3918551480')
BASIC = ('client/result.json', 'server/actor_events.jsonl', 'server/job_protocol.jsonl',
         'server/part_trace.jsonl', 'server/cell_events.jsonl', 'server/resolved_cell_config.json',
         'server/planned_goals.json', 'server/integrated_result.json', 'server/coupling_config.json')
GATES = ('client/start_sync.json', 'server/start_sync.json')
ARCHIVE = 'timing.zip'
UNSAFE = re.compile(rb'(?i)[a-z]:[\\/]|/(?:mnt|home|users|etc|tmp|root|opt|var|private|usr|srv|appdata|windows)/'
                    rb'|\\\\[^\\\s]+\\|bearer |api[_-]?key|credential|access_token|passwd|authorization:'
                    rb'|https?://|private key|\x00')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def roster(count):
    require(type(count) is int and count in (4, 6, 8), 'Unsupported arm roster')
    names = {'protocol.json', 'begun.json'}
    if count == 8:
        names.add('results.json')
    for tag in d.ORDER[:count]:
        names.add(tag+'-audit.json')
        names.update(tag+'/'+name for name in BASIC+(GATES if '_sync_' in tag else ()))
    return names


def load_pins(folder, receipt):
    require(type(receipt) is str and re.fullmatch('[a-fA-F0-9]{64}',receipt), 'Expected external receipt digest')
    path = folder/'receipt.json'
    pins = d.read(path, receipt.lower())
    require(type(pins) is dict and all(type(x) is str and re.fullmatch('[0-9a-f]{64}', x)
            for x in pins.values()) and not UNSAFE.search(path.read_bytes()), 'Malformed inventory')
    return pins


def authenticate(get, count, pins):
    """Only fixed filenames are opened. The receipt never supplies a path."""
    names = roster(count)
    if count == 8:
        require(pins is not None and names <= pins.keys(), 'Final receipt misses a timing member')
    else:
        require(pins is None, 'Do not mix previews with final receipts')
    trusted = {'protocol.json':d.PROTOCOL, 'begun.json':'7f6b0b37f888cc78e9614faf8bd087db7da3f1e4ddfb1bbd164e2817012711fe'}
    for i, tag in enumerate(d.ORDER[:count]):
        key = tag+'-audit.json'
        raw = get(key)
        expected = pins[key] if pins else PREVIEW[i]
        require(digest(raw) == expected, 'Audit digest mismatch')
        trusted[key] = expected
        audit = d.decode(raw)
        require(audit['tag'] == tag and audit['admitted'] is False and audit['formal_rank'] is None, 'Wrong audit')
        has_gate = '_sync_' in tag
        require(all((n in audit['files']) == has_gate for n in GATES), 'Unexpected gate in source')
        for key in BASIC+(GATES if has_gate else ()):
            trusted[tag+'/'+key] = audit['files'][key]
    if pins is not None:
        trusted['results.json'] = pins['results.json']
        require(all(pins[name] == trusted[name] for name in names), 'Original inventory and observed hashes disagree')
    contents = {}
    for name in sorted(names):
        raw = get(name)
        require(digest(raw) == trusted[name], 'Member digest mismatch '+name)
        require(not UNSAFE.search(raw), 'Unexpected fields in data-only artifact')
        contents[name] = raw
    return contents


def physical(contents, tag, registered):
    def obj(name):
        return d.decode(contents[tag+'/'+name])
    def rows(name):
        return [d.decode(x) for x in contents[tag+'/server/'+name+'.jsonl'].splitlines()]
    obs = d.decode(contents[tag+'-audit.json'])['observed']
    require(obj('server/coupling_config.json') == registered['runs'][tag], 'Configuration drift')
    client = obj('client/result.json')
    cell = obj('server/resolved_cell_config.json')
    integrated = obj('server/integrated_result.json')
    require(client['task_success'] is integrated['passed'] is integrated['custody_valid'] is True and
            len(integrated['physical_jobs']) == integrated['physical_deliveries'] == 3, 'Custody failure')
    jobs = client['completed_jobs']
    moves = d.commands(client, obj('server/planned_goals.json'))
    actors, tickets = rows('actor_events'), rows('job_protocol')
    require(len(actors) == 6 and len(tickets) == 7 and not tickets[0]['response']['accepted'], 'Actor count')
    poses = [(d.tick(p['time_s']),p) for p in rows('part_trace')]
    times = [t for t,_ in poses]
    epochs = {d.tick(p['global_time_s'])-t for t,p in poses}
    require(len(epochs) == 1 and 0 < times[0] < 60 and times[-1] >= d.HORIZON and
            all(0 < b-a <= 4 for a,b in zip(times,times[1:])) and
            all(p['job_id'] in jobs or p['job_id'] is None for _,p in poses), 'Incomplete physical trace')
    anchor = epochs.pop()
    ready = dict(poses)[d.RELEASE]
    radius = cell['inspection']['position_tolerance_m']
    require(ready['job_id'] == jobs[0] and ready['input_ready'] and not ready['held_objects'] and
            not ready['process_complete'] and math.dist(ready['part_position'],cell['stations']['input']) < radius,
            'Missing unheld input')
    home = moves[0]['start']
    gate = None
    if '_sync_' in tag:
        gate, sent = (obj('server/start_sync.json'),obj('client/start_sync.json'))
        require(gate['accepted'] is sent['sent'] is True and
                gate['version'] == sent['version'] == 'plantarena.home_barrier.v1' and
                gate['job_id'] == sent['job_id'] == jobs[0] and gate['tick'] == sent['tick'] == d.RELEASE ==
                d.tick(gate['before_s']) == d.tick(gate['after_s']) == home and 0 <= gate['wall_wait_s'] <= 120,
                'Missing gate acknowledgment')
        for key in ('command','controller'):
            require(0 <= home-gate[key+'_tick'] <= 3 and gate[key+'_count'] > 0 and
                    gate[key+'_count'] == obs[key]['count'] and gate[key+'_tick'] == obs[key]['tick'],
                    'Changed barrier metadata')
    else:
        require(obs['barrier'] is None, 'Unexpected barrier')
    events = rows('cell_events')
    inspections = [d.tick(x['time_s']) for x in events if x['event']=='process_complete']
    starts = [d.tick(x['time_s']) for x in events if x['event']=='process_request' and x['accepted']]
    require(len(inspections) == len(starts) == 3, 'Inspection count')
    ledger = []
    for i, job in enumerate(jobs):
        cycle = moves[1+i*12:13+i*12]
        row = d.check_job(i,job,poses,actors,integrated['physical_jobs'],tickets,anchor,cell,cycle)
        dispatch = cycle[6]['start']
        require(row['fixture'] <= starts[i] <= inspections[i] <= dispatch < row['grasped'] and
                inspections[i]-starts[i] == d.tick(cell['inspection']['dwell_s']) and
                (not ledger or ledger[-1]['retired'] == row['born']), 'Queue or inspection drift')
        row.update(inspected=inspections[i], dispatch=dispatch, hold=dispatch-inspections[i],
                   cycle=row['exported']-row['born'])
        ledger.append(row)
    holds = [(x['event'],x['job_id'],d.tick(x['time_s'])) for x in client['events']
             if x['event'].startswith('handoff_hold_')]
    delay = ledger[1]['hold']
    require(not ledger[0]['hold'] and not ledger[2]['hold'], 'Wrong held generation')
    if tag.endswith('_hold'):
        require(360 <= delay < 420 and holds == [('handoff_hold_begin',jobs[1],inspections[1]),
                ('handoff_hold_end',jobs[1],ledger[1]['dispatch'])], 'Unexpected hold receipt')
    else:
        require(not delay and not holds, 'Unexpected hold')
    readings = d.exposure(poses,times,cell['stations']['machine'],radius)
    evidence = dict(first_birth=ledger[0]['born'], first_pick=ledger[0]['picked'], home=home, home_done=moves[0]['end'],
                    ids=[[x['job_id'],x['items'],x['requested_mass_kg']] for x in actors[::2]],
                    inspection_tick=inspections[1], measured_hold_ticks=delay, public=readings,
                    exports=[x['exported'] for x in ledger],geometry=digest(contents[tag+'/server/resolved_cell_config.json']))
    require(evidence['first_birth'] == 7 and all(obs[k] == v for k,v in evidence.items()),
            'Physical readback disagrees with acquisition')
    return dict(evidence, jobs=ledger, barrier_flags=gate, goals=digest(contents[tag+'/server/planned_goals.json']))


def compare(a,b):
    require((a['barrier_flags'] is None) == (b['barrier_flags'] is None), 'Mixed startup modes')
    cutoff = min(a['inspection_tick'],b['inspection_tick'])
    shift = [y-x for x,y in zip(a['exports'],b['exports'])]
    offset = b['inspection_tick']-a['inspection_tick']
    duration = b['measured_hold_ticks']
    return dict(home=b['home']-a['home'], first_pick=b['first_pick']-a['first_pick'], inspection=offset,
                cut_tick=cutoff, prehold_occupancy_differences=[i for i,(x,y) in enumerate(zip(a['public'],b['public']))
                if x!=y and i*d.HZ < cutoff], export_shift=shift, hold=duration, remaining=shift[1]-offset-duration,
                fixed_calendars=[d.calendar(due,a,b)[0] for due in d.CALENDARS])


def analyze(contents, count):
    protocol = d.decode(contents['protocol.json'])
    require(protocol['order'] == list(d.ORDER) and protocol['calendars'] == d.CALENDARS and
            d.decode(contents['begun.json']) == dict(protocol=d.PROTOCOL,planned=8), 'Wrong design')
    arms = {tag:physical(contents, tag, protocol) for tag in d.ORDER[:count]}
    for field in ('ids','geometry','goals'):
        require(all(x[field] == arms[d.ORDER[0]][field] for x in arms.values()), 'Incomparable '+field)
    pairs = {}
    for mode in ('sync','ordinary'):
        for block in ('a','b'):
            key = block+'_'+mode
            if key+'_ref' in arms and key+'_hold' in arms:
                pairs[key] = compare(arms[key+'_ref'],arms[key+'_hold'])
        if 'b_'+mode+'_ref' in arms:
            pairs['zero_hold_'+mode] = compare(arms['a_'+mode+'_ref'], arms['b_'+mode+'_ref'])
    tests = None
    if count == 8:
        tests = {}
        for block in ('a','b'):
            sync, ordinary = pairs[block+'_sync'], pairs[block+'_ordinary']
            tests[block+'_inspection'] = abs(sync['inspection']) < abs(ordinary['inspection'])
            tests[block+'_public'] = len(sync['prehold_occupancy_differences']) <= len(ordinary['prehold_occupancy_differences'])
        tests['zero_hold_repeat'] = abs(pairs['zero_hold_sync']['export_shift'][0]) <= abs(
            pairs['zero_hold_ordinary']['export_shift'][0])
        require(d.decode(contents['results.json']) == dict(conditions=tests,comparisons=pairs,
                preliminary_improvement=all(tests.values()),causal_effect_established=False,
                admitted=False,formal_rank=None), 'Registered outcomes differ')
    for arm in arms.values():
        arm['occupied_seconds'] = [i for i,v in enumerate(arm.pop('public')) if v]
    return dict(arms=arms, comparisons=pairs, conditions=tests,
                preliminary_improvement=None if tests is None else all(tests.values()))


def read_archive(file, count, pins):
    require(file.is_file() and not file.is_symlink(), 'Missing archive')
    with ZipFile(file) as src:
        names = roster(count)
        require(len(src.infolist()) == len(names) and set(src.namelist()) == names and not src.comment,
                'Unexpected ZIP inventory')
        require(all(i.create_system == 3 and i.external_attr >> 16 == 0o100644 and not i.flag_bits
                    and i.compress_type == ZIP_DEFLATED and not i.extra and not i.comment and
                    0 < i.file_size < 6*1024*1024 for i in src.infolist()), 'Unsafe member')
        return authenticate(src.read, count, pins)


def verify(folder, receipt=None, *, count=None):
    folder = Path(folder)
    require(folder.is_dir() and not folder.is_symlink() and not folder.is_junction(), 'Invalid archive directory')
    if receipt is None:
        require(count in (4,6), 'Final verification requires an independent receipt digest')
        pins = None
    else:
        require(count is None, 'Preview cannot use final pin')
        pins = load_pins(folder, receipt)
        count = 8
    archive = folder/ARCHIVE
    inside = read_archive(archive, count, pins)
    result = analyze(inside,count)
    return dict(version='plantarena.epoch_physical_archive.v1', status='preview' if not pins else 'verified_subset',
                protocol_sha256=d.PROTOCOL, receipt_sha256=receipt.lower() if pins else None,
                archive_sha256=d.sha(archive), members=len(inside), reviewed=count, registered=8,
                reader_sha256=d.sha(Path(__file__)), arithmetic_sha256=d.sha(HELPER),
                scope='Selected original bytes only. Recomputed actor custody, release, dwell, stable exports, '
                      'occupancy, dispatch and calendars. Barrier metadata only. No controller-stream, runtime, '
                      'full receipt replay, field validity or across-seed claim.',
                full_inventory_verified=False, raw_controller_streams_verified=False,
                causal_effect_established=False, formal_rank=None, admitted=False, **result)


def export(root, output, *, receipt=None, count=None):
    root, output = Path(root), Path(output)
    require(not output.resolve().is_relative_to(root.resolve()), 'Keep the trial untouched')
    require(root.is_dir() and not root.is_symlink() and not root.is_junction(), 'Invalid trial root')
    if receipt is None:
        require(count in (4,6), 'Choose four or six audited arms for preview')
        pins = None
        size = count
    else:
        require(count is None, 'Do not provide a count for final export')
        pins = load_pins(root, receipt)
        size = 8
    require(all((root/(tag+'-cost.json')).is_file() for tag in d.ORDER[:size]), 'Only closed arms may be exported')
    def raw(name):
        path = root/name
        require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root.resolve()),
                'Missing or indirect source')
        return path.read_bytes()
    inside = authenticate(raw, size, pins)
    analyze(inside, size)
    output.mkdir(parents=True, exist_ok=False)
    with ZipFile(output/ARCHIVE, 'x') as dst:
        for name, body in sorted(inside.items()):
            info = ZipInfo(name, (2026,12,22,0,0,0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            dst.writestr(info,body,compress_type=ZIP_DEFLATED,compresslevel=6)
    if pins:
        with (output/'receipt.json').open('xb') as stream:
            stream.write(raw('receipt.json'))
    result = verify(output,receipt,count=count)
    with (output/'review.json').open('xb') as stream:
        stream.write((json.dumps(result,allow_nan=False,indent=2)+'\n').encode())
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest='mode',required=True)
    for name in ('preview','export','verify'):
        p = modes.add_parser(name)
        p.add_argument('root',type=Path)
        if name == 'preview':
            p.add_argument('--count',type=int,choices=(4,6),default=6)
        else:
            p.add_argument('--receipt',required=True)
        if name != 'verify':
            p.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    try:
        if args.mode == 'verify':
            data = verify(args.root,args.receipt)
        else:
            data = export(args.root,args.output,receipt=getattr(args,'receipt',None),count=getattr(args,'count',None))
        print(json.dumps({k:v for k,v in data.items() if k != 'arms'},allow_nan=False))
    except (ValueError, KeyError, OSError, TypeError, IndexError) as error:
        cli.error(str(error))


if __name__ == '__main__':
    main()
