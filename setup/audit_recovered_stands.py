"""Independent wet receiver readback using recorded commands and cumulative meters.

No producer, simulator, PLC twin or certificate imports. Row k+1 contains the
command for [k,k+1). A quiet receipt ends the dose. Further liquid remains
physically in that cup but cannot be credited to a finished production dose.
"""
from array import array
import math


LANES = {'A': (1,25,27,7,8), 'B': (2,28,26,13,14)}
ORIGINS = ('[1]','[2]')
CROSSINGS = ('Mass','Tracer','Enthalpy','Origin[1]','Origin[2]')
ZERO = (0.,)*len(CROSSINGS)
LABELS = ('mass_kg','marker_kg','enthalpy_J','origin_1_kg','origin_2_kg')
TYPES = ('first_batch','second_batch','prime','post_quiet','before_grant','pending','inactive')
HOLDUPS = ('mix1','mix2','suction','recirculation','circulation','equalizer','reactor','buffer',
           'receiver','waste','toReactor','toBuffer','toReceiver','toWaste','fillA','fillB')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def difference(right,left):
    return tuple(a-b for a,b in zip(right,left,strict=True))


def label(vector):
    return dict(zip(LABELS,vector,strict=True))


def equal(x,y):
    """Control logs contain the original binary64 readings, without rounding."""
    if type(x) is dict:
        return type(y) is dict and x.keys()==y.keys() and all(equal(x[k],y[k]) for k in x)
    if type(x) is list:
        return type(y) is list and len(x)==len(y) and all(equal(a,b) for a,b in zip(x,y))
    if type(x) is float:
        return type(y) in (int,float) and x==y
    return type(x) is type(y) and x==y


def columns(lane):
    i,command,off,buffer,drain = LANES[lane]
    root = f'wet.line[{i}].'
    other = 'B' if lane=='A' else 'A'
    keys = dict(cmd=f'applied[{command}]',inactive=f'applied[{off}]',release=f'applied[{buffer}]',
                drain=f'applied[{drain}]',receiver=root+'measuredReceiverMass',
                reactor=root+'measuredReactorMass',temp=f'wet.measuredReactorTemperature[{i}]',
                buffer=root+'measuredBufferMass',released=root+'toBuffer.transferredMass',
                low=root+'receiverLow',effective=root+'effectiveFill'+lane,
                off_effective=root+'effectiveFill'+other,position=root+'fill'+lane+'.drive.position',
                off_position=root+'fill'+other+'.drive.position',flow=root+'fill'+lane+'.massFlow',
                off_flow=root+'fill'+other+'.massFlow')
    for side,head in (('',lane),('off_',other)):
        for channel in CROSSINGS:
            keys[side+channel]=root+'fill'+head+'.transferred'+channel
    for j in ORIGINS:
        keys['draw'+j]=root+'stockFeed.transferredOrigin'+j
        keys['in'+j]='wet.admittedOrigin'+j
    return keys


def ranges(events, lane, end, design):
    """The exit row is logged by next_step, with the *new* step number."""
    i = LANES[lane][0]
    sequence = design['sequence'].split(',')
    periods = []
    active = None
    previous = 0
    for item in events:
        t = round(item['time_s']*10)
        require(abs(t*.1-item['time_s']) < 1e-7 and previous <= t < end and item['line']==i,
                'Out-of-order phase evidence')
        previous = t
        if item.get('to')=='release':
            require(active is None and len(periods)<2 and item['from']=='cool' and
                    item['step']==2*len(periods) and item['program_step']==sequence[item['step']],
                    'Incorrect release entry')
            require(t>=10*(design['second_charge_not_before_s'] if periods else design['start_s']),
                    'Early batch release')
            active = t
        if item.get('from')=='release':
            require(active is not None and active<t and item['step']==1+2*len(periods)
                    and item['to']==('done' if periods else 'wait') and
                    item['program_step']==(None if periods else 'CIP'), 'Incorrect release exit')
            periods.append((active,t))
            active = None
    if active is not None:
        periods.append((active,end+1))
    return periods


