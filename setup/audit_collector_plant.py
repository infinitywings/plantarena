"""Read the native V3 plant at a fixed, completed prefix, or its full closed run.

A prefix is a diagnostic. It cannot certify closure, absence of failures after
the cut, product release or a production score. Requires the original archives.
"""
import argparse
from collections import defaultdict
import csv
import gzip
import hashlib
from itertools import islice
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/'setup'))
from audit_s1_startup_prime import Balance, CFG, CONFIG_DIGEST, HEADS, SPEC, TOTAL, parse_number
from audit_carriage_variants import segment
from audit_collector_plc import OUTPUTS
from sim.materialflow.wet_plc import input_names
from setup.s1_readback_v2 import located, expected_properties, verify_properties, supplied_body_ids
from sim.materialflow import s1_delta

JOIN = 29318
TOL = [1e-9, 1e-14, 1e-5]
ZERO = [0., 0., 0.]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def records(p):
    with p.open('rb') as f:
        for line in f:
            require(line.endswith(b'\n'), 'Incomplete record in '+p.name)
            yield json.loads(line)


def close(a, b, limits=TOL):
    return all(abs(x-y) <= eps for x, y, eps in zip(a, b, limits, strict=True))


def plus(a, b):
    return [x+y for x,y in zip(a,b,strict=True)]


def difference(a, b):
    return [x-y for x,y in zip(a,b,strict=True)]


def sensors(flags, seq):
    return [1 + 2*int(flags['indexed']) + 4*int(flags['home']), flags['cup_g'], flags['draw_g'],
            *[int(flags[k]) for k in ('up', 'high', 'available', 'low', 'fault', 'quiet')], seq,
            int(flags['clear'])]


def check_input(t, tx, public, flags, receipt):
    seq = (t-1) % 65535 + 1
    q = tx['qw']
    require(tx['tick'] == tx['ql'][0] == t and tx['seq'] == q[0] == seq and
            len(q) == 122 and len(tx['ql']) == 21 and q[1:4] == [0,1,0] and not tx['diff'],
            f'Wet controller at {t}')
    values = [t, 2 << 40, 60 << 40] + [round(x*(1 << 40)) for x in public]
    encoded = [(num >> n) & 65535 for num in values for n in (48,32,16,0)]
    words = sensors(flags,seq) if flags is not None else [0]*11
    require(tx['written'] == [seq,2,0,561,306,*words,*encoded] and q[47] == words[9],
            f'Input image at {t}')
    require(len(receipt) == 28 and all(receipt[i] == q[k]/1000 for i,k in enumerate(OUTPUTS)),
            f'Command at {t} was not applied at the next endpoint')


def native(folder, end, complete, consumer):
    require(digest(CFG) == CONFIG_DIGEST, 'Changed commissioning limits')
    cfg = read(CFG)
    data = folder/'native_line'
    txs = records(data/'wet_plc_trace.jsonl')
    instruments = records(folder/'collector_signals.jsonl')
    hot, cold = 0, 0
    with (data/'line_res.csv').open(newline='') as fp:
        stream = csv.reader(fp)
        header = next(stream)
        balance = Balance(header,cfg['limits'])
        idx = balance.indices
        taps = [idx[k] for k in input_names()]
        applied = [idx[SPEC['receipt'][k]] for k in SPEC['payload']]
        require(len(applied) == 28, 'Expected 28 applied commands')
        def row(t):
            fields = next(stream,None)
            require(fields and len(fields) == len(header), f'Missing native endpoint {t}')
            values = [parse_number(v) for v in fields]
            require(abs(values[idx['time']]-t/10) < 1e-6, f'Native time {t}')
            balance.observe(values,t)
            return values
        row(0)
        current = row(1)
        for tick in range(1,end):
            right = row(tick+1)
            tx = next(txs)
            signal = next(instruments) if tick >= JOIN else None
            public = [current[i] for i in taps]
            check_input(tick,tx,public,signal['signals'] if signal else None,[right[i] for i in applied])
            t_hot,t_cold = (round(x*2**40)/2**40 for x in public[-2:])
            hot = 1000 if t_hot < 347.15 else 0 if t_hot > 349.15 else hot
            cold = 1000 if t_cold > 294.15 else 0 if t_cold < 292.15 else cold
            require(tx['qw'][12:14] == [hot,cold], f'Utility relay at {tick}')
            if signal is not None:
                delta = {k:[right[idx[h+'.'+col]]-current[idx[h+'.'+col]] for col in TOTAL]
                         for k,h in zip('AB',HEADS)}
                consumer.interval(tick,tx,signal,delta,dict(zip(header,current)),dict(zip(header,right)))
            current = right
        if complete:
            require(next(stream,None) is next(txs,None) is next(instruments,None) is None, 'Extra native data')
    return dict(end_tick=end, samples=end+1, applied_values=28*(end-1),
                max_absolute=balance.peaks, peak_at_tick=balance.at,
                global_limits_kg_kg_J_kg=balance.limits)


