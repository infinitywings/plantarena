"""Opt-in S1 V3 collector observer and gated dry witness for a coupled plant.

The plant takes K,C,K,C,wet,S in every 100 ms interval. Pass the completed
wet register image to observe_wet() once between the last C and S calls. The
image carries no package labels or evaluator state. Gates here produce only
the comparison image. The original runtime still owns all commands.
"""
from dataclasses import replace

from sim.materialflow import cell_plc, dry_plc, planned_stop, wet_plc
from sim.materialflow.dose_grant import DoseGrant
from sim.materialflow.filling import protect_feed


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _check_array(values, length, lower, upper):
    _require(isinstance(values, (list, tuple)) and len(values) == length and
             all(type(v) is int and lower <= v < upper for v in values), 'Invalid V3 register bank')


class _Startup:
    """Derive clearance from the sampled switches, counters and head scale.

    This observer starts with an idle head at the original wet join. In
    particular, no permissive can be inferred from a terminal frame alone.
    """
    def __init__(self):
        self.phase = self.age = self.failure = self.dwell = self.rinse = 0
        self.start = self.previous = self.held_kg = 0.
        self.draws = self.last_draw = self.doses = 0
        self.last_pump = False
        self.head = DoseGrant()

    def _meter_fault(self, total, cup, draw, low):
        phase = self.phase
        if max(cup, draw) > 350 or total < self.start - 1e-6:
            return 17
        if phase == 1 and (cup or draw or abs(total - self.start) > 1e-6):
            return 18
        if phase in (2, 3) and (draw or abs(cup - 1000 * (total - self.start)) > .51):
            return 19
        if phase in (4, 5, 7, 6):
            grams = self.held_kg * 1000
            pumped = min(2.5 * self.draws, grams - 20.)
            if phase != 6 and abs(total - self.start - self.held_kg) > 1e-6:
                return 20
            if abs(cup + draw - grams) > 1.01 or abs(draw - pumped) > .51 or abs(cup - (grams - pumped)) > .51:
                return 21
            if draw < self.last_draw or (not self.last_pump and draw != self.last_draw):
                return 22
            complete = self.draws * 2.5 + 1e-5 >= grams - 20.
            if low and (cup != 20 or not self.draws or not complete):
                return 23
            if not low and cup <= 20 and complete:
                return 24
        return 0

    def advance(self, written, total, production, held, occupied):
        mode, cup, draw, up, high, available, low, fault, quiet, _, clear = written[5:16]
        indexed, home = mode & 2, mode & 4
        free = clear and not occupied
        idle = self.head.state == 1
        move = blocked = 0
        dose = pump = allow = False
        if not self.failure:
            if home and indexed:
                self.failure = 2
            elif self.phase < 5 and not (up and free):
                self.failure = 3
            elif self.phase == 0:
                ready = home and low and not high and quiet and idle
                if held and ready:
                    blocked = 4
                elif not (ready and production):
                    self.failure = 4
                else:
                    self.start = self.previous = total
                    self.phase = 1
        if not self.failure:
            self.failure = self._meter_fault(total, cup, draw, low)
        if not self.failure:
            # Adjacent phases can execute on the very same PLC scan.
            if self.phase == 1:
                move = 1
                if self.age >= 100:
                    self.failure = 5
                elif self.age < 20:
                    blocked = 1
                elif not indexed:
                    blocked = 2
                elif high:
                    blocked = 3
                elif not (low and quiet and production and idle):
                    self.failure = 6
                else:
                    self.phase = 2
            if self.phase == 2:
                move = 1
                if (not indexed or high or not up or not free or not production or
                        total < self.previous - 1e-6 or total - self.start >= .30 or self.rinse >= 150):
                    self.failure = 7
                elif total - self.start >= .2495:
                    self.phase, self.dwell = 3, 0
                else:
                    dose = True
                    self.rinse += 1
                self.previous = total
            if self.phase == 3:
                move = 1
                if not indexed or high or low or total - self.start >= .30 or total < self.previous - 1e-6:
                    self.failure = 8
                elif self.dwell >= 60 and quiet and idle:
                    self.held_kg = total - self.start
                    self.phase, self.dwell, self.doses = 4, 0, 1
                elif self.dwell >= 100:
                    self.failure = 9
                else:
                    self.dwell += 1
                self.previous = total
            if self.phase == 4:
                move = 2
                if not quiet or not idle or low or high:
                    self.failure = 10
                elif self.dwell >= 30 and home:
                    self.phase, self.dwell = 5, 0
                elif self.dwell >= 60:
                    self.failure = 11
                else:
                    self.dwell += 1
            if self.phase in (5, 7):
                move = 2
                if not (home and up and free and quiet and idle) or high:
                    self.failure = 12
                elif held or fault or not available:
                    self.phase, self.dwell = 7, 0
                    blocked = 4 if held else 5 if fault else 6
                elif low:
                    if not self.draws:
                        self.failure = 13
                    else:
                        self.phase = 6
                elif self.draws >= 140:
                    self.failure = 14
                else:
                    self.phase = 5
                    pump = True
                    self.draws += 1
            if self.phase == 6:
                move = 2
                if not home or high or not low:
                    self.failure = 15
                else:
                    allow = True
            self.age = min(30000, self.age + 1)
        destination = int(self.phase in (2, 3))
        if self.failure:
            self.phase = 9
            move = 0
            dose = pump = allow = False
            destination = int((self.head.state in (2, 4) or not quiet) and indexed and not home and up and free)
        self.last_draw, self.last_pump = draw, pump
        return move, dose, pump, allow, blocked, destination

    def verify(self, written, qw, ql, values, held, feed, nozzle):
        # IL16 and IL18 describe line 2 receiver and head B totalizer.
        receiver, total = (wet_plc.dequantize(values[i]) for i in (16, 18))
        _require(qw[118] == 1 and qw[121] == int(held), 'Wet and dry planned stop disagree')
        # The original wet witness separately verifies recipe-line outputs.
        def released(i):
            return qw[i + 2] > 0 and qw[i] != 8 and qw[i + 5] == 0

        line_open = released(72)
        production = released(48) and line_open and receiver >= 1.99775
        move, dose, pump, allow, blocked, route = self.advance(
            written, total, production, held, feed or nozzle)
        tick = values[0]
        self.head(dose or (allow and feed), line_open, False, tick * .1, total, receiver, tick)
        if allow and self.head.state in (2, 4):
            route = 2
        expected = {15: self.phase, 27: move, 28: int(dose), 29: int(pump), 30: int(allow),
                    31: self.failure, 42: round(1000 * self.head.fill), 43: route,
                    44: self.doses, 45: blocked, 46: self.age, 47: written[14],
                    91: self.head.state, 93: self.head.dones}
        for index, value in expected.items():
            _require(qw[index] == value,
                     f'Wet tick {tick} QW{400 + index} observed {qw[index]}, expected {value}')
        _require(ql[17] == self.head.last_open_tick and ql[18] == cell_plc.out_fixed(self.head.last_reported_kg),
                 'B head metering differs from reconstructed grant')
        return allow


