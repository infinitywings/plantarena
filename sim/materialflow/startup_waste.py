"""S1 B startup cup to an independent waste receiver. Development model only.

Use the 10 Hz wet clock. A left-edge switch image is the sole PLC input. The
caller must hold the parked pose throughout extraction and reject an intervening
loss of docking before committing a right-edge rigid-body mass update. The model
cannot move the carriage. Its flow interlock uses measured presence independently
of the drain command. Receipts and tracer/enthalpy inventories are observer-only.

The assumed fitting is a normally closed docking connection to a cup pickup.
At the dock a fixed self-priming positive-displacement pump draws homogeneous
fluid. An anti-siphon valve traps the line contents on stop or receiver exchange.
At 1000 kg/m³, a 6 mm bore times 354 mm holds about 10 g. A 25 g/s setting
gives 0.88 m/s, 0.4 s dry-line fill and about 9.43 s pumping for the recorded
255.742 g batch. The 20 g low switch leaves about 2.1 mm over an 88 x 108 mm
flat floor. The 450 g cutoff leaves 50 g below the receiver's 500 g capacity.
These are sizing assumptions, not calibrated hardware. There is no CIP path.

All transfers carry [kg, marker kg, J] on the incoming process enthalpy datum.
The line starts dry. One isolated cup per instance means its contents have
constant composition. Assume adiabatic transfer, negligible pump work on fluid,
no line drainage, air accounting, actuator dynamics, splash or thermal loss.
Switches and totalizers are ideal. Flow is a metered interval mean. A terminal
fraction of a stroke stops at the hard cutoff, not at the following PLC scan.
"""
from __future__ import annotations

import math
from fractions import Fraction


SCAN_HZ = 10
CUP_CAPACITY_KG = .350
HEEL_KG = .020
FLOW_KG_S = .025
LINE_KG = .010
HIGH_KG = .450
RECEIVER_CAPACITY_KG = .500
SERVICE_TICKS = 50
PARK_M = (3.15, -1.02, .92)
ZERO = (0., 0., 0.)
CUP = '/World/Catch_B'
LINE = 'B-STARTUP-SUCTION'
BALANCE_TOL = (1e-12, 1e-12, 1e-6)

# Exact stroke volumes avoid a spurious extra scan for an integer number
# of strokes when the same pump is integrated at a finer subdivision.
_LOW = Fraction(str(HEEL_KG))
_HIGH = Fraction(str(HIGH_KG))
_PRIMED = Fraction(str(LINE_KG))


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _vector(x):
    _require(isinstance(x, (list, tuple)) and len(x) == 3 and
             all(type(a) in (int, float) and math.isfinite(a) for a in x), 'Expected three finite numbers')
    return tuple(float(a) for a in x)


def _stock(x, capacity):
    mass, marker, energy = _vector(x)
    _require(0 <= marker <= mass <= capacity and energy >= 0 and (mass > 0 or energy == 0),
             'Invalid liquid inventory or capacity')
    return mass, marker, energy


def _add(*parts):
    return tuple(math.fsum(values) for values in zip(*parts, strict=True))


def _sub(left, right):
    return tuple(a-b for a, b in zip(left, right, strict=True))


def parked(p, v):
    """S1 prime carriage position and speed switches in world coordinates."""
    return math.dist(_vector(p), PARK_M) <= .002 and math.hypot(*_vector(v)) <= .005