def motion(rows, start, returning, parked, *, commissioned=False):
    require(0 < start < returning < parked < len(rows), 'Invalid motion intervals')
    indexed, home = (start+240, returning+360) if commissioned else (returning,parked)
    require(indexed <= returning and home <= parked, 'Overlapping measurement windows')
    legs = dict(index=segment(rows,start,indexed), retract=segment(rows,returning,home))
    for leg, expected in zip(legs.values(),(.27,-.27)):
        require(abs(leg['displacement_m']-expected) <= .002, 'Incomplete carriage travel')
    ok = all(x['integral_error_m'] <= .002 and x['trapezoid_error_m'] <= .002 and
             x['max_speed_gap_m_s'] <= .005 for x in legs.values())
    dwell = {}
    if commissioned:
        dwell = dict(filling=segment(rows,indexed,returning),draining=segment(rows,home,parked))
        ok &= all(x['integral_error_m'] <= .002 and x['trapezoid_error_m'] <= .002 and
                  x['max_speed_gap_m_s'] <= .005 for x in dwell.values())
    return dict(legs=legs, dwell=dwell, velocity_consistent=ok)


def candidate(amount, lane, limits):
    kg, tracer, energy = amount
    require(kg > 0 and tracer >= 0 and energy > 0, 'Invalid dose')
    share = tracer/(kg*limits['marker_per_stock_kg'])
    lo, hi = limits['share'][lane]
    return dict(kg=kg, marker_kg=tracer, enthalpy_J=energy, share=share,
                inside_candidate_limits=limits['kg'][0] <= kg <= limits['kg'][1] and lo <= share <= hi)


def pose(r, frame, mass):
    require(r['frame'] == r['steps'] == frame and abs(r['time_s']-frame/120) <= 1e-6 and
            all(len(r[key]) == int(frame>0) and all(abs(t-1/120)<=1e-8 for t in r[key])
                for key in ('pre','post')), f'Physical clock at {frame}')
    require(abs(r['mass_kg']-.12-mass) <= 2e-6 and abs(r['q'][0])>.9999 and
            math.hypot(*r['v'])<=.35, f'Inconsistent rigid load at {frame}')
    p,head = r['p'],r['nozzle']
    stopped = math.hypot(*r['v']) <= .005
    home = stopped and math.dist(p,(3.15,-1.02,.92)) <= .002
    index = stopped and math.dist(p,(3.15,-.75,.92)) <= .002
    up = abs(head[2]-.98) < .003
    require(home or (up and head[2]-.02-p[2] >= .035), 'Tip collision margin')
    require(not index or (abs(head[0]-p[0])<.04 and abs(head[1]-p[1])<.05), 'Outlet projection')
    return home,index,up


def id_of(code, lane):
    if not code:
        return None
    base = 1001 if lane == 'A' else 2001
    require(0 <= code-base < 999, 'Dry item code')
    return f'{lane}{code-base:03d}'


def packages(path, complete):
    if complete:
        yield from s1_delta.records(path/'trace.jsonl.gz')
    else:
        # Only use complete records. No SHA sidecar exists until this stream is closed.
        with gzip.open(path/'trace.delta.jsonl.gz','rb') as stream:
            for n, raw in enumerate(stream):
                require(raw.endswith(b'\n'), 'Incomplete raw row')
                index, _, _, row = json.loads(raw)
                require(index == n, 'Shifted delta ordinal')
                yield row