class CollectorDryTwin(dry_plc.DryTwin):
    """V3 S1 only. Keep all earlier DryTwin entry points and historical builds unchanged."""
    def __init__(self, m, layout, join_tick=29318):
        plan = m['plan']
        wet = plan['native_line']
        _require(type(join_tick) is int and join_tick > 0 and plan['clock_ticks_per_second'] == 600
                 and plan['control_period_s'] == .1, 'V3 needs a positive wet join and a 60-tick S period')
        _require(layout.inbound[24:27] == ['EXT_B', 'IN_B', 'FILL_B'] and
                 wet['lane_heads'] == {'A': [1, 'A'], 'B': [2, 'B']} and len(wet['lines']) == 2,
                 'V3 requires the S1 lane B and wet head allocation')
        super().__init__(m, layout)
        _require(self.pstop is not None, 'V3 requires a W5 plan')
        self.join_tick = join_tick
        self.wet_config = wet_plc.config(dict(n_lines=2, lines=wet['lines']))
        self.collector = _Startup()
        self.collector_clear = False
        self._next_s = 60
        self._pending = False
        self._invalid = False

    def _deny(self):
        self.collector_clear = False
        self.fill_cmd['B'] = dict(clamp_close=False, nozzle_lower=False, valve=0., departure=False)
        self.feed['B'] = 0.

    def observe_wet(self, tick, written, qw, ql):
        """Consume a full wet image once, before the S exchange at dry tick `tick`.

        A malformed or inconsistent image invalidates the witness until a fresh
        reconstruction. A genuine interlock is a valid observation with no B permit.
        """
        _require(not self._invalid, 'Latched V3 witness fault')
        self._invalid = True
        prior_feed = bool(self.feed['B'])
        prior_nozzle = bool(self.fill_cmd['B'] and self.fill_cmd['B']['nozzle_lower'])
        self._deny()
        _require(not self._pending and type(tick) is int and tick == self._next_s, 'Unexpected wet observation')
        _check_array(written, 108, 0, 65536)
        _check_array(qw, 122, 0, 65536)
        _check_array(ql, 21, -(1 << 63), 1 << 63)
        values = wet_plc._words(written[16:])
        wet_tick = self.join_tick + tick // 60 - 1
        seq = (wet_tick - 1) % 65535 + 1
        _require(values[0] == ql[0] == wet_tick and written[0] == written[14] == qw[0] == qw[47] == seq,
                 'Clock, acknowledgement or sensor echo mismatch')
        cfg = self.wet_config
        _require(list(written[1:5]) == [qw[5], qw[6], qw[7], qw[14]] == [2, 0, *cfg['steps']]
                 and values[1:3] == cfg['starts'] and qw[2] == 1 and not (qw[1] or qw[3]),
                 'Wrong or faulted wet program')
        _require(written[5] in (1, 3, 5, 7) and all(written[i] <= 1 for i in (8, 9, 10, 11, 12, 13, 15)),
                 'Invalid position or switch input')
        self.collector_clear = self.collector.verify(
            written, qw, ql, values, planned_stop.withholding(self.pstop), prior_feed, prior_nozzle)
        self._pending = True
        self._invalid = False
        return self.collector_clear

    def scan_s(self, tick, images, fill, weigh, pick_clear):
        if self._invalid or not self._pending or type(tick) is not int or tick != self._next_s or self.halted:
            self._invalid = True
            self._deny()
            raise ValueError('Missing fresh V3 wet observation or invalid S scan')
        self._invalid = True
        self._pending = False
        if self.collector_clear:
            result = super().scan_s(tick, images, fill, weigh, pick_clear)
        else:
            result = self._blocked_s(tick, images, fill, weigh, pick_clear)
        self._next_s += 60
        self._invalid = False
        return result

    def _blocked_s(self, tick, images, fill, weigh, pick_clear):
        # V3 does not call FB.Step without clearance. Preserve its item, counters
        # and timers. A, both cappers and both weighers still execute normally.
        images = dict(images)
        images['FILL_B'] = replace(images['FILL_B'], available=False)
        permits = {'EXT_B': False, 'IN_B': False, 'FILL_B': False}
        for lane in dry_plc.LANES:
            ci = self.cap_image[lane]
            cap = 'CAP_' + lane
            if self.cap_cmd[lane]:
                permits[cap] = self.cap_cmd[lane]['departure']
            available = bool(ci is not None and self.caps[lane].state == 'IDLE' and ci.head_up
                             and ci.body_stop_up and ci.pusher_up and ci.pusher_home and ci.fingers_in
                             and ci.source_ready)
            images[cap] = replace(images[cap], available=available)
            self.weigh_permit[lane] = self.weighs[lane].step(tick, weigh[lane])
            permits['WEIGH_' + lane] = self.weigh_permit[lane]
            pick = 'PICK_' + lane
            images[pick] = replace(images[pick], available=bool(pick_clear[lane]))
        cmd = self.fills['A'].step(tick, fill['A'])
        self.fill_cmd['A'] = cmd
        permits['FILL_A'] = cmd['departure']
        self.feed['A'] = protect_feed(cmd['valve'], fill['A'])
        planned_stop.gate_permits(self.pstop, permits, ['EXT_A', 'EXT_B'], self.layout.inbound)
        self.in_cmd = self.inbound.step(tick, images, permits)
        return self.in_cmd, self.fill_cmd, self.feed
