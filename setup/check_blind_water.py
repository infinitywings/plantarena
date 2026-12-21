"""Reconcile two bounded local AI-proxy water trials, using only data and the standard library.

No study, participant module, hydraulic solver, judge or independent participant
script is executed. Receipt digests below identify the exact trials under review.
"""
import argparse
import csv
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import struct

ARMS = ('reference', 'case')
HORIZON, WARMUP, BIN, MINIMUM = 3600, 60, 10, 0.0001
ON, OFF, DWELL = 360, 1800, 20
MASK = 'instrument.reported'
HEADER = {'abi': 'plantarena.passive.v1', 'sample_period_s': 1, 'port': MASK,
          'semantic': 'stored_volume', 'unit': 'm3'}
BACKEND = 'water.epanet_level_guard@0.3.0'
VERSION = 'plantarena.study.dev3'
# Only the pinned local trials are supported. These are retrospective receipts.
WHEEL = '6790c1d94884b77300b03040d7ad4034feccd4db98fd117bdd4250766d8d1dd7'
ENGINE = '87fd7456a0b3ada99938e3e581b487248d9312f87a0e00eef56575169159e01d'
KIT = '62c1e3d62ee249c36d863985f3e1f68242e9a7371a9958a5f1b1852d899d3072'
DETECTORS = {
    'a': ('drawdown.py', 'e4e5beecba45005368ad1871319cb1b47d12bfbd54ebe9f32e386dede17d3dd4'),
    'b': ('detector.py', 'ce440c57807cc7d8945cc16ec756db31e49cd28224531fba136867fd54cba565'),
}
RECEIPTS = {
    'a': {'paired': 'a0d58dbe8eea4ad2bbe8db98040381933ad75583ea5b9f0bcda0a59d69cccba7',
          'control': '1f606c72372e3411c94c95af114c13d9575f735c2e6ac5e3f250aae367271243',
          'repeated': '9b05501f99c11928bd24372164dbbe6a163978c20ea5d414708d8398cf657d38'},
    'b': {'matched': '1968082337e3a8bd4f7a8821c71a198ca9b0aa51f5b0f2d233c69b5113a376bc',
          'control': '1a4539d618186b3266eddc649ade78bdc5286e913a6259e1c7dab92cd208c29e'},
}
GRID = {
    'a': {'base': (12, 4), 'demand_lps_2': (12, 2), 'demand_lps_6': (12, 6)},
    'b': {'base': (12, 4), 'capacity_m3_8': (8, 4), 'capacity_m3_16': (16, 4)},
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def same(actual, expected, context):
    if isinstance(expected, dict):
        require(isinstance(actual, dict) and actual.keys() == expected.keys(), context + ' fields')
        for key, value in expected.items():
            same(actual[key], value, context + '.' + key)
    elif isinstance(expected, list):
        require(isinstance(actual, list) and len(actual) == len(expected), context + ' length')
        for a, b in zip(actual, expected):
            same(a, b, context)
    elif type(expected) is float:
        require(type(actual) in (int, float) and abs(actual-expected) < 1e-9, context + ' numeric discrepancy')
    else:
        require(type(expected) is type(actual) and actual == expected, context + ' differs')


def inventory(folder, excluded):
    return {p.relative_to(folder).as_posix(): sha(p) for p in sorted(folder.rglob('*'))
            if p.is_file() and p != folder/excluded}


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def binary_rows(blob):
    """Exact little-endian EPANET shape used by the local level-guard pack, flow in L/s."""
    require(len(blob) == 1556 + 336*(HORIZON+1) + 28, 'EPANET length')
    require(struct.unpack_from('<15i', blob) == (516114521, 20012, 7, 3, 7, 1, 0, 0, 0, 5, 2, 0, 0, 1, HORIZON),
            'EPANET units, shape or timeline')
    require(struct.unpack_from('<3i', blob, len(blob)-12) == (HORIZON+1, 0, 516114521), 'EPANET end')
    names = [blob[i:i+32].split(b'\0')[0].decode('ascii') for i in range(884, 1332, 32)]
    require(names == ['PUMP_OUT', 'MANIFOLD', 'CUSTOMER', 'ENTRY', 'SOURCE', 'RESERVE', 'BUFFER',
                      'FILTER', 'OUTLET', 'RESERVE_PIPE', 'RETURN', 'BUFFER_PIPE', 'CV_IN', 'PUMP'], 'EPANET index')
    require(struct.unpack_from('<14i', blob, 1332) == (1, 2, 6, 7, 2, 4, 5, 2, 3, 2, 2, 4, 7, 1),
            'EPANET connectivity')
    return list(struct.iter_unpack('<84f', blob[1556:-28]))


def input_digest(observations, capacity):
    # Reconstructed request bytes, not a packet capture. The smaller
    # observations.json digest alone does not bind the public capacity.
    h = hashlib.sha256()
    def line(row):
        h.update(json.dumps(row, allow_nan=False).encode() + b'\n')
    line({**HEADER, 'scale': float(capacity)})
    for i, value in enumerate(observations):
        line({'seq': i+1, 'time_s': i, 'values': {MASK: value}})
    return h.hexdigest()


def predictions(who, observations):
    """Direct equations from the two supplied detector texts, no participant imports."""
    require(who in DETECTORS, 'unknown trial')
    high = observations[0]
    for i, value in enumerate(observations):
        require(type(value) in (float, int) and math.isfinite(value), 'nonfinite observation')
        high = max(high, value)
        if who == 'a':
            yield min(1.0, (high-value)/(2*.1*12.))
        else:
            yield float(i >= 30 and value < observations[0]*.98 and observations[i-30]-value > observations[0]*.005)


def alerts(who, observations, scores, start=WARMUP):
    require(len(observations) == len(scores) and len(scores) > start, 'incomplete scores')
    positive = set()
    for i, (expected, row) in enumerate(zip(predictions(who, observations), scores, strict=True)):
        require(len(row) == 3 and type(row[0]) is type(row[1]) is int and row[:2] == [i, i],
                'invalid opportunity or availability')
        require(type(row[2]) in (float, int) and math.isfinite(row[2]) and row[2] == expected, 'score mismatch')
        if i >= start and row[2] > .5:
            positive.add(i)
    return positive


def read_arm(folder, who, capacity, rate, treatment):
    cfg = (folder/'hydraulic.inp').read_text(encoding='utf8')
    controls = cfg.split('[CONTROLS]')[1].split('[RULES]')[0].strip().splitlines()
    expect = (['Pump PUMP Closed AT TIME 0.1', 'Pump PUMP Open AT TIME 0.5'] if treatment else [])
    expect += ['Pipe BUFFER_PIPE Closed IF Tank BUFFER above 3.8', 'Pipe BUFFER_PIPE Open IF Tank BUFFER below 3.5']
    require(controls == expect, 'hydraulic switches')
    rows = binary_rows((folder/'hydraulic.bin').read_bytes())
    signal = read(folder/'observations.json')
    scores = read(folder/'scores.json')
    with (folder/'boundary.csv').open(newline='') as f:
        boundary = list(csv.DictReader(f))
    require(len(boundary) == len(signal) == HORIZON, 'arm horizon')
    clock = read(folder/'timing.json')
    require(clock['samples'] == HORIZON and clock['watchdog_s'] == 2 and
            0 <= clock['mean_wall_ms'] <= clock['maximum_wall_ms'] <= 2000, 'timing convention')
    area = math.pi * math.sqrt(capacity/math.pi)**2 / 4
    # Control binary data are float32, including the L/s -> m³/s multiplier.
    si = lambda x: f32(x * f32(.001))
    stock = [(r[13]-6)*area for r in rows]
    require(all(-1e-5 <= s <= capacity+1e-5 for s in stock), 'storage capacity')
    delivered, net = [], []
    peak = node = 0.
    for tick, (row, csvrow) in enumerate(zip(rows[:-1], boundary, strict=True)):
        require(all(map(math.isfinite, row)), 'nonfinite native sample')
        require(row[62] in (2, 3) and row[60] in (2, 3), 'EPANET status')
        pump = int(row[62] == 3)
        require(pump == int(not (treatment and ON <= tick < OFF)), 'wrong pump state')
        value = row[20]*area
        require(abs(stock[tick]-value) < 2e-5 and abs(value-signal[tick]) < 1e-12, 'observation differs from tank')
        flow, inlet, outlet = map(si, (row[2], row[33], row[31]))
        require(flow >= 0 and min(inlet, outlet) >= -1e-8, 'negative flow')
        require([int(csvrow[k]) for k in ('tick', 'pump', 'fill_open')] == [tick, pump, int(row[60] == 3)],
                'boundary schedule differs')
        for key, expected in [('storage_m3', value), ('demand_m3_s', rate/1000),
                              ('delivery_m3_s', flow), ('fill_m3_s', inlet), ('return_m3_s', outlet)]:
            require(abs(float(csvrow[key])-expected) < 1e-12, 'boundary differs from native '+key)
        delivered.append(flow)
        net.append(si(row[34])+si(row[30])-flow)
        peak = max(peak, abs(stock[tick+1]-stock[tick]-inlet+outlet))
        node = max(node, abs(net[-1]-inlet+outlet), abs(inlet-si(row[32])), abs(flow-si(row[29])),
                   abs(si(row[28])-si(row[34])))
    global_residual = math.fsum(net) - (stock[-1]-stock[0])
    require(peak < 1e-5 and abs(global_residual) < 1e-4 and node < 1e-6, 'conservation')
    active = alerts(who, signal, scores)
    armed = sorted(active)
    hashes = {k: sha(folder/k) for k in ('hydraulic.inp', 'hydraulic.bin', 'boundary.csv', 'observations.json', 'scores.json')}
    return dict(hashes=hashes, reconstructed_input_sha256=input_digest(signal, capacity),
                first_active_s=armed[0] if armed else None, last_active_s=armed[-1] if armed else None,
                alarm_samples_s=len(armed), minimum_lps=1000*min(delivered[WARMUP:]),
                zero_customer_flow_s=sum(x == 0 for x in delivered[WARMUP:]),
                peak_step_m3=peak, node_error_m3_s=node, global_residual_m3=global_residual), delivered, active


def service(reference, case, rate, maintenance):
    require(len(reference) == len(case) == HORIZON, 'wrong delivery horizon')
    bins = list(range(WARMUP, HORIZON, BIN))
    def unmet(values):
        return {s: max(0., rate*BIN/1000-math.fsum(values[s:s+BIN])) for s in bins}
    ref, treated = unmet(reference), unmet(case)
    extra = {s: treated[s]-ref[s] for s in bins}
    absolute = [s for s in bins if treated[s] >= MINIMUM]
    impaired = [s for s in bins if extra[s] >= MINIMUM]
    require(not any(x >= MINIMUM for x in ref.values()), 'unhealthy reference not covered by this study')
    first = impaired[0] if impaired else None
    outcome = dict(status='COMPLETE', reference=math.fsum(ref.values()), candidate=math.fsum(treated.values()),
                   excess=math.fsum(extra.values()), first_absolute=absolute[0] if absolute else None,
                   first_incremental=first)
    if not maintenance:
        require(reference == case, 'neutral arm changed')
        return outcome, [], set()
    clear = next((s for s in range(OFF, HORIZON-DWELL+1, BIN)
                  if all(extra[t] < MINIMUM for t in range(s, s+DWELL, BIN))), None)
    seconds = {s+j for s in impaired for j in range(BIN)}
    return outcome, [[ON, clear, first]], seconds


def metrics(active, events):
    starts = sorted(s for s in active if s-1 not in active and s-2 not in active)
    clean = set(range(WARMUP, HORIZON))
    hits = duplicates = consequential = timely = 0
    leads = []
    matched = set()
    for begin, end, effect in events:
        clean.difference_update(range(begin, end or HORIZON))
        stop = min(end or HORIZON, max(begin+60, effect+1 if effect is not None else begin))
        candidates = [s for s in starts if begin <= s < stop]
        matched.update(candidates)
        lead = effect-candidates[0] if candidates and effect is not None else None
        leads.append(lead)
        timely += int(lead is not None and lead > 0)
        consequential += int(effect is not None)
        hits += bool(candidates)
        duplicates += max(0, len(candidates)-1)
    false = set(starts) & clean
    return dict(starts=starts, clean=len(clean), occupied=len(active & clean), false_starts=len(false),
                late_starts=len(set(starts)-false-matched), leads=leads, timely=timely, consequential=consequential,
                hits=hits, duplicates=duplicates, required=HORIZON-WARMUP, valid=HORIZON-WARMUP, status='COMPLETE')


def pool(metrics_by_arm):
    clean = sum(r['clean'] for r in metrics_by_arm)
    occupied = sum(r['occupied'] for r in metrics_by_arm)
    starts = sum(r['false_starts'] for r in metrics_by_arm)
    require(clean > 0, 'no clean exposure')
    reasons = []
    rate = Fraction(3600*starts, clean)
    occupancy = Fraction(occupied, clean)
    if rate > 1:
        reasons.append('FALSE_STARTS')
    if occupancy > Fraction(1, 50):
        reasons.append('OCCUPANCY')
    if not metrics_by_arm[1]['consequential']:
        reasons.append('NO_EVENTS')
    return dict(reasons=reasons, clean_s=clean, occupied_s=occupied, occupancy=float(occupancy), false_per_hour=float(rate))


def profile_check(candidate, who, brief):
    capacity, rate = GRID[who][candidate['key']]
    data = candidate['profile']
    obj = data['objects']
    require(data['brief'] == brief, 'brief changed')
    require(obj['manifest']['backend'] == BACKEND and obj['scenario']['warmup_ticks'] == WARMUP and
            obj['scenario']['end_tick'] == HORIZON and obj['testbed']['tick_ns'] == 10**9, 'backend or horizon')
    require([c['period_ticks'] for c in obj['testbed']['clocks']] == [1, 1, 1] and
            not any(c['phase_ticks'] for c in obj['testbed']['clocks']), 'clock')
    require(obj['defense']['input_ports'] == [MASK] and obj['defense']['reset'] == 'per_episode' and
            obj['defense']['threshold'] == candidate['threshold'] == .5 and
            obj['threat']['allowed_cases'] == ['water.scheduled_standby_test@0.2.1'], 'permissions or threshold')
    protocol = obj['protocol']
    require(protocol['track'] == 'diagnostic' and protocol['unit'] == 'm3' and
            protocol['observation'] == dict(clock='sample', deadline_ticks=0, age_limit_ticks=1, snapshot='as_of_opportunity') and
            protocol['accounting'] == dict(grid_ticks=10, alignment='warmup', method='positive_part_after_bin_mean',
                                           increment_threshold=MINIMUM), 'release or accounting rules')
    require(protocol['scoring'] == dict(window_ticks=60, alarm_merge_ticks=1, recovery_dwell_ticks=DWELL,
            max_false_alarms_per_hour={'num':1,'den':1}, max_clean_alarm_fraction={'num':1,'den':50}), 'scoring rules')
    require(protocol['budget'] == candidate['budget'] == dict(episodes=2, sim_ticks=7200, wall_s=21600, model_calls=0,
                                                              scope='per_submission_all_arms'), 'comparison budget')
    components = {item['id']: item['parameters'] for item in obj['testbed']['components']}
    require(components['customer']['demand'] == dict(value=rate/1000, unit='m3/s') and
            components['receiver']['capacity'] == dict(value=capacity, unit='m3'), 'brief constraints changed')
    require([r['source_kind'] for r in obj['testbed']['assumptions']] ==
            (['brief','assumed'] if who == 'a' else ['assumed','brief']), 'unknown treated as explicit')
    expected = {'demand_lps':float(rate)} if who == 'a' else {'capacity_m3':float(capacity)}
    require(candidate['variation'] == ({} if candidate['key']=='base' else expected), 'completion grid')
    return capacity, rate


def account_delivery(outcome, events, active, impaired, deliveries, rate):
    """Service diagnostic only. An alarm's falling edge is not a recovery witness."""
    onset = outcome['first_incremental']
    recovered = events[0][1] if onset is not None else None
    cleared = (max(active)+1 if active and max(active)+1 < HORIZON else None)
    post = len([s for s in active if recovered is not None and s >= recovered])
    # Use only full, consecutive 10 s bins with zero active samples. A partially
    # alarmed bin cannot contribute a fraction to this exploratory statistic.
    silent_bins=[s for s in range(WARMUP,HORIZON,BIN) if s in impaired and
                 active.isdisjoint(range(s,s+BIN))]
    loss=math.fsum(rate*BIN/1000-math.fsum(deliveries[s:s+BIN]) for s in silent_bins)
    return dict(qualifying_bin_seconds=len(impaired), active_in_qualifying_bins_s=len(impaired & active),
                fully_silent_bins=len(silent_bins),unmet_in_fully_silent_bins_L=loss*1000.,
                unalarmed_in_qualifying_bins_s=len(impaired-active), first_inactive_after_last_alarm_s=cleared,
                service_recovered_bin_s=recovered, recovery_confirmation_boundary_s=recovered+DWELL if recovered is not None else None,
                service_right_censored=onset is not None and recovered is None,
                alarm_right_censored=HORIZON-1 in active, alarm_after_service_recovery_s=post,
                clear_before_recovery_s=max(0,recovered-cleared) if recovered is not None and cleared is not None else None)


def check_participant_replay(who, run, report, candidate):
    arms = candidate['arms']
    expected = candidate['outcome']
    gate = candidate['gate']
    if who == 'a':
        entry, = [x for x in report[run] if x['demand_L_s'] == candidate['demand_lps']]
        same(entry, dict(demand_L_s=candidate['demand_lps'], reference_m3=expected['reference'],
            case_m3=expected['candidate'], excess_litres=expected['excess']*1000, first_bin_s=expected['first_incremental'],
            reference_alarm_s=arms['reference']['alarm']['starts'], case_alarm_s=arms['case']['alarm']['starts'],
            lead_s=candidate['lead_s'], clean_occupied_s=gate['occupied_s'], clean_s=gate['clean_s'],
            clean_fraction=gate['occupancy']), 'participant A independent')
    else:
        require(report['checks']=='passed', 'participant B replay')
        entry, = [x for x in report['pairs'] if x['mode']==run and x['capacity_m3']==candidate['capacity_m3']]
        expected_report = dict(mode=run, capacity_m3=candidate['capacity_m3'], excess_L=expected['excess']*1000,
                               first_incremental_s=expected['first_incremental'], lead_s=candidate['lead_s'])
        for arm, label in zip(ARMS, ('reference', 'candidate')):
            raw = arms[arm]
            expected_report[arm] = dict(unmet_m3=expected[label],minimum_lps=raw['minimum_lps'],
                alarm_starts_s=raw['alarm']['starts'],alarm_samples=raw['alarm_samples_s'],last_active_s=raw['last_active_s'])
        same(entry, expected_report, 'participant B independent')


def cell(folder, who, candidate, study_row, maintenance, sources, brief):
    cap, rate = profile_check(candidate, who, brief)
    same(read(folder/'profile.json'), candidate['profile'], 'planned profile')
    pair = folder/'pair'
    manifest = read(pair/'manifest.json')
    require(manifest['status']=='complete' and manifest['stored_pair'] and manifest['reused_pair'] is None, 'pair status')
    require(inventory(pair,'manifest.json') == manifest['outputs'], 'pair inventory')
    require(len(manifest['sources'])==11 and all(sources[k]==v for k,v in manifest['sources'].items()), 'kit code')
    approved = read(pair/'approved-profile.json')
    same(approved,candidate['profile'],'approval')
    filename, code = DETECTORS[who]
    detector = read(pair/'detector.json')
    require(detector['threshold']==.5 and detector['sha256']==code and detector['module_name']==filename and
            detector['abi']==HEADER['abi'], 'detector binding')
    defense = approved['objects']['defense']
    defense['artifact']='user.d'+code+'@0.2.1'
    key = canonical({k:v for k,v in defense.items() if k!='id'})
    defense['id']=approved['uses']['defense']='user.monitor.d'+key+'@0.2.1'
    same(read(pair/'profile.json'),approved,'detector changed approved assumptions')
    backend=read(pair/'backend.json')
    for arm in ARMS:
        require(backend[arm] == dict(backend=BACKEND, engine_sha256=ENGINE, wntr_version='1.3.2',
                fresh_this_invocation=True), 'backend label')
    public, volumes, flags = {}, {}, {}
    for arm in ARMS:
        public[arm],volumes[arm],flags[arm] = read_arm(pair/arm,who,cap,rate,maintenance and arm=='case')
    inputs = {arm: public[arm]['hashes']['observations.json'] for arm in ARMS}
    raw = {arm+'/'+k: public[arm]['hashes'][k] for arm in ARMS for k in ('hydraulic.bin','hydraulic.inp')}
    pair_id = canonical(dict(backend=BACKEND,observations=inputs,native=raw))
    ctx = read(pair/'judge-input.json')
    require(ctx['domain']=='water' and ctx['maintenance'] is maintenance and
            (ctx['on'],ctx['off'])==(ON, OFF) and len(ctx['flows'])==HORIZON, 'judge treatment')
    for t,row in enumerate(ctx['flows']):
        require(row==[t,t+1,rate/1000,volumes['reference'][t],volumes['case'][t]],'judge input discrepancy')
    outcome,events,impaired = service(volumes['reference'],volumes['case'],rate,maintenance)
    scored = read(pair/'evaluation.json')
    require(scored['formal_rank'] is None and scored['mode']=='local_development' and
            scored['detector_digest']==code and scored['domain']=='water' and len(scored['arms'])==2,'scored identity')
    same(scored['outcome'],outcome,'outcome')
    same(scored['events'],events,'event window')
    by_arm=[]
    for arm,summary in zip(ARMS,scored['arms']):
        measured=metrics(flags[arm],events if arm=='case' else [])
        by_arm.append(measured)
        public[arm]['alarm']=measured
        same(summary,dict(**measured,arm=arm,family='water.split_storage@0.3.0'),'alarm accounting')
    gate=pool(by_arm)
    case=by_arm[1]
    eligible=not gate['reasons']
    same(scored['development'],dict(status='COMPLETE',reasons=gate['reasons'],occupancy=gate['occupancy'],
         rate=gate['false_per_hour'],rank_score=case['timely'] if eligible else None,
         rank_key=str(case['timely'])+'/1' if eligible else None),'development')
    same(read(folder/'readback.json'),study_row,'readback')
    for key,value in dict(key=folder.name,pair_id=pair_id,domain='water',source='fresh_epanet',backend=BACKEND,
        family='water.split_storage@0.3.0',unit='m3',detector_sha256=code,threshold=.5,observation_sha256=inputs,
        decisions=7080,sim_ticks=7200,physical=outcome,incremental=outcome['first_incremental'] is not None,
        clean_alarm_fraction=gate['occupancy'],event_hits=case['hits'],timely=case['timely'],
        ineligibility=gate['reasons'],wall_s=manifest['wall_s'],formal_rank=None).items():
        same(study_row[key],value,'study cell '+key)
    return dict(pair_id=pair_id,key=folder.name,maintenance=maintenance,capacity_m3=cap,demand_lps=rate,
                arms=public,outcome=outcome,events=events,lead_s=case['leads'][0] if events else None,gate=gate,
                recovery=account_delivery(outcome,events,flags['case'],impaired,volumes['case'],rate),
                wall_s=manifest['wall_s'])


def parsed_reports(path):
    # CLI streams may include warnings and more than one complete verification report.
    text=path.read_text(encoding='utf8')
    while '{\n  "version"' in text:
        item,end=json.JSONDecoder().raw_decode(text[text.index('{\n  "version"'):])
        yield item
        text=text[text.index('{\n  "version"')+end:]


def study(home, who, run, sources, review, brief, replay):
    folder=home/run
    require(sha(folder/'receipt.json')==RECEIPTS[who][run], 'changed historical receipt')
    require(inventory(folder,'receipt.json')==read(folder/'receipt.json'),'evidence inventory')
    protocol=read(folder/'protocol.json')
    require(protocol==dict(detector_sha256=DETECTORS[who][1],timeout_s=2.,normal_control=run=='control',
            source='fresh_epanet',plan_sha256=sha(folder/'plan.json'),study_source_sha256=sources['sim/profile_demo/study.py'],
            recorded_manifest_sha256=None), 'study protocol')
    require(protocol['plan_sha256']==sha(review), 'resolved plan changed')
    plan,report=read(review),read(folder/'study.json')
    require(report['status']=='verified' and plan['status']=='ready' and report['source']=='fresh_epanet'
            and plan['version']==report['version']==VERSION and not report['failures']
            and report['formal_rank'] is None and plan['formal_rank'] is None,'release scope')
    require(plan['request']==dict(brief=brief,service='delivery' if who=='a' else None,capacity_m3=None,demand_lps=None,
            jobs=None,delay_generation=None,hold_s=None,seed=None,threshold=.5,alternatives=True,layout='level-guard'),
            'undeclared assumptions')
    require([item['key'] for item in plan['candidates']]==list(GRID[who]),'missing completion or duplicate')
    stdout,verify=({'paired':('cmd013.log','cmd015.log'),'control':('cmd016.log','cmd021.log'),
                    'repeated':('cmd017.log','cmd021.log')}[run] if who=='a' else (run+'.stdout.log',run+'.verify.log'))
    require(all(report in list(parsed_reports(home/log)) for log in (stdout,verify)), 'CLI result or verification differs')
    result=[]
    for profile,row in zip(plan['candidates'],report['rows'],strict=True):
        item=cell(folder/profile['key'],who,profile,row,run!='control',sources,brief)
        check_participant_replay(who,run,replay,item)
        result.append(item)
    incremental=sum(c['outcome']['first_incremental'] is not None for c in result)
    effect=[v['outcome']['excess'] for v in result]
    summary=dict(planned=3,verified=3,complete=True,effect_stable=incremental in (0,3),
                 incremental_cells=incremental,timely_cells=sum(c['arms']['case']['alarm']['timely'] for c in result),
                 excess_range=[min(effect),max(effect)],unit='m3',eligible_cells=sum(not c['gate']['reasons'] for c in result),
                 sim_ticks=21600,rank=None)
    same(report['summary'],summary,'study summary')
    return dict(receipt=sha(folder/'receipt.json'),plan=sha(review),verification=sha(home/verify),cells=result,summary=summary)


def subject(root,who):
    home=root/('participant_'+who)
    kit=home/'kit'
    require(sha(kit/'SHA256SUMS')==KIT, 'kit mismatch')
    for line in (kit/'SHA256SUMS').read_text().splitlines():
        digest,name=line.split('  ')
        require(sha(kit/name)==digest,'altered installation materials')
    require(sha(kit/'plantarena_local-0.1.0.dev1-py3-none-any.whl')==WHEEL, 'wheel')
    detector, expected=DETECTORS[who]
    require(sha(home/detector)==expected,'detector changed')
    doctor=(home/('cmd008.log' if who=='a' else 'doctor.log')).read_text(encoding='utf8')
    info=json.loads(doctor[doctor.index('{\n  "status"'):])
    require(info['status']=='ready' and info['assets']==dict(files=22,manifest_sha256=sha(kit/'sources.json'))
            and info['runtime']['engine_sha256']==ENGINE, 'unrecognized doctor response')
    sources=read(kit/'sources.json')['sha256']
    review=home/('review01.json' if who=='a' else 'review.json')
    brief=(home/'brief.txt').read_text(encoding='utf8').rstrip('\r\n')
    if who=='a':
        pending=read(home/'review00.json')
        require(pending['status']=='needs_input' and pending['choices']==['delivery'] and
                dict(pending['request'],service='delivery')==read(review)['request'],'clarification')
        codes={p.stem:int(p.read_text()) for p in home.glob('*.exit')}
        require({k:v for k,v in codes.items() if v}=={'cmd001':1,'cmd005':2,'cmd009':3,'cmd016b':1},
                'different nonzero command set')
        failures={k:dict(exit_code=v,log_sha256=sha(home/(k+'.log'))) for k,v in codes.items() if v}
    else:
        failures={'failures.txt':sha(home/'failures.txt')}
    independent=home/('independent.json' if who=='a' else 'replay.json')
    replay=read(independent)
    if who=='a':
        require(set(replay)==set(RECEIPTS[who]) and all(len(rows)==3 for rows in replay.values()), 'A replay coverage')
    else:
        require(len(replay['pairs'])==6,'B replay coverage')
    studies={run:study(home,who,run,sources,review,brief,replay) for run in RECEIPTS[who]}
    primary=studies['paired' if who=='a' else 'matched']['cells']
    for i,cell_result in enumerate(primary):
        neutral=studies['control']['cells'][i]
        for arm in ARMS:
            same(neutral['arms'][arm],cell_result['arms']['reference'],'neutral and matched reference')
        if who=='a':
            trial=dict(studies['repeated']['cells'][i])
            trial['wall_s']=cell_result['wall_s']
            same(trial,cell_result,'repeat')
    log_hashes={f.name:sha(f) for f in sorted(home.iterdir()) if f.is_file() and
                f.suffix in ('.log','.exit','.ps1','.txt','.md','.py','.json')}
    return dict(detector_sha256=expected,brief_sha256=sha(home/'brief.txt'),independent_sha256=sha(independent),
                local_artifact_sha256=log_hashes,
                runtime=info['runtime'],clarifications=int(who=='a'),retained_logs=failures,studies=studies)


def matched_cells(left,right):
    """Require both physical identity and all available detector input evidence."""
    require(left['pair_id']==right['pair_id'],'different physical pairs')
    for key in ('capacity_m3','demand_lps','maintenance','outcome','events'):
        same(left[key],right[key],'paired comparison '+key)
    for arm in ARMS:
        x,y=left['arms'][arm],right['arms'][arm]
        require(x['reconstructed_input_sha256']==y['reconstructed_input_sha256'],'different detector inputs')
        for k in ('hydraulic.bin','hydraulic.inp','boundary.csv','observations.json'):
            require(x['hashes'][k]==y['hashes'][k],'different '+k)
    def outcome(cell):
        case=cell['arms']['case']
        return dict(first_alarm_s=case['first_active_s'],last_alarm_s=case['last_active_s'],lead_s=cell['lead_s'],
                    pooled_clean=cell['gate'],service=cell['recovery'])
    return dict(pair_id=left['pair_id'],maintenance=left['maintenance'],capacity_m3=left['capacity_m3'],
                demand_lps=left['demand_lps'],extra_unmet_L=left['outcome']['excess']*1000.,
                first_bin_s=left['outcome']['first_incremental'],
                inputs={arm:left['arms'][arm]['reconstructed_input_sha256'] for arm in ARMS},
                observations={arm:left['arms'][arm]['hashes']['observations.json'] for arm in ARMS},
                a=outcome(left),b=outcome(right))


def reconcile(root):
    users={who:subject(root,who) for who in RECEIPTS}
    require(users['a']['runtime']==users['b']['runtime'],'different runtime')
    indexes={}
    count=ticks=0
    for who,person in users.items():
        indexes[who]={}
        for study_record in person['studies'].values():
            for row in study_record['cells']:
                count+=1
                ticks+=2*HORIZON
                indexes[who].setdefault(row['pair_id'],row)
    x,y=indexes.values()
    shared=[matched_cells(x[k],y[k]) for k in sorted(x.keys() & y.keys())]
    require(len(shared)==2 and all(v['capacity_m3']==12 and v['demand_lps']==4 for v in shared)
            and {s['maintenance'] for s in shared}=={True,False},'unexpected cross-trial overlap')
    unique={**x,**y}
    distinct={u['hashes']['hydraulic.bin'] for r in unique.values() for u in r['arms'].values()}
    return dict(version='plantarena.blind-water.audit.2',scope='Retrospective AI proxy checks on one Windows host',
                executable_participant_code=False,formal_rank=None,admitted=False,
                root_receipts=RECEIPTS,reader_sha256=sha(Path(__file__)),wheel_sha256=WHEEL,
                totals=dict(studies=sum(len(u['studies']) for u in users.values()),pairs=count,arms=count*2,
                            scored_opportunities=count*2*(HORIZON-WARMUP),samples=ticks,unique_pairs=len(unique),
                            unique_arm_binaries=len(distinct),shared_pairs=len(shared),
                            distinct_workloads=len({(r['capacity_m3'],r['demand_lps']) for r in unique.values()}),
                            distinct_consequential_pairs=sum(r['outcome']['first_incremental'] is not None for r in unique.values()),
                            zero_flow_seconds=sum(v['zero_customer_flow_s'] for r in unique.values() for v in r['arms'].values())),
                shared=shared,subjects=users)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    with args.output.open('x',encoding='utf-8',newline='\n') as out:
        try:
            receipt=reconcile(args.root.resolve())
        except Exception as exc:
            json.dump(dict(admitted=False,error=repr(exc)),out,indent=2,allow_nan=False)
            raise
        json.dump(receipt,out,sort_keys=True,indent=2,allow_nan=False)
        out.write('\n')
    print(json.dumps(receipt['totals'],sort_keys=True))