class Reader:
    def __init__(self, folder, complete=False):
        self.folder = folder
        self.physical = packages(folder,complete)
        manifest = read(folder/'manifest.json')
        self.ids = list(manifest['initial_locations']) + supplied_body_ids(manifest)
        self.dim = manifest['body_size_m']
        self.wall = manifest['plan']['body_wall_m']
        self.tare = manifest['body_tare_kg']
        initial = read(folder/'wet_initial.json')
        self.props = {k:expected_properties(self.dim,self.wall,self.tare,0.,
                      initial[k[0]]['nozzleDensity']) for k in self.ids}
        self.errors = ZERO[:]
        self.b_start = self.b_command = self.b_motion = None
        self.max_preclearance_displacement = 0.
        self.min_support = math.inf
        self.frames = records(folder/'collector_frames.jsonl')
        self.dry = records(folder/'dry_plc_journal.jsonl')
        self.routes = records(folder/'collector_routes.jsonl')
        self.waste = records(folder/'collector_drain.jsonl')
        self.left = next(self.frames)
        self.history = [self.left]
        self.station = {lane:dict(item=None,feed=False) for lane in 'AB'}
        self.clear = True
        self.cup = ZERO[:]
        self.withdrawn = 0.
        self.strokes = 0
        self.line = self.receiver = ZERO[:]
        self.dispatch = self.retract = self.connected = self.permit = None
        self.first = {}
        self.by_item = defaultdict(lambda:ZERO[:])
        self.released = set()
        self.granted = {}
        self.departed = set()
        self.exit = {}
        self.tails = defaultdict(float)
        self.wet_digest = hashlib.sha256()
        self.dry_digest = hashlib.sha256()
        self.unassigned = [0.,0.,0.]
        self.cup_total = ZERO[:]
        self.limits = read(CFG)['limits']

    def interval(self,t,tx,signal,delta,lo,hi):
        n = t-JOIN+1
        f = 12*n
        self.wet_digest.update(json.dumps([tx[k] for k in ('tick','seq','written','qw','ql')],
                                          separators=(',',':')).encode()+b'\n')
        row = next(self.routes)
        macro = next(self.physical)
        require(macro['tick'] == n*60 and abs(macro['sim_s']-n/10)<1e-7 and
                set(macro['items']) == set(self.ids) == set(macro['contents']['items']),
                'Material identities or macro clock')
        require(row['frame'] == signal['frame'] == f and row['tick'] == signal['tick'] == t and
                signal['prior_s'] == self.station and row['packets'] == delta, f'Endpoint {t}')
        left = pose(self.left,f-12,self.cup[0])
        segment_rows = list(islice(self.frames,12))
        require(len(segment_rows) == 12,'Missing physical interval')
        points = [left]+[pose(r,i,self.cup[0]) for i,r in enumerate(segment_rows,f-11)]
        require(math.dist(macro['mechanism_positions_m']['Nozzle_B'],segment_rows[-1]['nozzle']) < 1e-6,
                'Nozzle image drift')
        if self.permit is None:
            self.history.extend(segment_rows)
        head = 'line[2].fillB.'
        flags = dict(indexed=left[1],home=left[0],up=left[2],high=self.left['mass_kg']-.12 >= .30,
                     available=self.receiver[0] < .45,low=self.cup[0] <= .020+1e-12,
                     fault=False,quiet=abs(lo[head+'massFlow'])<1e-6 and abs(lo[head+'drive.position'])<1e-4,
                     clear=self.clear,cup_g=max(0,round((self.left['mass_kg']-.12)*1000)),
                     draw_g=round(round(self.withdrawn*1e9)/1e6))
        require(signal['signals'] == flags, f'Instrument mismatch at {t}: {flags} {signal["signals"]}')
        q = tx['qw']
        require(q[31] == 0 and q[27] in (1,2) and not(q[28] and q[29]),'Faulted or overlapping action')
        if self.dispatch is None:
            require(q[27] == 1 and all(x[0] for x in points),'Dispatch before dock')
            self.dispatch = f
        if q[27] == 2 and self.retract is None:
            require(flags['quiet'] and all(x[1] for x in points),'Retract with open head')
            self.retract = f
        require(q[27] == (2 if self.retract else 1), 'Re-entry')
        for i,lane in enumerate('AB'):
            previous = self.station[lane]
            state, batch = q[66+i*25], q[50+i*24]
            kg = delta[lane]
            actual = row['measured'][lane]
            supported = located(macro,lane,self.dim,self.wall)
            if lane == 'B' and points[-1][1]:
                require(supported is None, 'Two apertures')
                supported = 'CUP_B'
            require(actual == supported, f'Geometry {t} {lane}')
            granted = state == 2
            prime = lane == 'B' and q[43] == 1
            if prime:
                require(all(x[1] and x[2] for x in points) and self.clear and
                        actual == 'CUP_B' and not previous['feed'] and previous['item'] is None
                        and not self.retract and not q[30] and not q[29], 'Unprotected cup')
                self.cup = plus(self.cup,kg)
                self.cup_total = plus(self.cup_total,kg)
                require(0 <= self.cup[0] < .30,'Overflow')
            else:
                if lane == 'B':
                    require(not q[28] and (not previous['feed'] or q[30]) and
                            q[43] == (2 if q[30] and state in (2,4) else 0), 'Wrong destination')
                item = previous['item']
                if granted:
                    require(previous['feed'] and item and actual == item and
                            (lane == 'A' or q[30]), 'Unassigned package grant')
                    if item not in self.granted:
                        self.granted[item] = (n,batch)
                        self.first.setdefault(lane,item)
                    require(self.granted[item][1] == batch and item not in self.released, 'Repeated fill')
                elif item in self.granted:
                    self.released.add(item)
                if close(kg,ZERO) and (min(kg)<0 or actual not in self.granted or actual != item):
                    self.unassigned = plus(self.unassigned,kg)
                elif not close(kg,ZERO) or kg[0]>0:
                    require(min(kg)>=0 and actual == item and actual in self.granted,
                            f'No recipient {lane} {t}')
                    self.by_item[item] = plus(self.by_item[item],kg)
                    if not granted:
                        self.tails[item] += kg[0]
                    if kg[0] > 1e-10:
                        density = hi[f'line[{i+1}].productDensity']
                        self.props[item] = expected_properties(self.dim,self.wall,self.tare,
                                                               self.by_item[item][0],density)
            require(row['routed']['wet'][lane] == dict(batch=batch,granted=granted and not prime),
                    'Wrong grant exported to QA')
        if self.retract and left[0]:
            self.connected = self.connected or f-12
        if self.connected:
            require(all(x[0] for x in points),'Unstable service connection')
            w = next(self.waste)
            require(w['tick'] == t and w['end_tick'] == t+1 and w['drain'] == bool(q[29])
                    and not w['blocked'] and w['receiver_id'] == 'WASTE-B-001', 'Waste event')
            draw = min(.0025,max(0.,self.cup[0]-.020)) if q[29] else 0.
            self.withdrawn += draw
            self.strokes += int(q[29])
            def portion(mass):
                return [v*mass/self.cup_total[0] for v in self.cup_total]
            self.cup = portion(self.cup_total[0]-self.withdrawn)
            self.line = portion(min(.010,self.withdrawn))
            self.receiver = portion(max(0.,self.withdrawn-.010))
            require(close(w['cup'],self.cup) and close(w['line'],self.line) and close(w['receiver'],self.receiver)
                    and close(w['delta'],portion(draw)) and abs(w['flow_kg_s']-draw*10)<1e-10,
                    f'Drain material mismatch at {t}')
        else:
            require(not q[29],'Drain before service connection')
        require(close(row['cup'],self.cup) and abs(row['mass_kg']-.12-self.cup[0]) <= 2e-6
                and 0 <= row['shift'] <= 1e-6, 'Loaded cup readback')
        if q[30]:
            require(self.connected and self.strokes and left[0] and not q[29] and
                    abs(self.cup[0]-.020) < 1e-9 and q[15] == 6,'Early admission')
            self.permit = self.permit or f
        else:
            require(self.permit is None,'Clearance revoked')
        for d,block in ((6,'K'),(6,'C'),(0,'K'),(0,'C'),(0,'S')):
            dry = next(self.dry)
            self.dry_digest.update(json.dumps([dry[k] for k in ('tick','seq','written','qw','ql')],
                                              separators=(',',':')).encode()+b'\n')
            require(dry['frame'] == f-d and dry['block'] == block and dry['tick'] == (f-d)*5 and
                    not dry['mismatch'] and dry['rebuilt_ok'],'Dry ordering or twin')
        self.clear = dry['written'][511] == 0
        require(self.clear == (not macro['instrument_image']['FILL_B']['present']), 'Zone occupancy')
        b = macro['items']['B000']
        if self.b_start is None:
            self.b_start = b['position_world_m']
        belt = dry['ql'][90]/2**40
        require(belt == macro['commands_m_s']['EXT_B'], 'B dispatch differs from PLC')
        distance = math.dist(b['position_world_m'],self.b_start)
        if self.b_command is None:
            self.max_preclearance_displacement = max(distance,self.max_preclearance_displacement)
            self.min_support = min(self.min_support,b['support_forces_N'].get('EXT_B',[0.,0.,0.])[2])
            require(self.min_support > .25*self.tare*9.81 and distance <= .002 and
                    macro['drive_speed_m_s']['EXT_B'] == 0., 'B moved before permission')
            if belt:
                require(self.permit and f >= self.permit and belt > 0, 'Unpermitted B command')
                self.b_command = f
        if not self.b_motion and distance > .0001:
            require(self.b_command and f > self.b_command and b['position_world_m'][0]<self.b_start[0],
                    'B motion did not follow dispatch')
            self.b_motion = f
        for i, uid in enumerate(self.ids):
            require(close(macro['contents']['items'][uid], self.by_item.get(uid,ZERO)),
                    f'Package inventory at {t} {uid}')
            errors = verify_properties(macro,i,self.props[uid])
            self.errors = [max(x,y) for x,y in zip(errors,self.errors)]
        for i,lane in enumerate('AB'):
            prior = self.station[lane]['item']
            current = id_of(dry['qw'][171+i],lane)
            if prior and current != prior and prior in self.granted:
                require(prior in self.released, 'Package left before closure')
                self.departed.add(prior)
                self.exit[prior] = f
            self.station[lane] = dict(item=current,feed=bool(dry['qw'][173+i]&16))
        require(q[30] or dry['qw'][174] == 0,'B command during collection')
        self.left = dict(segment_rows[-1],mass_kg=row['mass_kg'])

    def result(self, complete):
        if complete:
            require(all(next(s,None) is None for s in (self.dry,self.routes,self.frames,self.waste,self.physical)),
                    'Extra dry or collector data')
        travel = motion(self.history,self.dispatch,self.retract,self.permit,commissioned=True) if self.permit else None
        quality = [e for e in records(self.folder/'quality_events.jsonl') if e['event']=='grant'
                   and e['tick'] <= self.left['frame']*5]
        require({e['item_id']:(e['tick']//60,e['batch']) for e in quality} == self.granted
                and len(quality)==len(self.granted),'Unmatched QA identity')
        require(all((e['item_id']==self.first[e['lane']]) == e['first'] and
                    e['wet_tick']==JOIN+e['tick']//60-1 for e in quality), 'First unit or tick')
        doses = {item:candidate(self.by_item[item],item[0],self.limits)
                 for item in sorted(self.departed) if self.by_item[item][0]>0}
        for item, dose in doses.items():
            dose.update(grant_frame=12*self.granted[item][0], station_exit_frame=self.exit[item],
                        after_grant_kg=self.tails[item])
        require(abs(self.unassigned[0]) < self.limits['unassigned_kg'], 'Unassigned liquid')
        return dict(physical_steps=self.left['frame'], clearance_frame=self.permit, motion=travel,
                    coupled_wet_images=self.wet_digest.hexdigest(), coupled_dry_images=self.dry_digest.hexdigest(),
                    first_b=dict(dispatch_frame=self.b_command, motion_frame=self.b_motion,
                                 max_shift_before_dispatch_m=self.max_preclearance_displacement,
                                 min_support_before_dispatch_N=self.min_support),
                    body_observations=len(self.ids)*self.left['frame']//12, mass_com_inertia_max=self.errors,
                    opening_cup=self.cup_total, cup=self.cup, line=self.line, waste=self.receiver,
                    strokes=self.strokes, unassigned=self.unassigned, first=self.first, grants=len(self.granted),
                    measured_after_station_exit=doses, released_to_customer=False)


def audit(folder,steps):
    complete = steps is None
    if complete:
        outcome = read(folder/'result.json')
        require(outcome['component_expectation_met'] and (folder/'planned_stop_restart.json').is_file()
                and not (folder/'failure.json').exists(), 'No completed production stop')
        steps = outcome['samples']
    require(type(steps) is int and 0 < steps <= 9000, 'Expected a positive macro count')
    reader = Reader(folder,complete)
    m = read(folder/'manifest.json')
    require(m['s1_collector']['version']==3 and m['order_count']==2 and
            m['plan']['planned_stop']['stop_at_s']==400 and
            all(digest(folder/'source'/k)==v for k,v in m['source_sha256'].items()), 'Acquisition snapshot')
    checks = native(folder,JOIN+steps,complete,reader)
    inventory = reader.result(complete)
    return dict(scope='closed interval' if complete else 'fixed prefix only', intervals=steps,
                manifest_sha256=digest(folder/'manifest.json'), scope_includes_stopped_restart=complete,
                physical_motion_accepted=bool(inventory['motion'] and inventory['motion']['velocity_consistent']),
                native=checks, receipts=inventory, reader_sha256=digest(Path(__file__)),
                whole_testbed_qualified=False, production_ranking=False, physical_pairs_added=0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--intervals',type=int)
    parser.add_argument('--output',required=True,type=Path)
    args = parser.parse_args()
    with args.output.open('x',encoding='utf8',newline='\n') as out:
        try:
            evidence = audit(args.folder,args.intervals)
        except Exception as error:
            json.dump(dict(verified=False, reason=repr(error), reader_sha256=digest(Path(__file__))),out)
            raise
        json.dump(evidence,out,indent=2,allow_nan=False)
        out.write('\n')
    print(evidence['scope'],evidence['intervals'],evidence['receipts']['first'])
