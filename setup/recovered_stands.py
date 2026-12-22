"""Finite wet collection stands for prospective recovery production.

Call begin at the current measurement, before the recipe scan. Keep W3b's
release_hold.update, then scan the recipe, then DoseTwin with the returned
requests. Call end immediately afterwards. Call finish only on the terminal
measurement, without an extra controller scan.

One public head totalizer per lane is the collected mass boundary. The old
receiver remains in place until the next grant. Its post-quiet residual is
recorded separately from the quiet readback. No dry body or packaging claim.
"""
from copy import deepcopy
import math


HEADS = {'A': (1, 'A'), 'B': (2, 'B')}
PUBLIC = frozenset(
    [f'line[{i}].{name}' for i in (1,2) for name in
     ('measuredMixMass','measuredReactorMass','measuredBufferMass','measuredFraction1','measuredFraction2',
      'measuredReceiverMass','fillA.transferredMass','fillB.transferredMass')] +
    ['measuredReactorTemperature[1]', 'measuredReactorTemperature[2]',
     'hot.reservoirTemperature', 'cold.reservoirTemperature'])
JOIN_KG = 6.0
JOIN_LIMIT = 40000   # Original W3b joinable() runs before the 4000 s timeout test.
GRANT_MIN_KG = .74775 + 1.0 + .25
CLOSE = {'prime':.25, 'pot':.997}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