class StandWitness:
    def __init__(self,plan):
        m = plan['metrology']
        require(plan['clock']['wet_s']==.1 and plan['clock']['native_read_channels']==618 and
                m['priming_lane']=='B' and m['prime_capacity_kg']==.35 and m['prime_close_kg']==.25 and
                m['package_close_kg']==.997 and m['capacity_each_kg']==40 and m['pots_per_lane']==38 and
                m['earliest_cycle_s']==65 and plan['stages']['production']==11500 and
                plan['gates']['origin_witness_kg']==1e-6, 'Unknown stand profile')
        self.plan = plan
        self.g = plan['gates']
        self.n = 0
        self.last = None
        self.keys = {k:columns(k) for k in LANES}
        self.data = {k:{name:array('d') for name in self.keys[k]} for k in LANES}
        self.faults = {}

    def test(self,ok,key,tick,lane=None):
        if not ok:
            self.faults.setdefault((lane,key),dict(lane=lane,check=key,tick=tick))

    def add(self,row):
        require(len(row)==618 and type(row['time']) in (int,float) and
                abs(row['time']-.1*self.n)<=self.g['clock_s'], 'Missing or off-grid native frame')
        for lane in LANES:
            series = self.data[lane]
            for field,column in self.keys[lane].items():
                v = row[column]
                require((type(v) in (int,float) and math.isfinite(v)) or
                        (type(v) is bool and field=='low'), 'Invalid physical reading')
                series[field].append(v)
        self.last = dict(row)
        self.n += 1

    def _phase(self,lane,windows):
        z = self.data[lane]
        end = self.n-1
        for i,(start,stop) in enumerate(windows):
            self.test(z['temp'][start]<=309.15,'hot_release',start,lane)
            if i:
                self.test(z['receiver'][start] < .74775+1.+.25 and z['drain'][start]==0,
                          'undrained_changeover',start,lane)
            if stop <= end:
                self.test(z['reactor'][stop]<=1 and z['released'][stop]-z['released'][start]>self.g['mass_kg']
                          and z['reactor'][start]>1,'empty_release',stop,lane)
        for t in range(1,end):
            should = any(start<=t<stop for start,stop in windows) and z['buffer'][t]<10
            self.test(z['release'][t+1]==float(should),'release_command',t,lane)

    def _join(self,periods):
        if any(not periods[k] for k in LANES):
            return None
        start = max(periods[k][0][1] for k in LANES)+1
        for t in range(start,min(self.n-1,40001)):
            if all(z['receiver'][t]>=6 and z['drain'][t]==0 for z in self.data.values()):
                releases = [sum(stop<t for _,stop in periods[k]) for k in LANES]
                return dict(tick=t,receiver_kg=[z['receiver'][t] for z in self.data.values()],released=releases)
        return None

    def _lane(self,lane,periods,join,logged):
        z, end = self.data[lane], self.n-1
        true = lambda ok,name,t:self.test(ok,name,t,lane)
        eps,origin = self.g['mass_kg'],self.g['origin_kg']
        slot = (40.-(.35 if lane=='B' else 0.))/38
        mass = z['Mass']
        # Reverse the one-scan latency. Intervals come from command edges,
        # never from the history's dose indices.
        rising,falling = [],[]
        for t in range(self.n):
            command = z['cmd'][t]
            true(command in (0.,1.) and (t>1 or command==0),'command',t)
            true(z['low'][t] in (0.,1.) and z['effective'][t]==(0. if z['low'][t] else command),
                 'head_interlock',t)
            true(z['inactive'][t]==z['off_effective'][t]==0 and abs(z['off_Mass'][t])<=eps and
                 abs(z['off_position'][t])<=eps and abs(z['off_flow'][t])<=eps,'wrong_head',t)
            true(-self.g['reverse_kg'] <= mass[t] <= 40.,'rack_capacity',t)
            true(-eps<=z['position'][t]<=1+eps,'drive_position',t)
            true(z['drain'][t] in (0.,1.) and z['release'][t] in (0.,1.),'transfer_input',t)
            true(z['Origin[1]'][t]+z['Origin[2]'][t]<=mass[t]+origin,'origin_exceeds_liquid',t)
            for j in ORIGINS:
                q = z['Origin'+j][t]
                true(-origin<=q<=z['draw'+j][t]+origin and
                     z['draw'+j][t]<=z['in'+j][t]+origin and abs(z['off_Origin'+j][t])<=origin,
                     'source_order'+j,t)
            if t:
                true(mass[t]>=mass[t-1]-self.g['reverse_kg'],'reversal',t)
                for j in ORIGINS:
                    true(z['Origin'+j][t] >= z['Origin'+j][t-1]-origin,'source_reversal'+j,t)
                if command != z['cmd'][t-1]:
                    (rising if command else falling).append(t-1)
        require(len(rising) in (len(falling),len(falling)+1),'Unpaired opening')
        require(len(rising)<=40,'Invalid number of slots')
        vector = lambda t:tuple(z[k][t] for k in CROSSINGS)
        buckets = {k:[] for k in TYPES}
        idle = vector(rising[0] if rising else end)
        buckets['before_grant'].append(idle)
        off = tuple(z['off_'+k][end] for k in CROSSINGS)
        buckets['inactive'].append(off)
        true(max(map(abs,mass[:(rising[0] if rising else end)+1]))<=eps,'unowned_liquid',0)
        true(all(abs(v)<=limit for v,limit in zip(vector(0),
             (eps,self.g['marker_kg'],self.g['energy_J'],origin,origin))),'opening_totalizer',0)
        completed,records,pending = [],[],None
        max_slot = 0.
        next_tick, count, state = 0,0,1
        reserved = 0.
        # For each measured opening find the first eligible tick in the idle
        # window, including delayed permissions after the original W3b join.
        ready = join['tick'] if join else end
        for index,opening in enumerate(rising):
            stop = rising[index+1] if index+1<len(rising) else end
            close = falling[index] if index<len(falling) else None
            require(opening>=1 and opening<stop and (close is None or opening<close<stop),
                    'Impossible command boundary')
            batch = sum(b<=opening for _,b in periods)
            prime = lane=='B' and index==0
            kind = 'prime' if prime else 'pot'
            count += int(not prime)
            limit,trigger = (.35,.25) if prime else (slot,.997)
            allowed = lambda t: (not z['drain'][t+1] and z['receiver'][t]>=.74775+1+.25 and
                                 not any(a<=t<b for a,b in periods))
            expected = next((t for t in range(ready,opening+1) if allowed(t)),None)
            true(join is not None and batch>0 and expected==opening and count<=38,
                 'unearned_or_missing_grant',opening)
            true(mass[opening]+limit<=40.,'reservation_overflow',opening)
            aperture = close if close is not None else end
            true(not any(mass[t]-mass[opening]>=trigger for t in range(opening+1,aperture)),
                 'late_close',opening)
            if close is not None:
                true(mass[close]-mass[opening]>=trigger,'premature_close',close)
            true(any(z['effective'][t]>0 and z['position'][t]>0 for t in range(opening+1,aperture+1)),
                 'no_actuation',opening)
            quiet = None
            if close is not None:
                moved = close
                for t in range(close+1,min(end,stop+1)):
                    if mass[t]>mass[moved]+1.e-6:
                        moved=t
                    if t*.1-moved*.1 >= .5:
                        quiet=t
                        break
            true(quiet is not None or stop==end,'overlapping_reservation',opening)
            true(not any(opening < start <= (quiet if quiet is not None else end)
                         for start,_ in periods),'release_during_dose',opening)
            peak = max(mass[opening:stop+1])-mass[opening]
            max_slot = max(max_slot,peak)
            true(peak<=limit,'slot_capacity',opening)
            event = dict(kind=kind,number=count,batch=batch,open_tick=opening,begin_kg=mass[opening],
                         close_kg=trigger,capacity_kg=limit,close_tick=close,
                         at_close_kg=None if close is None else mass[close],end_tick=quiet,
                         settling_tail_kg=0.,idle_residual_kg=0.,collected_kg=mass[stop]-mass[opening])
            if close is not None:
                event.update(close_reason='threshold',settling_tail_kg=mass[quiet if quiet is not None else end]-mass[close])
            next_tick = opening+650
            if quiet is not None:
                delivered = mass[quiet]-mass[opening]
                event.update(end_kg=mass[quiet],delivered_kg=delivered,quiet_readback_kg=delivered,
                             idle_residual_kg=mass[stop]-mass[quiet])
                completed.append(event)
                category = 'prime' if prime else ('second_batch' if batch==2 else 'first_batch')
                buckets['post_quiet'].append(difference(vector(stop),vector(quiet)))
                ready = max(next_tick,quiet+1)
            else:
                category = 'pending'
                pending = event
                reserved = limit
                state = 2 if close is None else 4
            receipt = difference(vector(quiet if quiet is not None else end),vector(opening))
            tail = difference(vector(quiet if quiet is not None else end),vector(close)) if close is not None else ZERO
            residual_after_quiet = difference(vector(stop),vector(quiet)) if quiet is not None else ZERO
            true(all(value>=-origin for value in receipt[3:]) and sum(receipt[3:])<=receipt[0]+origin,
                 'incorrect_slot_provenance',opening)
            buckets[category].append(receipt)
            records.append(dict(open_tick=opening,close_tick=close,quiet_tick=quiet,category=category,
                                batch=batch,peak_kg=peak,measured=label(receipt),settling_included=label(tail),
                                post_quiet_excluded=label(residual_after_quiet),
                                idle_residual_kg=event['idle_residual_kg'],tail_kg=event['settling_tail_kg']))
        if not pending and count < 38 and ready < end:
            state = 3
            for t in range(ready,end):
                if (z['receiver'][t]>=.74775+1+.25 and not z['drain'][t+1] and
                        not any(a<=t<b for a,b in periods)):
                    true(False,'omitted_grant',t)
                    break
        quantities = [idle[0]]+[p['collected_kg'] for p in completed]
        if pending:
            quantities.append(pending['collected_kg'])
        computed = dict(completed=completed,pending=pending,next_tick=next_tick,pots=count,
                        meter_kg=mass[end],idle_before_first_kg=idle[0],off_head_kg=off[0],
                        reserved_kg=reserved,max_slot_kg=max_slot,max_lane_kg=max(mass),
                        last_state=state,waiting=state==3,residual_kg=mass[end]-math.fsum(quantities),
                        remaining_pots=38-count,remaining_kg=40-mass[end],pot_capacity_kg=slot)
        true(equal(computed,logged),'stand_record',end)
        totals = {k:label(tuple(math.fsum(v[j] for v in vs) for j in range(5))) for k,vs in buckets.items()}
        residual = difference(vector(end),tuple(math.fsum(totals[k][name] for k in TYPES if k!='inactive')
                                                for name in LABELS))
        true(all(abs(x)<=bound for x,bound in zip(residual,(eps,self.g['marker_kg'],self.g['energy_J'],
             origin,origin))),'attribution',end)
        true(pending is None,'incomplete_receiver',end)
        root = f'wet.line[{LANES[lane][0]}].'
        earliest = 10*self.plan['program'][LANES[lane][0]-1]['second_charge_not_before_s']
        window = min(earliest,end)
        retained = []
        for j in ORIGINS:
            amounts = {node:self.last[root+node+'.originMass'+j] for node in HOLDUPS}
            supplied = z['draw'+j][end]+self.last[root+'waterFeed.transferredOrigin'+j]
            stock = math.fsum(amounts.values())
            closure = supplied-stock-z['Origin'+j][end]-z['off_Origin'+j][end]
            true(abs(closure)<=origin and min(amounts.values())>=-origin,'retained'+j,end)
            retained.append(dict(stock_meter_kg=z['draw'+j][end],both_inlets_kg=supplied,
                                 later_stock_meter_kg=z['draw'+j][end]-z['draw'+j][window],
                                 downstream_kg=stock,waste_kg=amounts['waste'],residual_kg=closure))
        return dict(completed=len(completed),pending=pending,peak_slot_kg=max_slot,peak_lane_kg=max(mass),
                    retained_origins=retained,peak_flow_kg_s=max(z['flow']),peak_drive=max(z['position']),
                    booked_pots=count,remaining_pots=38-count,reserved_kg=reserved,dispositions=totals,
                    residual=label(residual),slots=records,
                    later_origins_present=all(totals['second_batch'][k]>self.g['origin_witness_kg']
                                              for k in LABELS[3:]))

    def report(self,history):
        self.faults = {}
        end = self.n-1
        require(end>=1 and len(history['stages'])==2,'No paired stand evidence')
        logged = history['stands']
        periods = {k:ranges(history['stages'][i],k,end,self.plan['program'][i])
                   for i,k in enumerate(LANES)}
        for k in LANES:
            self._phase(k,periods[k])
        join = self._join(periods)
        self.test(equal(join,logged['join']),'join_record',end)
        self.test(logged['through_tick']==end and logged['terminal_observed'] is True and
                  logged['physical_body'] is False and logged['customer_release'] is False and
                  logged['formal_rank'] is None and set(logged['receivers'])==set(LANES),'scope',end)
        self.test(logged['trip'] is False and not logged['failures'],'stand_trip',end)
        lanes = {k:self._lane(k,periods[k],join,logged['receivers'][k]) for k in LANES}
        checks = dict(full_horizon=end==115000,joined=join is not None,
                      two_releases=all(len(ws)==2 and ws[-1][1]<end for ws in periods.values()),
                      observed_complete=logged['accounting_complete'] is True,
                      matched_records=not self.faults,
                      b_prime=sum(p['category']=='prime' for p in lanes['B']['slots'])==1,
                      both_sources_at_stock_meters=all(v['later_stock_meter_kg']>self.g['origin_witness_kg']
                             for lane in lanes.values() for v in lane['retained_origins']),
                      both_sources_in_each_second_batch=all(v['later_origins_present'] for v in lanes.values()))
        return dict(passed=all(checks.values()),samples=self.n,checks=checks,
                    failures=list(self.faults.values()),join=join,release_intervals=periods,lanes=lanes,
                    scope='Completed pot masses from grant through quiet. Earlier product, priming, pending '
                          'and later idle liquid carry no second-batch credit. No dry custody or release.',
                    physical_body=False, customer_release=False, admitted=False, formal_rank=None)