class WasteBoundary:
    """One startup dose, a fixed dry line and one removable vessel at a time.

    A receiver exchange requires five parked, pump-off seconds at high level.
    This is a modelled external service time. Exchange at the next left edge
    transfers the whole sealed vessel to named external custody and fits an
    identified empty replacement. The inlet and line remain in place.
    """

    def __init__(self, content, tick, *, receiver=ZERO, substeps=1):
        _require(type(tick) is int and tick >= 0, 'Invalid starting tick')
        _require(type(substeps) is int and 1 <= substeps <= 120, 'Invalid substeps')
        self.start_tick = self.tick = tick
        self.substeps = substeps
        self._cup = self._initial_cup = _stock(content, CUP_CAPACITY_KG)
        self._line = ZERO
        self._receiver = self._initial_receiver = _stock(receiver, RECEIVER_CAPACITY_KG)
        self._stroke = Fraction(str(FLOW_KG_S))/(SCAN_HZ*substeps)
        self._masses = tuple(Fraction(str(x[0])) for x in (self._cup, self._line, self._receiver))
        self._prefill = self._masses[2]
        self._receiver_id = 'WASTE-B-001'
        self._exported = ZERO
        self._exchanges = []
        self._service = 0
        self._peak = ZERO
        self._flow_ticks = 0
        self._refused = 0
        self._total = _add(self._cup, self._receiver)

    @property
    def cup(self):
        return self._cup

    @property
    def line(self):
        return self._line

    @property
    def receiver(self):
        return self._receiver

    @property
    def receiver_id(self):
        return self._receiver_id

    def switches(self, *, parked, pump_failed=False):
        """The complete public image. No branch reads composition or process truth."""
        _require(type(parked) is bool and type(pump_failed) is bool, 'Boolean switches required')
        high = self._receiver[0] >= HIGH_KG
        return dict(parked=parked, high=high, available=not high,
                    low=self._cup[0] <= HEEL_KG, fault=pump_failed)

    def _portion(self, kg):
        if not kg:
            return ZERO
        mass, marker, energy = self._initial_cup
        return kg, kg*(marker/mass), (kg/mass)*energy

    def _balance(self, cup, line, receiver, exported):
        residual = _sub(_add(cup, line, receiver, exported), self._total)
        _require(all(abs(x) <= limit for x, limit in zip(residual, BALANCE_TOL)), 'Waste inventory mismatch')
        self._peak = tuple(max(abs(x), peak) for x, peak in zip(residual, self._peak))
        return residual

    def step(self, tick, drain, *, parked, pump_failed=False):
        """Commit [tick, tick+1). The pump and outlet meters have different totals."""
        _require(type(tick) is int and tick == self.tick, 'Missing, duplicate or stale wet tick')
        _require(type(drain) is bool, 'Boolean drain required')
        s = self.switches(parked=parked, pump_failed=pump_failed)
        reason = None
        if drain:
            if not parked:
                reason = 'unparked'
            elif pump_failed:
                reason = 'pump_failed'
            elif s['high']:
                reason = 'receiver_high'
            elif s['low']:
                reason = 'cup_low'
        cup, line, tank = self._cup, self._line, self._receiver
        left, filled, level = self._masses
        if drain and reason is None:
            # Each substep is a finite-volume transfer. Receiver headroom and
            # unfilled line space bound suction even under a stuck-on command.
            for _ in range(self.substeps):
                if left <= _LOW or level >= _HIGH:
                    break
                room = _PRIMED-filled
                draw = min(self._stroke, left-_LOW, room+_HIGH-level)
                left -= draw
                filled += min(room, draw)
                level += max(0, draw-room)
            cup = _stock(self._portion(float(left)), CUP_CAPACITY_KG)
            line = _stock(self._portion(float(filled)), LINE_KG)
            _, tracer, enthalpy = _add(self._initial_receiver, self._portion(float(level-self._prefill)))
            # The rounded sum of two saturated marker stocks can exceed the
            # rounded receiving mass by one ulp. Never create supersaturation.
            _require(tracer <= math.nextafter(float(level), math.inf), 'Marker overflow')
            tank = _stock((float(level), min(float(level), tracer), enthalpy), RECEIVER_CAPACITY_KG)
        residual = self._balance(cup, line, tank, self._exported)
        delta, received = _sub(self._cup, cup), _sub(tank, self._receiver)
        _require(min(*delta, *received) >= 0, 'Unexpected backflow')
        self._cup, self._line, self._receiver = cup, line, tank
        self._masses = left, filled, level
        self._service = self._service+1 if s['high'] and parked and not drain else 0
        self._flow_ticks += int(delta[0] > 0)
        self._refused += int(reason is not None)
        self.tick += 1
        return dict(event='waste_interval', tick=tick, end_tick=self.tick, drain=drain,
                    switches=s, blocked=reason, source=CUP, via=LINE, receiver_id=self._receiver_id,
                    delta=list(delta), received=list(received), flow_kg_s=delta[0]*SCAN_HZ,
                    outlet_flow_kg_s=received[0]*SCAN_HZ, cup=list(cup), line=list(line),
                    receiver=list(tank), residual=list(residual))

    def exchange(self, tick, *, parked, drain, receiver_id, recipient_id):
        """Exchange sealed receiver on a stopped boundary. No implicit reset or clock advance."""
        _require(type(tick) is int and tick == self.tick, 'Exchange must be on current edge')
        _require(parked is True and drain is False and self._service >= SERVICE_TICKS, 'Unsafe service')
        seen = {CUP, LINE, self._receiver_id, *(r['sealed_receiver_id'] for r in self._exchanges)}
        _require(all(type(x) is str and x.isascii() and x.isprintable() and x.strip() == x
                     and 0 < len(x) <= 80 and x not in seen for x in (receiver_id, recipient_id))
                 and receiver_id != recipient_id, 'Ambiguous receiver or recipient identity')
        event = dict(event='sealed_receiver_exchange', tick=tick, service_since=tick-self._service,
                     sealed_receiver_id=self._receiver_id, recipient_id=recipient_id,
                     stock=self._receiver, replacement_id=receiver_id)
        exported = _add(self._exported, self._receiver)
        self._balance(self._cup, self._line, ZERO, exported)
        self._exchanges.append(event)
        self._exported = exported
        self._receiver_id = receiver_id
        self._receiver = self._initial_receiver = ZERO
        self._prefill = Fraction(0)
        self._masses = self._masses[0], self._masses[1], self._prefill
        self._service = 0
        return dict(event, stock=list(event['stock']))

    def summary(self):
        residual = self._balance(self._cup, self._line, self._receiver, self._exported)
        return dict(version='s1.startup_waste.v1', start_tick=self.start_tick, end_tick=self.tick,
                    hz=SCAN_HZ, substeps=self.substeps, units=['kg', 'marker_kg', 'J'],
                    source=CUP, via=LINE, initial_total=list(self._total), initial_cup=list(self._initial_cup),
                    cup=list(self._cup), line=list(self._line), receiver_id=self._receiver_id,
                    receiver=list(self._receiver), exported=list(self._exported),
                    exchanges=[dict(x, stock=list(x['stock'])) for x in self._exchanges],
                    residual=list(residual), max_abs_residual=list(self._peak), flow_ticks=self._flow_ticks,
                    blocked_ticks=self._refused, whole_testbed_qualified=False, customer_release=False)