class StandBank:
    """Each lane has 38 single-use product pots. B has a separate prime cup.

    The 40 kg lane capacity includes the prime and all residual liquid.
    Split the unreserved capacity equally across product slots. This is a
    software mass envelope, not a geometric characterization. Admission
    reserves an entire slot before opening, leaving room beyond the close
    trigger. Any overrun is retained and latches a common request inhibit.
    """
    def __init__(self,plan):
        m = plan['metrology']
        require(plan['clock']['wet_s'] == .1 and m['priming_lane'] == 'B' and
                m['capacity_each_kg'] == 40 and m['pots_per_lane'] == 38 and
                m['prime_capacity_kg'] == .35 and m['earliest_cycle_s'] == 65 and
                m['prime_close_kg'] == CLOSE['prime'] and m['package_close_kg'] == CLOSE['pot'],
                'Unsupported commissioning policy')
        self.prime = m['priming_lane']
        self.prime_limit = m['prime_capacity_kg']
        self.capacity = m['capacity_each_kg']
        self.limit = m['pots_per_lane']
        self.spacing = round(m['earliest_cycle_s']/plan['clock']['wet_s'])
        self.pot_limit = {k:(self.capacity-(self.prime_limit if k == self.prime else 0.))/self.limit
                          for k in HEADS}
        self.reverse = plan['gates']['reverse_kg']
        self.eps = plan['gates']['mass_kg']
        self.lanes = {k:dict(completed=[],pending=None,next_tick=0,pots=0,meter_kg=0.,
                             idle_before_first_kg=0.,off_head_kg=0.,reserved_kg=0.,
                             max_slot_kg=0.,max_lane_kg=0.,last_state=1,waiting=False) for k in HEADS}
        self.join = None
        self.tick = None
        self._request = None
        self.closed = False
        self.trip = False
        self.failures = []
        self._causes = set()

    def _trip(self,lane,reason,kg=None):
        self.trip = True
        if (lane,reason) not in self._causes:
            self.failures.append(dict(tick=self.tick,lane=lane,reason=reason,observed_kg=kg))
            self._causes.add((lane,reason))

    @staticmethod
    def _public(seen):
        require(set(seen) == PUBLIC and all(type(v) in (int,float) and math.isfinite(v) for v in seen.values()),
                'Expected twenty finite public measurements')

    def _measure(self,tick,seen):
        self._public(seen)
        require(not self.closed and self._request is None and type(tick) is int and
                (tick in (0,1) if self.tick is None else tick == self.tick+1), 'Out-of-order measurement')
        self.tick = tick
        for k,(i,head) in HEADS.items():
            s = self.lanes[k]
            value = seen[f'line[{i}].fill{head}.transferredMass']
            other = seen[f'line[{i}].fill{"B" if head=="A" else "A"}.transferredMass']
            delta = value-s['meter_kg']
            if delta < -self.reverse or value < -self.reverse:
                self._trip(k,'meter_reversed',delta)
            if abs(other) > self.eps:
                self._trip(k,'inactive_head_flow',other)
            s.update(meter_kg=value,off_head_kg=other,max_lane_kg=max(s['max_lane_kg'],value))
            if value > self.capacity:
                self._trip(k,'rack_capacity',value)
            p = s['pending']
            if p is None and s['completed']:
                p = s['completed'][-1]
                p['idle_residual_kg'] = value-p['end_kg']
            if p is None:
                s['idle_before_first_kg'] = value
                if abs(value) > self.eps:
                    self._trip(k,'flow_before_first_grant',value)
                continue
            p['collected_kg'] = value-p['begin_kg']
            if p['close_tick'] is not None and p['end_tick'] is None:
                p['settling_tail_kg'] = value-p['at_close_kg']
            s['max_slot_kg'] = max(s['max_slot_kg'],p['collected_kg'])
            if p['collected_kg'] > p['capacity_kg']:
                self._trip(k,p['kind']+'_capacity',p['collected_kg'])

    def _next(self,k):
        s = self.lanes[k]
        if k == self.prime and not s['completed'] and s['pending'] is None:
            return 'prime',self.prime_limit
        return 'pot',self.pot_limit[k]

    def _request_for(self,k):
        s = self.lanes[k]
        if s['pending'] is not None:
            p = s['pending']
            return s['last_state'] == 2 and p['collected_kg'] < p['close_kg']
        if self.tick < s['next_tick'] or s['pots'] >= self.limit:
            return False
        kind,slot = self._next(k)
        if s['meter_kg']+slot > self.capacity:
            self._trip(k,'insufficient_reserved_space',s['meter_kg'])
            return False
        return True

    def begin(self,tick,seen,recipe,dose):
        """Read the previous PLC state and the current row. No reservation on request alone."""
        self._measure(tick,seen)
        require(dose.lane_heads == HEADS and getattr(recipe,'release_mode',False) and len(recipe.lines) == 2,
                'Expected W3b with independent mapped heads')
        for k,s in self.lanes.items():
            grant = dose.lanes[k]
            require(grant.state == s['last_state'] and grant.dones == len(s['completed']),
                    'Unobserved dose transition')
        if self.join is None and not self.trip:
            mass = [seen[f'line[{i}].measuredReceiverMass'] for i in (1,2)]
            if all(line.line == i and line.released >= 1 and not recipe.discharge[i]['open'] and
                   mass[i-1] >= JOIN_KG for i,line in enumerate(recipe.lines,1)):
                self.join = dict(tick=tick,receiver_kg=mass,released=[line.released for line in recipe.lines])
            elif tick >= JOIN_LIMIT:
                self._trip(None,'first_batch_join_timeout')
        flags = {k:self.join is not None and not self.trip and self._request_for(k) for k in HEADS}
        self._request = {k:v and not self.trip for k,v in flags.items()}
        self._observed = dict(seen)
        return dict(self._request)

    def end(self,tick,seen,recipe,dose):
        """Bind grant, commanded close and quiet completion on the actual scan edge."""
        require(self._request is not None and tick == self.tick and self._observed == seen
                and dose.lane_heads == HEADS, 'Missing or altered begin scan')
        for k,(i,_) in HEADS.items():
            s = self.lanes[k]
            grant = dose.lanes[k]
            old = s['last_state']
            now = grant.state
            request = self._request[k]
            p = s['pending']
            measured = s['meter_kg']
            require(now in (1,2,3,4) and grant.fill == float(now == 2), 'Inconsistent dose output')
            if old in (1,3):
                line = recipe.lines[i-1]
                allowed = (line.released > 0 and line.phase != 'release' and not recipe.discharge[i]['open']
                           and seen[f'line[{i}].measuredReceiverMass'] >= GRANT_MIN_KG)
                expected = (2 if allowed else 3) if request else 1
                require(now == expected and p is None, 'Unexpected idle, denial or grant')
                if now == 2:
                    require(self.join and tick >= s['next_tick'] and s['pots'] < self.limit and
                            grant.open_tick == tick and grant.start_kg == measured,
                            'Unreserved or mistimed grant')
                    kind,slot = self._next(k)
                    require(measured+slot <= self.capacity, 'Grant exceeds remaining capacity')
                    if kind == 'pot':
                        s['pots'] += 1
                    s['reserved_kg'] = slot
                    s['next_tick'] = tick+self.spacing
                    s['pending'] = dict(kind=kind,number=s['pots'],batch=line.released,
                        open_tick=tick,begin_kg=measured,close_kg=CLOSE[kind],capacity_kg=slot,
                        close_tick=None,at_close_kg=None,end_tick=None,settling_tail_kg=0.,
                        idle_residual_kg=0.,collected_kg=0.)
            elif old == 2:
                # Existing doses keep their reservations when inlet permission changes.
                require(p is not None and now == (2 if request else 4), 'Grant must hold until close')
                if now == 4:
                    p.update(close_tick=tick,at_close_kg=measured,close_reason='trip' if self.trip else 'threshold')
            else:
                require(not request and p is not None and now in (1,4), 'Unexpected tail grant')
                if now == 1:
                    quantity = measured-p['begin_kg']
                    require(grant.last_open_tick == p['open_tick'] and grant.last_reported_kg == quantity and
                            tick-p['close_tick'] >= 5, 'Incorrect quiet receipt')
                    p.update(end_tick=tick,end_kg=measured,delivered_kg=quantity,quiet_readback_kg=grant.last_reported_kg)
                    s['completed'].append(p)
                    s.update(pending=None,reserved_kg=0.)
            require(grant.dones == len(s['completed']), 'Unpaired receipt')
            s.update(last_state=now,waiting=now==3)
        self._request = None
        self._observed = None

    def finish(self,tick,seen):
        """Account for the final interval. No fictitious close or grant."""
        self._measure(tick,seen)
        self.closed = True
        return self.report()

    def report(self):
        require(self._request is None,'Unfinished scan')
        available = self.closed and self.join is not None and not self.trip
        lanes = deepcopy(self.lanes)
        for k,s in lanes.items():
            pending = s['pending']
            terms = [s['idle_before_first_kg']]+[v['collected_kg'] for v in s['completed']]
            if pending:
                terms.append(pending['collected_kg'])
            s['residual_kg'] = s['meter_kg']-math.fsum(terms)
            s['remaining_pots'] = self.limit-s['pots']
            s['remaining_kg'] = self.capacity-s['meter_kg']
            s['pot_capacity_kg'] = self.pot_limit[k]
            available = available and not pending and abs(s['residual_kg']) <= self.eps
        return dict(join=deepcopy(self.join),trip=self.trip,failures=deepcopy(self.failures),
                    through_tick=self.tick,terminal_observed=self.closed,accounting_complete=bool(available),
                    receivers=lanes,physical_body=False,customer_release=False,formal_rank=None)
