"""Independent continuous storage reference for the elevated delivery family.

V is SI water volume. At each stage the pump, resistance network and taps
equilibrate algebraically at H=6+V/A, then dV/dt=Qpump-N*Qtap. No native
time series, package bindings, scores or calibration data are used.

Model conventions, from the versioned hydraulic definitions:
* configs/design/elevated_delivery_v1.json specifies the topology, 120
  roughness coefficient, geometric bounds and 360..1800 s pump interruption.
* The 0/4/9 L/s, 11.3/9.4/3 m curve and 8 m square-root pressure law
  are the gravity graph settings. OWA EPANET v2.3 src/validate.c:236-264
  interprets the three points with shutoff as a power curve.
* src/hydcoeffs.c:132, src/input1.c:302,598 and src/types.h:75,83
  specify the US customary Hazen-Williams and minor-loss coefficients.
  They are converted once into resistance factors for Q in SI units.
  These coefficients define the common model, not an implementation of
  the native discrete hydraulic or pressure convergence algorithm.

Storage integrates physical m3/s directly. EPANET's 28.317 L/s per cfs
and its independent 0.3048**3 m3/ft3 tank conversion (input1.c:486,
hydraul.c:1077) differ slightly. No correction is fitted to native traces.
Pump work uses 9810 N/m3 and 75 percent efficiency. The native motor
report instead uses the horsepower conversion, so work is not a byte
identity target. Pressure-demand saturation has a slope change. Do not
assume fourth-order convergence across such a crossing.
The model has no finite pipe transport, water hammer, leakage, treatment
chemistry, or actuator dynamics. It is a cross-check of model equations,
not evidence of field validity or an organizer's adjudication.
"""
from __future__ import annotations

from fractions import Fraction
import math
import re

END = 3600
FT_M = .3048
CFS_M3_S = .028317
ROUGHNESS = 120.
HW = 1.852
SHUTOFF_M = 11.3
PUMP_EXPONENT = math.log((11.3-3.)/(11.3-9.4))/math.log(9./4.)
PUMP_FACTOR = (11.3-9.4)/.004**PUMP_EXPONENT
P_REQUIRED = 8.
BASE_M = 6.
DEPTH_M = 4.
WEIGHT = 9810.  # N/m3
EFFICIENCY = .75


def _resistance(length_m, diameter_m, k=0.):
    """Head loss [m] = a * Q**1.852 + b * Q**2 for Q >= 0 [m3/s]."""
    d_ft = diameter_m / FT_M
    a = 4.727*length_m / ((ROUGHNESS*CFS_M3_S)**HW * d_ft**4.871)
    b = .02517*k*FT_M / (CFS_M3_S**2*d_ft**4)
    return a, b


FILTER, MINOR = _resistance(15., .12, 3.)
BRANCH, _ = _resistance(12., .12)
TRUNK, _ = _resistance(45., .09)


def _spec(spec):
    if type(spec) is not dict or set(spec) != {'layout', 'outlets', 'demand_lps', 'capacity_m3', 'split'}:
        raise ValueError('Expected an elevated-service specification')
    n, capacity, rate = spec['outlets'], spec['capacity_m3'], spec['demand_lps']
    if type(n) is not int or n not in (1, 2) or spec['split'] != 'equal' or not (
            spec['layout'] == 'direct' or (n == 2 and spec['layout'] == 'trunk')):
        raise ValueError('Unsupported layout or service split')
    if type(capacity) is not float or not 10. <= capacity <= 16.:
        raise ValueError('Invalid tank capacity')
    if not (type(rate) is str and len(rate) <= 8 and re.fullmatch(r'[0-9]+(?:\.[0-9]{0,6})?', rate)
            and Fraction(15, 4) <= Fraction(rate) <= 5):
        raise ValueError('Invalid requested demand')
    return n, capacity, float(Fraction(rate)/(1000*n))


def _pump_head(q):
    return SHUTOFF_M - PUMP_FACTOR*q**PUMP_EXPONENT


def _flow(head, upper, hw, quadratic, pump=0.):
    """Unique positive root of a monotone series-loss relation.

    Each term is convex in nonnegative Q. Starting at a no-loss upper
    bound allows Newton to approach the physical root from above. The
    bracket also handles roundoff at the bound. Residual is in metres.
    """
    if head <= 0.:
        return 0.
    q, low, high = upper, 0., upper
    for _ in range(40):
        pipe = hw*q**HW
        square = quadratic*q*q
        curve = pump*q**PUMP_EXPONENT if pump else 0.
        error = pipe+square+curve-head
        if abs(error) <= 2e-13:
            return q
        if error > 0.:
            high = q
        else:
            low = q
        new = q-error*q/(HW*pipe + 2*square + PUMP_EXPONENT*curve)
        q = new if low < new < high else (low+high)/2
    raise ArithmeticError('Unresolved monotone hydraulic balance')


def _feed(head):
    gap = SHUTOFF_M-head
    if gap <= 0.:
        return 0.
    upper = (gap/PUMP_FACTOR)**(1/PUMP_EXPONENT)
    return _flow(gap, upper, FILTER, MINOR, PUMP_FACTOR)


def _tap(head, request, loss):
    """Per-tap supply. Pressure head equals 8*(q/request)^2 below saturation."""
    if head >= P_REQUIRED + loss*request**HW:
        return request
    return _flow(head, request, loss, P_REQUIRED/(request*request))


