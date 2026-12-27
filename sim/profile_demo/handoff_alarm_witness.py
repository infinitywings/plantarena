"""Offline comparison of one-second alarm releases with a 60 Hz handoff calendar."""

HZ = 60
FOLLOW = 30


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _intervals(arm, end):
    spans = arm['intervals']
    _require(isinstance(spans, list), 'Missing calendar intervals')
    prev = -1
    for span in spans:
        _require(isinstance(span, list) and len(span) == 2 and all(type(t) is int for t in span)
                 and prev < span[0] < span[1] <= end, 'Expected ordered maximal debt intervals')
        prev = span[1]
    return spans


def audit(bits, start_tick, export_tick, calendar):
    """Read scored seconds from t=1. Debt is time in backlog regardless of depth.

    Momentary one-second lows merge alarm starts but remain physically silent.
    Each scored release at t applies on [60*t,60*(t+1)). The initialization
    byte at zero provides no scored alarm. All bounds use half-open intervals.
    """
    _require(type(bits) is bytes and len(bits) >= 2 and max(bits) <= 1, 'Expected paired-clock binary tape')
    end = HZ * len(bits)
    _require(type(export_tick) is int and 0 < export_tick < end and
             (start_tick is None or type(start_tick) is int and 0 <= start_tick < export_tick),
             'Invalid hold or export time')
    try:
        _require(type(calendar['end_tick']) is int and calendar['end_tick'] == end and
                 type(calendar['hz']) is int and calendar['hz'] == HZ and
                 type(calendar['hold_begin_tick']) is type(start_tick) and
                 calendar['hold_begin_tick'] == start_tick, 'Different native timeline')
        if start_tick is not None:
            stop = calendar['hold_end_tick']
            _require(type(stop) is int and start_tick < stop <= export_tick, 'Hold past export')
        case = _intervals(calendar['case'], end)
        normal = _intervals(calendar['reference'], end)
        state = calendar['catch_up']['status']
        clear = calendar['catch_up']['first_sustained_clear_tick']
    except (KeyError, TypeError) as exc:
        raise ValueError('Incomplete handoff calendar') from exc
    _require(state in ('observed_with_followup', 'no_hold', 'no_deficit', 'right_censored')
             and (state == 'no_hold') == (start_tick is None), 'Unexpected catch-up status')
    active = {s for s in range(1, len(bits)) if bits[s]}
    strict = None
    if start_tick is not None:
        strict = min((t*HZ for t in active if t-1 not in active and t-2 not in active
                      and start_tick <= t*HZ < export_tick), default=None)
    debt = sum(b-a for a,b in case)
    silent = sum(min(b, (s+1)*HZ)-max(a, s*HZ)
                 for a,b in case for s in range(a//HZ, (b-1)//HZ+1) if s not in active)
    result = dict(strict_start_tick=strict, silent_ticks=silent, debt_ticks=debt,
                  follow_alarm_s=None, follow_start_s=None, follow_status=state)
    if state != 'observed_with_followup':
        _require(clear is None, 'Unexpected clearance for missing follow-up')
        return result
    _require(type(clear) is int and export_tick <= clear < end, 'Invalid clearance tick')
    begin = (clear+HZ-1)//HZ
    until = begin+FOLLOW
    if until > len(bits):
        return dict(result, follow_status='insufficient_time')
    if any(a < until*HZ and b > begin*HZ for a,b in normal+case):
        return dict(result, follow_status='impaired')
    return dict(result, follow_alarm_s=sum(bits[begin:until]), follow_start_s=begin,
                follow_status='complete_clean')
