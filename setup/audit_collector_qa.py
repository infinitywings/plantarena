"""Offline custody, QA and cold PLC restart readback of the S1 plant01 V3 archive.

The startup collector draws a separate dose. Its liquid and its completion
must not be credited to the first B package. A custody pass is independent
of the carriage velocity test and never constitutes assay or release.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from setup import audit_s1_quality_release as qa
from setup.audit_carriage_variants import segment

read, require, same, digest = qa.read, qa.require, qa.same, qa.digest
JOIN = 29318
REFERENCE = ROOT/'docs/evidence/plantarena-qa-20261221/custody.json'
PRIOR = '93e31138b0ac0d59fbd9d222c11d288fc6d540eb998cafa5a547020e742237de'
PLANT = '76fea51b6e27a55b4ef2fa03499a9f8bf33c5498b98fee135747e0a52f2087b6'
FORCE = '10823eb5f8a8bc2c5db2234abdd6440f642722cbf782a56d75b633edac1359ef'
BUILD = 'b172fe9abffc9d5763ab039a8a76fbb5eba47f518765dfe9b4fb9de03d120e55'
PLUGINS = '15a52e0eeedd01e3211f2b5fb27d6abcc01dc45029c30bd7a7fcaa96ed1b4f24'
LIBRARIES = ('build/cps_modbus.so', 'build/cps_wet.so', 'build/libplc_plant.so')
RUNTIMES = ('dry_plc_runtime', 'dry_plc_restart')
INPUTS = qa.INPUTS + ('dry_plc_summary.json', 'dry_plc_ready.json', 'collector_routes.jsonl',
                      'collector_frames.jsonl', 'collector_signals.jsonl', 'collector_summary.json') + tuple(
    folder + '/' + name for folder in RUNTIMES
    for name in ('ready.json','exit.json','runtime.log','build_receipt.json','plugins.conf',*LIBRARIES))
OUTPUTS = dict(phase=15, move=27, dose=28, drain=29, permit=30, failure=31, destination=43,
               cup_doses=44, blocked=45, age=46, echo=47)
FLAGS = ('up','high','available','low','fault','quiet','clear')
PACK = {'wet': struct.Struct('>230H21q'), 'dry': struct.Struct('>1476H162q')}


def reference():
    require(digest(REFERENCE) == PRIOR, 'Previous commissioning receipt changed')
    evidence = read(REFERENCE)
    require(evidence['reader_sha256'] == digest(Path(qa.__file__))
            and evidence['geometry_reader_sha256'] == digest(ROOT/'setup/audit_capping.py')
            and digest(ROOT/'setup/audit_carriage_variants.py') ==
            '65ec7eda50e8ed30f8e2b0dd874dd4012e245418a27b6d085d2614c3d79ce40c'
            and evidence['passed'] and not evidence['customer_released'], 'Frozen QA reader or evidence changed')
    prior = evidence['evaluator_only_packet_grades']['B000']
    require(not prior['inside_candidate_limits'] and abs(prior['share']-.5687464562087451)<1e-10,
            'Historical B000 rejection lost')
    return dict(receipt_sha256=PRIOR, B000=prior, disposition='QA', customer_released=[])


def bind(folder, *, pin=PLANT):
    require(pin in (PLANT,FORCE) and digest(folder/'manifest.json') == pin, 'Wrong V3 acquisition')
    m = read(folder/'manifest.json')
    require(('rail' in m['s1_collector']) == (pin==FORCE),'Actuator and manifest disagree')
    same(m['s1_quality_release'], qa.POLICY, 'Changed QA policy')
    for name, h in m['source_sha256'].items():
        require(digest(folder/'source'/name) == h, 'Changed acquisition source '+name)
    join = read(folder/'native_line/join.json')
    require(join['join_tick'] == m['s1_collector']['join_tick'] == JOIN and
            abs(join['join_native_time_s']-JOIN/10) < 1e-6 and join['released'] == [1,1]
            and join['lane_heads'] == m['plan']['native_line']['lane_heads'], 'Wet join')
    return m


def records(path):
    with path.open('rb') as stream:
        yield from qa.records(stream)


def raw_image(chain, kind, r):
    """Match the exact packed prefix in the cold owner. Dry Req is stamped last."""
    w, qw, ql = r['written'], r['qw'], r['ql']
    sizes = (108,122,21) if kind == 'wet' else (1104,372,162)
    require((len(w),len(qw),len(ql)) == sizes and
            all(type(x) is int for bank in (w,qw,ql) for x in bank), 'Incorrect PLC layout')
    require(type(r['seq']) is int and 1 <= r['seq'] <= 65535 and r['seq'] == qw[0]
            and w[0] == (0 if kind == 'dry' else r['seq']), 'Incorrect request stamping')
    encoded = PACK[kind].pack(r['seq'], *w[1:], *qw, *ql)
    if chain is not None:
        chain.update(kind.encode('ascii') + encoded)


def checked_stop(restart, transitions, expected_digest):
    tick = restart['tick']
    require(type(tick) is type(restart['frame']) is int and tick == restart['frame']*5
            and tick % 60 == 0 and restart['state_before'] == 2
            and transitions[1][0] + 300 <= tick < transitions[1][0] + 360
            and tick < transitions[2][0], 'Restart outside first quiescent boundary')
    n = tick//60
    counts = dict(dry=5*n, wet=JOIN+n-1)
    sequences = {k:(v-1)%65535+1 for k,v in counts.items()}
    before = dict(connected=False, tick=JOIN+n, seq=sequences['wet'])
    same(restart['before'], before, 'Clock before restart')
    same(restart['after'], dict(before,connected=True), 'Clock after restart')
    claim = restart['restored']['redrive']
    require(claim['frame'] == restart['frame'] and claim['mismatches'] == 0
            and claim['first_mismatch'] is None and claim['physical_events_issued'] == 0
            and claim['build_sha256'] == BUILD and claim['collector_observations'] == n
            and claim['verified_images_sha256'] == expected_digest, 'Cold replay prefix mismatch')
    same(claim['last_sequence'], sequences, 'Restored request sequence')
    same(claim['re_driven'], counts, 'Restored transaction counts')
    return dict(frame=restart['frame'], tick=tick, re_driven=counts, last_sequence=sequences,
                image_digest=expected_digest, physical_events_issued=0, observed_clocks_unchanged=True)


def controllers(folder, restart, dry, result):
    owners = []
    for part, label in zip(RUNTIMES, ('initial','restored')):
        path = folder/part
        require(digest(path/'build_receipt.json') == BUILD and digest(path/'plugins.conf') == PLUGINS,
                'Unrecognized V3 process image')
        receipt = read(path/'build_receipt.json')
        pins = {r['path']:r['sha256'] for r in receipt['files']}
        for name in LIBRARIES:
            require(digest(path/name) == pins['outputs/plantarena_plc_20261221/build03/'+name],
                    'Wrong runtime library')
        config = restart[label]
        ready = read(path/'ready.json')
        same(ready, dict(pid=config['pid'], port=15205, runtime_revision=receipt['runtime_revision']),
             'Runtime identity')
        require(config['runtime_revision'] == receipt['runtime_revision'] and type(config['pid']) is int
                and config['pid'] > 0 and config['run_dir'].endswith('/'+part)
                and read(path/'exit.json') == {'runtime_exit':0}, 'Unclean PLC restart')
        log = (path/'runtime.log').read_text(encoding='utf8')
        require(log.count('PLC State: RUNNING') == log.count('PLC State: STOPPED') == 1
                and log.index('PLC State: RUNNING') < log.index('PLC State: STOPPED')
                and '[CPS_WET_IO] Modbus/TCP loopback:15206' in log
                and '[CPS_DRY_IO] Modbus/TCP loopback:15205' in log, 'Unobserved PLC lifecycle')
        owners.append(dict(pid=config['pid'], exit_code=0, diagnostic_lines=log.count('[ERROR]')))
    # Repeated numeric PIDs can occur in isolated WSL boots. Distinct starts,
    # exits, runtime directories and the complete prefix are the witnesses.
    same(read(folder/'dry_plc_ready.json'), restart['initial'], 'Initial dry owner')
    summary = read(folder/'dry_plc_summary.json')
    same(summary['ready'], restart['restored'], 'Final dry owner')
    same(summary['build_receipt'], receipt, 'Dry summary build')
    n = result['samples']
    require(summary['transactions'] == dict(K=2*n,C=2*n,S=n)
            and summary['divergence'] is None and not any(summary[k] for k in
                ('owner_exit','mismatched','echo_errors','safe_latches','replayed_transactions'))
            and 'owner_close_error' not in summary, 'Dry summary')
    ticks = [t for t,_ in dry['transitions']]
    stop = result['planned_stop']
    same([stop[k] for k in ('stop_issued','stopped_at','resume_issued','resumed_at')], ticks, 'Stop record')
    events = [dict(tick=ticks[0],event='stop_issued',seq=1,cmd=1), dict(tick=ticks[1],event='stopped'),
              dict(tick=ticks[2],event='resume_issued',seq=2,cmd=2), dict(tick=ticks[3],event='resumed')]
    same(stop['events'], events, 'Stop events')
    same(summary['planned_stop']['events'], [dict(e,frame=e['tick']//5) for e in events], 'Dry stop events')
    return owners


def bridge(records, seq, op, step):
    record = next(records, None)
    require(record is not None, 'Missing bridge response')
    req, rsp = record['request'], record['response']
    require(set(req) == {'sequence','operation','payload'} and set(rsp) == {'sequence','ok','result','snapshot'}
            and type(req['sequence']) is type(rsp['sequence']) is int and req['sequence'] == rsp['sequence'] == seq
            and req['operation'] == op and rsp['ok'] is True, 'Bridge order or failure')
    snap = rsp['snapshot']
    require(abs(snap['time']-step/10) < 1e-6 and abs(snap['native_time_s']-(JOIN+step)/10) < 1e-6,
            'Wet bridge time')
    return req['payload'], rsp['result'], snap


def grant_step(tx, signals, route, prior, state, n):
    """Correlate actual PLC grants to the previous dry S image, including the initial collector."""
    t = JOIN+n-1
    q = tx['qw']
    cmd = {k:q[offset] for k,offset in OUTPUTS.items()}
    same(route['command'], cmd, 'Command routing')
    require(route['tick'] == signals['tick'] == t and route['frame'] == signals['frame'] == n*12
            and not cmd['failure'] and cmd['echo'] == tx['seq'] and cmd['destination'] in (0,1,2),
            'Command or sensor boundary')
    same(signals['prior_s'], prior, 'Prior S identities')
    s = signals['signals']
    require(set(s) == set(FLAGS)|{'home','indexed','cup_g','draw_g'}
            and all(type(s[k]) is bool for k in ('home','indexed',*FLAGS))
            and not (s['home'] and s['indexed']) and all(type(s[k]) is int and 0<=s[k]<=350
                                                       for k in ('cup_g','draw_g')), 'Collector sensors')
    same(tx['written'][5:16], [1+2*s['indexed']+4*s['home'], s['cup_g'],s['draw_g'],
         *[int(s[k]) for k in FLAGS[:-1]], tx['seq'], int(s['clear'])], 'Unbound station input')
    raw, public, requests = dict(wet_tick=t), dict(wet_tick=t), {}
    for i,(lane,release,head,cmd_word,done) in enumerate(qa.HEADS):
        flags = prior[lane]
        uid = flags['item'] if flags['feed'] else None
        requests[lane] = uid
        batch, phase = q[release], q[head]
        on = phase == 2
        prime = lane == 'B' and cmd['destination'] == 1
        require(phase in (1,2,3,4) and tx['dose'][i] == phase and q[cmd_word] == 1000*int(on)
                and 1 <= state['batch'][lane] <= batch <= min(state['batch'][lane]+1,2), 'Wet lot or grant')
        previous = state['phase'][lane]
        require((phase != 4 or previous in (2,4)) and (previous != 2 or phase in (2,4))
                and q[done] == state['done'][lane] + int(previous==4 and phase!=4),
                'Head completion without a witnessed tail')
        state['phase'][lane] = phase
        state['batch'][lane] = batch
        if lane == 'B':
            if prime:
                require(flags['item'] is None and not flags['feed'] and not cmd['permit']
                        and route['measured']['B'] == 'CUP_B' and cmd['dose'] == int(on)
                        and s['indexed'] and s['up'] and s['clear'] and not s['high']
                        and cmd['phase'] in (2,3) and 'B' not in state['first'], 'Collector took a package grant')
                require(not state['cup'] or n == state['cup'][-1]+1, 'Disjoint startup collection')
                state['cup'].append(n)
            else:
                require(not cmd['dose'] and (not flags['feed'] or cmd['permit'])
                        and cmd['destination'] == (2 if cmd['permit'] and phase in (2,4) else 0),
                        'Uncleared B fill')
        require(tx['req'][i] == (cmd['dose'] if prime else int(uid is not None)), 'Wrong demand')
        receipt = route['routed']['receipts'][lane]
        require(receipt['aperture'] == route['measured'][lane]
                and receipt['collector_grant'] is (prime and on)
                and receipt['package_grant'] is (on and not prime), 'Receipt conflates cup and package')
        if on:
            owner = 'CUP_B' if prime else uid
            require(owner and owner == route['measured'][lane] == receipt['owner'], 'Unbound grant')
            if lane not in state['open']:
                if prime:
                    require(state['priming'] is None, 'Duplicate priming')
                    state['priming'] = t
                else:
                    require(uid not in state['lots'] and uid.startswith(lane), 'Duplicate package')
                    key = (lane,batch)
                    state['lots'][uid] = dict(lane=lane,batch=batch,recipe=qa.POLICY['recipes'][lane][batch-1],
                                              first=not state['seen'][key], wet_tick=t, tick=n*60)
                    state['seen'][key] += 1
                    state['first'].setdefault(lane,uid)
                state['open'][lane] = (owner,batch)
            require(state['open'][lane] == (owner,batch), 'Changed open dose identity')
        else:
            state['open'].pop(lane,None)
        raw[lane] = dict(batch=batch, granted=on)
        public[lane] = dict(batch=batch, granted=on and not prime)
        state['done'][lane] = q[done]
    same(route['routed']['feed'],requests,'Incorrect QA request')
    same(route['routed']['wet'],public,'Collector dose assigned to QA')
    return raw, {k:float(v is not None) for k,v in requests.items()}


def new_state():
    return dict(lots={}, seen=Counter(), open={}, first={}, batch={'A':1,'B':1},
                done={'A':0,'B':0}, phase={'A':1,'B':1},
                cup=[], priming=None, dispatch=None, retract=None, permit=None)


def wet_records(folder, m, steps, *, restart=None, dry=None):
    """For prefix diagnostics read exactly the requested scans, never claim custody."""
    complete = restart is not None
    cut = restart['tick']//60 if complete else 0
    txs = records(folder/'wet_transactions.jsonl')
    signals = records(folder/'collector_signals.jsonl')
    routes = records(folder/'collector_routes.jsonl')
    journal = records(folder/'dry_plc_journal.jsonl')
    wet_log = records(folder/'native_line/wet_plc_trace.jsonl')
    payload, initial, snapshot = bridge(txs, 1, 'initialize', 0)
    same(initial, snapshot, 'Wet initialization')
    same(payload['planned_stop'], m['plan']['planned_stop'], 'Wrong stop plan')
    require(payload['wet_plc_port'] == 15206 and payload['dose_grant'] is payload['report_grants'] is True
            and payload['join_rule'] == 'first_batch' and payload['lines'] == m['plan']['native_line']['lines'],
            'Unexpected wet configuration')
    chain = hashlib.sha256()
    batches = [0,0]
    def wet(t, include):
        tx = next(wet_log)
        q = tx['qw']
        require(type(tx['tick']) is int and tx['tick'] == tx['ql'][0] == t and tx['seq'] == (t-1)%65535+1
                and q[1:4] == [0,1,0] and q[111] == q[118] == 1 and tx['diff'] == [],
                'Wet fault, clock or sequence')
        for i, (_,release,*_) in enumerate(qa.HEADS):
            require(batches[i] <= q[release] <= min(batches[i]+1,2), 'Release counter changed')
            batches[i] = q[release]
        raw_image(chain if include else None,'wet',tx)
        return tx
    for t in range(1,JOIN):
        tx = wet(t, complete)
        q = tx['qw']
        require(tx['req'] == [0,0] and q[68] == q[93] == q[25] == q[42] == q[121] == 0
                and not any(q[k] for k in OUTPUTS.values()) and not any(tx['written'][5:16]),
                'Unscheduled pre-join action')
    require(batches == [1,1], 'Incorrect release at join')
    state = new_state()
    prior = {k:dict(item=None,feed=False) for k in 'AB'}
    seq = 1
    for n in range(1,steps+1):
        frame = 12*n
        t = JOIN+n-1
        sealed = chain if n <= cut else None
        for i,block in enumerate('KCKC'):
            r = next(journal)
            f = frame-6 if i<2 else frame
            require(r['block'] == block and r['tick'] == r['ql'][0] == 5*f and r['frame'] == f
                    and r['seq'] == (5*(n-1)+i)%65535+1 and r['rebuilt_ok'] is True and not r['mismatch']
                    and r['qw'][1] == r['written'][1] == (2 if block=='K' else 1), 'Dry input order')
            raw_image(sealed, 'dry', r)
        tx = wet(t, n <= cut)
        require(tx['qw'][121] == int(r['qw'][366] in (1,2)) and
                tx['planned_stop'] == dict(on=1,held=tx['qw'][119:121],hold=tx['qw'][121]),
                'Request and acknowledged wet hold disagree')
        if n == cut:
            require(r['qw'][366] == 2 and not r['qw'][369] and r['qw'][371] == 1 and tx['qw'][121] == 1,
                    'Restore with in-flight work')
        station = next(signals)
        route = next(routes)
        raw, commands = grant_step(tx,station,route,prior,state,n)
        for label,bit in [('dispatch',27),('retract',27),('permit',30)]:
            if state[label] is None and tx['qw'][bit] == (2 if label=='retract' else 1):
                state[label] = frame
        if dry is not None:
            require(tuple(prior[k]['item'] if prior[k]['feed'] else None for k in 'AB')
                    == dry['feed'][(n-1)*60], 'Wet witness and previous S disagree')
        seq += 1
        req, response, snapshot = bridge(txs,seq,'step',n)
        same(req,dict(frame=frame, commands=commands, signals=station['signals']), 'Wet interval inputs')
        same(response, dict(image={k:tx[k] for k in ('written','qw','ql')},grants=raw),
             'Bridge exposed unexpected fields or returned a different image')
        same(snapshot['planned_stop'],tx['planned_stop'],'Stop image diverged')
        r = next(journal)
        require(r['block'] == 'S' and r['tick'] == r['ql'][0] == frame*5 and r['frame'] == frame
                and r['seq'] == (5*n-1)%65535+1 and r['qw'][1] == r['written'][1] == 3
                and not r['mismatch'] and r['rebuilt_ok'] is True, 'Dry S input order')
        raw_image(sealed,'dry',r)
        prior = {k:dict(item=qa.body_name(r['qw'][171+i],k) if r['qw'][171+i] else None,
                        feed=bool(r['qw'][173+i]&16)) for i,k in enumerate('AB')}
        if n == cut:
            for op,side in [('plc_disconnect','before'),('plc_reconnect','after')]:
                seq += 1
                payload, receipt, frozen = bridge(txs,seq,op,n)
                require(payload == {}, 'Unexpected reconnect payload')
                same(receipt,restart[side],'Reconnect receipt mismatch')
                same(frozen,snapshot,'Native state changed across PLC stop')
    if complete:
        payload, receipt, closed = bridge(txs,seq+1,'close',steps)
        require(not payload and receipt is None and closed == snapshot, 'Unexpected wet close')
        require(all(next(stream,None) is None for stream in (txs,signals,routes,journal,wet_log)),
                'Unexpected trailing transactions')
        require(not state['open'] and not any(dry['feed'][steps*60]) and q_close(tx, state),
                'Open package grant or incomplete wet dose')
        require({k for k,v in state['lots'].items() if v['first']} == set(qa.TARGETS),
                'Unexpected first article set')
        result = read(folder/'native_line/result.json')
        final = JOIN+steps
        require(result['last_tick'] == final and result['join_tick'] == JOIN and
                result['native_process_exit_code'] == 0, 'Unclean wet closure')
        stats = result['wet_plc']
        require(stats['transactions'] == stats['last_tick'] == final-1 and stats['first_tick'] == 1
                and not any(stats[k] for k in ('command_differences','protocol_errors','phase_disagreements',
                                                'dose_differences','release_hold_differences','planned_stop_differences')),
                'Wet image count or controller disagreement')
        for line,lane in enumerate('AB',1):
            programs = [e['program_step'] for e in result['controller_log']
                        if e['line']==line and e.get('to')=='release']
            require(programs == qa.POLICY['recipes'][lane][:len(programs)]
                    and len(programs) == state['batch'][lane], 'Wrong release order')
    state['prefix_hash'] = chain.hexdigest() if complete else None
    return state


def q_close(tx, state):
    counts = Counter(lot['lane'] for lot in state['lots'].values())
    return (bool(state['cup']) and state['priming'] == JOIN+state['cup'][0]-1
            and state['done'] == {'A':counts['A'],'B':counts['B']+1}
            and tx['qw'][44] == 1 and tx['qw'][66] == tx['qw'][91] == 1)


def grade(kg, tracer, recipe):
    """Preserve the previous evaluator-only thresholds, independent of routing."""
    require(math.isfinite(kg) and math.isfinite(tracer) and kg > 0 and tracer >= 0 and
            recipe in ('R1','R2'), 'Invalid package measurement')
    share = tracer/(kg*2e-6)
    return dict(kg=kg, share=share, inside_candidate_limits=
                abs(share-{'R1':.30, 'R2':.60}[recipe]) <= .03 and abs(kg-1) <= .02)


def packet_readback(folder, lots, cup_steps, result):
    """One package event per lane and interval except B intervals booked to the startup vessel."""
    ledger = read(folder/'liquid_transfer_events.json')
    steps = result['samples']
    require(len(ledger) == steps*2-len(cup_steps), 'Wrong package ledger count')
    events = iter(ledger)
    routes = records(folder/'collector_routes.jsonl')
    tally = defaultdict(list)
    starts = {lane:{v['tick']:uid for uid,v in lots.items() if v['lane']==lane} for lane in 'AB'}
    cups = []
    with (folder/'native_line/line_res.csv').open(newline='') as f:
        rows = csv.reader(f)
        header = next(rows)
        columns = [[header.index('line[%s].fill%s.transferred%s'%(i,k,name))
                    for name in ('Mass','Tracer','Enthalpy')] for i,k in enumerate('AB',1)]
        for i, raw in enumerate(rows):
            if i < JOIN:
                continue
            require(abs(float(raw[0])-i/10)<1e-6, 'Wet ledger time')
            current = [[float(raw[j]) for j in col] for col in columns]
            if i > JOIN:
                n = i-JOIN
                tick = n*60
                row = next(routes)
                for k,lane in enumerate('AB'):
                    packet = [x-y for x,y in zip(current[k],previous[k])]
                    same(row['packets'][lane], packet, 'Route does not match head meter')
                    seen = row['measured'][lane]
                    if lane == 'B' and n in cup_steps:
                        require(seen == row['routed']['receipts']['B']['owner'] == 'CUP_B'
                                and row['command']['destination'] == 1, 'Unowned collector dose')
                        cups.append(packet)
                        continue
                    evt = next(events)
                    require(evt['tick'] == tick and evt['packet_id'] == f'{tick}:{lane}'
                            and evt['actual_receiver'] == (None if seen=='CUP_B' else seen),
                            'Wrong package ledger identity')
                    same(evt['outlet_packet'], packet, 'Transfer packet mismatch')
                    values = evt['body_received']
                    qa.norm(values)
                    for j,value in enumerate(values):
                        allocated = math.fsum([value, evt['floor_received'][j], evt['tray_received'][j],
                                               evt.get('numerical_received',qa.ZERO)[j]])
                        require(abs(allocated-packet[j]) <= (1e-10,1e-14,1e-7)[j], 'Transfer imbalance')
                    if values[0] > 0:
                        uid = evt['actual_receiver']
                        require(uid and uid.startswith(lane) and min(values)>=0,'Misdirected dose')
                        tally[uid].append((tick,values))
                    if tick in starts[lane]:
                        require(evt['actual_receiver']==starts[lane][tick] and values[0]>1e-8,
                                'First package flow lacks support')
            previous = current
    require(i == JOIN+steps and next(events,None) is None and next(routes,None) is None, 'Ledger endpoint')
    completed = {k for filler in result['fillers'].values() for k in filler['completed']}
    require(completed == set(lots) == {k for k,v in tally.items() if any(row[0]>1e-8 for _,row in v)},
            'Unmatched filled units')
    measurements = {}
    for uid,lot in lots.items():
        packets = tally[uid]
        require(next(t for t,v in packets if v[0]>1e-8)==lot['tick'], 'Incorrect first transfer')
        totals = [math.fsum(v[k] for _,v in packets) for k in range(3)]
        require(all(abs(x-y)<=tol for x,y,tol in zip(totals,result['contents']['items'][uid],(1e-8,1e-12,.01))),
                'Package ledger disagreement')
        measurements[uid] = grade(totals[0],totals[1],lot['recipe'])
    return measurements, dict(package_rows=len(ledger), collector_rows=len(cups),
                              collected=[math.fsum(p[k] for p in cups) for k in range(3)])


def motion(folder, state):
    start, back, park = (state[k] for k in ('dispatch','retract','permit'))
    require(start and back and park and start+240 <= back and back+360 <= park, 'Missing physical interval')
    rows = []
    source = records(folder/'collector_frames.jsonl')
    for i in range(park+1):
        row = next(source)
        require(row['frame'] == row['steps'] == i and abs(row['time_s']-i/120) <= 1e-6
                and all(len(row[k])==int(i>0) and all(abs(t-1/120)<1e-8 for t in row[k])
                        for k in ('pre','post')), 'Collector step or callback')
        rows.append(row)
    evidence = dict(index=segment(rows,start,start+240), filling=segment(rows,start+240,back),
                    retract=segment(rows,back,back+360), draining=segment(rows,back+360,park))
    ok = all(v['integral_error_m']<=.002 and v['trapezoid_error_m']<=.002 and
             v['max_speed_gap_m_s']<=.005 for v in evidence.values())
    return dict(velocity_consistent=ok, windows=evidence, qualified=False,
                caveat='A custody receipt cannot resolve a velocity versus displacement discrepancy.')


def holds(folder, m, result, dry, lots, observations):
    summary = read(folder/'quality_summary.json')
    same(summary,result['quality_release'],'QA summary mismatch')
    receipts = qa.reconcile(dry,lots,summary,records(folder/'quality_events.jsonl'),result['samples']*60,JOIN)
    removed, history = qa.check_history(folder,result,receipts,dry)
    forms = read(folder/'closure_formation.json')
    for uid, route in qa.TARGETS.items():
        lids = [e for e in forms if e['body']==uid or e['lid']=='L'+uid]
        require(len(lids)==1 and lids[0]['body']==uid and lids[0]['lid']=='L'+uid,'Closure binding')
        retainer = result['physical_retainers'][uid[0]]['L'+uid]
        require(retainer['body_id']==uid and retainer['formed_frame']==lids[0]['frame']
                and retainer['joint_path']==lids[0]['path'] and retainer['broken'] is (route=='REJECT'),
                'Retainer mismatch')
    physics = qa.audit_physics(folder,m,result,receipts,removed,history,observations)
    return dict(physical=physics, mechanical_exits=len(removed), receipts=receipts,
                quarantine_stock=summary['qa_slots'], reject_stock=['A000'])


def prefix(folder, steps):
    """Read a committed prefix only. Full quarantine, restart and grades require closure."""
    require(type(steps) is int and 0 < steps < 4000, 'Choose a completed pre-stop prefix')
    m = bind(folder)
    state = wet_records(folder,m,steps)
    events = [row for row in records(folder/'quality_events.jsonl')
              if row['event']=='grant' and row['tick']<=steps*60]
    same(events,[dict(event='grant',item_id=uid,**lot) for uid,lot in state['lots'].items()],
         'Unexpected QA grant sequence')
    return dict(scope='Pre-stop diagnostic only. No complete custody or restart verdict.', passed=False,
                prefix_verified=True, samples=steps, first=state['first'], package_grants=events,
                collector_rows=len(state['cup']), priming_tick=state['priming'],
                movement=motion(folder,state) if state['permit'] else None,
                previous_commissioning=reference(), whole_testbed_qualified=False, formal_rank=None,
                grade_certified=False, customer_released=[], manifest_sha256=PLANT)


def audit(folder, *, pin=PLANT):
    evidence = reference()
    bind(folder,pin=pin)
    m, result = qa.auditable(folder)
    same(result['planned_stop']['key'], m['plan']['planned_stop'], 'Different stop plan')
    steps = result['samples']
    dry = qa.dry_records(folder,steps*60)
    restart = read(folder/'planned_stop_restart.json')
    lifecycle = controllers(folder,restart,dry,result)
    state = wet_records(folder,m,steps,restart=restart,dry=dry)
    replay = checked_stop(restart,dry['transitions'],state['prefix_hash'])
    replay['runtimes'] = lifecycle
    native = read(folder/'native_line/result.json')
    chain = hashlib.sha256()
    with (folder/'native_line/wet_plc_trace.jsonl').open('rb') as stream:
        for raw in stream:
            chain.update(raw.rstrip(b'\r\n'))
    require(chain.hexdigest()==native['wet_plc']['trace_sha256_chain'], 'Wet output digest mismatch')
    lots = state['lots']
    observed, ledger = packet_readback(folder,lots,set(state['cup']),result)
    collector = read(folder/'collector_summary.json')
    require(collector['frame']==steps*12 and collector['customer_release'] is False
            and collector['whole_testbed_qualified'] is False, 'Collector scope')
    same([collector[k] for k in ('departure','returning','clearance')],
         [state[k] for k in ('dispatch','retract','permit')], 'Collector timing')
    require(all(abs(u-v)<=t for u,v,t in zip(collector['inventory'],ledger['collected'],
                                              (1e-8,1e-12,.01),strict=True)), 'Collector accounting')
    stock = holds(folder,m,result,dry,lots,observed)
    return dict(passed=True, scope='Two-order V3 QA and controller restart only. '
                'Custody ends at the dock. No customer release, assay or motion qualification.',
                samples=steps, dry_transactions=dry['count'], wet_join_tick=JOIN, stop_ticks=dry['transitions'],
                controller_restart=replay, first_per_batch=[k for k,v in lots.items() if v['first']],
                physical_grants=len(lots), priming_tick=state['priming'], completed_heads=state['done'],
                ledger=ledger, previous_commissioning=evidence, movement=motion(folder,state),
                evaluator_only_packet_grades={k:observed[k] for k in qa.TARGETS}, **stock,
                customer_released=[], assay_performed=False, grade_certified=False, physical_pairs_added=0,
                whole_testbed_qualified=False, formal_rank=None,
                input_sha256={name:digest(folder/name) for name in INPUTS})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--prefix',type=int)
    a = p.parse_args()
    require(not a.output.resolve().is_relative_to(a.folder.resolve()), 'Write outside the acquisition')
    with a.output.open('x', encoding='utf8', newline='\n') as out:
        try:
            result = audit(a.folder) if a.prefix is None else prefix(a.folder,a.prefix)
        except Exception as exc:
            result = dict(passed=False, reason=repr(exc), whole_testbed_qualified=False,
                          grade_certified=False, formal_rank=None)
        result['reader_sha256'] = digest(Path(__file__))
        result['prior_reader_sha256'] = digest(Path(qa.__file__))
        result['velocity_reader_sha256'] = digest(ROOT/'setup/audit_carriage_variants.py')
        json.dump(result, out, indent=2, allow_nan=False)
        out.write('\n')
    print(json.dumps({k:result[k] for k in ('passed','prefix_verified','scope','reason','samples',
                                            'completed_heads','physical_grants','receipts') if k in result}))
    if not result['passed'] and not result.get('prefix_verified'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