def solve(spec: dict, standby: bool, step_s=1.) -> dict:
    """Return one-hour endpoints, interval-mean and left-endpoint flows.

    step_s must divide one second. Common pump commands are piecewise
    constant. Even the fourth RK stage uses the command of the current
    interval. The following instant observes the new command at transitions.
    Each tap has independent output arrays and equal requested demand.
    """
    n, capacity, request = _spec(spec)
    if type(standby) is not bool:
        raise ValueError('Expected a boolean standby selection')
    if (type(step_s) not in (int, float) or not 0. < step_s <= 1.
            or not math.isfinite(1./step_s) or not (1./step_s).is_integer()):
        raise ValueError('Step must divide a second into whole substeps')
    substeps = int(1./step_s)
    dt = 1./substeps
    area = capacity/DEPTH_M
    names = ('CUSTOMER', 'CUSTOMER2')[:n]
    # The common resistance sees n*q, while each branch sees q.
    common = TRUNK if spec['layout'] == 'trunk' else 0.
    tap_loss = BRANCH + common*n**HW
    storage = [.75*capacity]
    volume = storage[0]
    feed_start, tap_start, feed_mean, tap_mean = [], [], [], []
    pump_work, losses, service_work = [], [], []
    min_level = max_level = volume/area
    min_pressure, max_pressure = math.inf, -math.inf
    max_pump_error = max_pda_error = max_step_error = 0.
    first_outside = None
    off = 0

    def stage(v):
        nonlocal min_level, max_level, min_pressure, max_pressure, max_pump_error, max_pda_error
        level = v/area
        min_level = min(min_level, level)
        max_level = max(max_level, level)
        if not 0. <= level <= DEPTH_M:
            raise ArithmeticError('Tank boundary reached outside the interior ODE')
        head = BASE_M+level
        feed = _feed(head) if enabled else 0.
        tap = _tap(head, request, tap_loss)
        supply_head = _pump_head(feed) if enabled else 0.
        upstream = FILTER*feed**HW + MINOR*feed**2
        downstream = BRANCH*tap**HW + common*(n*tap)**HW
        pressure = head-downstream
        min_pressure = min(min_pressure, pressure)
        max_pressure = max(max_pressure, pressure)
        if enabled:
            max_pump_error = max(max_pump_error, abs(supply_head-head-upstream))
        expected = request*math.sqrt(max(0., min(1., pressure/P_REQUIRED)))
        max_pda_error = max(max_pda_error, abs(tap-expected))
        out = n*tap
        return (feed-out, feed, tap, supply_head*feed, upstream*feed+downstream*out, pressure*out)

    for tick in range(END):
        enabled = not (standby and 360 <= tick < 1800)
        off += int(not enabled)
        totals = [0.]*5
        for j in range(substeps):
            a = stage(volume)
            if j == 0:
                feed_start.append(a[1])
                tap_start.append(a[2])
            b = stage(volume + dt*a[0]/2)
            c = stage(volume + dt*b[0]/2)
            d = stage(volume + dt*c[0])
            for k in range(1, 6):
                totals[k-1] += (dt/6)*(a[k]+2*(b[k]+c[k])+d[k])
            volume += (dt/6)*(a[0]+2*(b[0]+c[0])+d[0])
            if first_outside is None and not .15 <= volume/area <= 3.90:
                first_outside = tick+(j+1)/substeps
        storage.append(volume)
        feed_mean.append(totals[0])
        tap_mean.append(totals[1])
        pump_work.append(WEIGHT*totals[2])
        losses.append(WEIGHT*totals[3])
        service_work.append(WEIGHT*totals[4])
        max_step_error = max(max_step_error, abs(storage[-1]-storage[-2]-totals[0]+n*totals[1]))

    if not 0. <= volume <= capacity:
        raise ArithmeticError('Terminal tank volume outside the interior ODE')
    min_level = min(min_level, volume/area)
    max_level = max(max_level, volume/area)
    delta = volume-storage[0]
    energy_change = WEIGHT*delta*(BASE_M+(volume+storage[0])/(2*area))
    supplied, drawn = math.fsum(feed_mean), n*math.fsum(tap_mean)
    source_J, loss_J, service_J = map(math.fsum, (pump_work, losses, service_work))
    metrics = dict(step_s=dt, substeps_per_s=substeps, pumped_seconds=END-off,
                   level_limits_m=[min_level, max_level], pressure_limits_m=[min_pressure, max_pressure],
                   first_level_outside_s=first_outside, level_screen_passed=first_outside is None,
                   supply_m3=supplied, delivered_m3=drawn, storage_change_m3=delta,
                   peak_step_m3=max_step_error, global_residual_m3=supplied-drawn-delta,
                   pump_head_residual_m=max_pump_error, pda_residual_m3_s=max_pda_error,
                   hydraulic_kWh=source_J/3_600_000., electric_kWh=source_J/(EFFICIENCY*3_600_000.),
                   dissipation_J=loss_J, service_J=service_J, storage_change_J=energy_change,
                   energy_residual_J=source_J-loss_J-service_J-energy_change)
    return dict(storage_m3=storage, delivery_m3_s={name: tap_mean.copy() for name in names},
                instant_m3_s={name: tap_start.copy() for name in names},
                pump_m3_s=feed_mean, instant_pump_m3_s=feed_start, metrics=metrics)
