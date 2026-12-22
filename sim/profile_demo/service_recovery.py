"""Exposure-aware service and alarm measurements for paired simulated meters.

The inputs are metered volume in m3 for each one-second interval. The public
rule sees only its own instrument. Reference, demand, and recovery fields are
private judge inputs. The first interval of a clear dwell is a retrospective
label. Confirmation can only be issued at the end of the second interval.
"""
from fractions import Fraction
import math

from .study_fairness import check


def bins(arms, spec, end):
    taps = ('CUSTOMER', 'CUSTOMER2')[:spec['outlets']]
    check(type(end) is int and end >= 1820 and end % 10 == 0 and spec['split'] == 'equal'
          and len(taps) == spec['outlets'] and taps and set(arms) == {'reference','case'},
          'Expected paired equal-share meters')
    target = 10 * float(Fraction(spec['demand_lps']) / (1000*len(taps)))
    check(math.isfinite(target) and target > 0, 'Missing service demand')
    result = {}
    for role, streams in arms.items():
        check(set(streams) == set(taps) and all(
            len(xs) == end and all(type(v) in (float, int) and 0 <= v <= .005001 for v in xs)
            for xs in streams.values()), 'Missing, negative or invalid delivery meter')
        result[role] = {t: math.fsum(max(0., target-math.fsum(streams[tap][t:t+10]))
                                    for tap in taps) for t in range(60, end, 10)}
    return result


def classify(volumes, end):
    check(type(end) is int and end >= 1820 and end % 10 == 0, 'Incomplete observation window')
    ticks = range(60, end, 10)
    ref, case = (volumes[r] for r in ('reference', 'case'))
    check(all(t in ref and t in case and 0 <= ref[t] < math.inf and 0 <= case[t] < math.inf
              for t in ticks), 'Invalid or missing bin')
    baseline = [t for t in ticks if ref[t] >= .0001]
    impaired = {t for t in ticks if case[t] >= .0001}
    changed = [t for t in ticks if case[t]-ref[t] >= .0001]
    onset = changed[0] if changed else None

    def recovery(bad):
        if onset is None:
            return None, []
        clear = next((t for t in range(max(1800, onset), end-10, 10)
                      if t not in bad and t+10 not in bad), None)
        relapse = [] if clear is None else sorted(t for t in bad if t >= clear+20)
        return clear, relapse

    first, relapse = recovery(set(changed))
    restored, again = recovery(impaired)
    follow = 'not_observed'
    if first is not None and first + 300 <= end:
        follow = 'impaired' if any(t in impaired or t in baseline
                                    for t in range(first, first+300, 10)) else 'complete_clean'
    service_restored = (restored is not None and not again and not baseline)
    return dict(onset_s=onset, incremental_clear_s=first, absolute_clear_s=restored,
                confirmed_absolute_s=None if restored is None else restored+20,
                incremental_relapse_s=relapse, absolute_relapse_s=again,
                baseline_impaired_s=len(baseline)*10,
                first_baseline_impairment_s=baseline[0] if baseline else None,
                clearance_followup=follow, sustained_clear_with_healthy_reference=service_restored,
                qualifying_s=10*len(changed), case_last_shortage_l=1000*case[end-10],
                reference_last_shortage_l=1000*ref[end-10],
                extra_l=1000*(math.fsum(case[t] for t in ticks)-math.fsum(ref[t] for t in ticks)),
                excluded=[[t, t+10] for t in baseline], qualifying=changed)


def exposure(service, alarms, consistent):
    """Compare 300 jointly clear seconds. A missing window never scores as zero."""
    first = service['incremental_clear_s']
    reason = service['clearance_followup'] if consistent else 'measurement_disagreement'
    if reason != 'complete_clean':
        return dict(status=reason, alarm_s=None, above_two_percent=None)
    check(first is not None and first + 300 <= len(alarms), 'Incomplete alarm window')
    segment = alarms[first:first+300]
    check(all(type(x) is int and x in (0,1) for x in segment), 'Invalid alarm state')
    count = sum(segment)
    return dict(status=reason, alarm_s=count, above_two_percent=count > 6)
