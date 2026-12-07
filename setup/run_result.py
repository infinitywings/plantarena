"""Load a run's result.json, or its result_partial.json after a fault (M1e-a process change B, 7 December 2026).

Declared in docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md section 3. A complete run is read exactly as before. A partial
run is judged over the span before the fault: the criteria that need the run's end are reported apart
(endpoint_checks), criteria whose inputs are unavailable are not judged, and the verdict is always passed false.
"""
import json
from pathlib import Path

SCHEMA = 'plantarena.m1ea.partial_result.v1'
PARTIAL_NAME = 'result_partial.json'


class RunRefused(Exception):
    """Neither result file (or both): the reader reports no criteria."""


class FieldUnavailable(KeyError):
    """A partial result field the run could not compute."""


class PartialResult(dict):
    """A partial result: reading a field listed under unavailable_fields raises FieldUnavailable."""

    def __init__(self, data):
        super().__init__(data)
        self.unavailable = set(data.get('unavailable_fields') or {})

    def __getitem__(self, key):
        if key in self.unavailable:
            raise FieldUnavailable(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        if key in self.unavailable:
            raise FieldUnavailable(key)
        return super().get(key, default)


def failure_reason(folder):
    failure = Path(folder) / 'failure.json'
    return ('; failure.json error ' + repr(json.loads(failure.read_text()).get('error'))) if failure.exists() else ''


def load_run_result(folder):
    """Return (result, partial). partial is None for a complete run, else the partial's span record."""
    folder = Path(folder)
    full, part = folder / 'result.json', folder / PARTIAL_NAME
    if full.exists() and part.exists():
        raise RunRefused('both result.json and result_partial.json exist')
    if full.exists():
        return json.loads(full.read_text()), None
    if part.exists():
        r = json.loads(part.read_text())
        if r.get('complete') is not False or r.get('partial_result_schema') != SCHEMA or not isinstance(r.get('fault'), dict):
            raise RunRefused('result_partial.json without complete false, the schema or the fault record')
        span = {'fault': r['fault'], 'last_frame': r.get('last_frame'), 'last_sim_s': r.get('last_sim_s'),
                'unavailable_fields': r.get('unavailable_fields') or {}, 'reconstructed': 'reconstruction' in r}
        return PartialResult(r), span
    raise RunRefused('incomplete run: no result.json and no result_partial.json' + failure_reason(folder))


def refused(exc, **extra):
    return {'passed': False, 'complete': False, 'reason': str(exc), 'whole_testbed_qualified': False, **extra}


def judge(fn):
    """True/False, or None when the criterion reaches an unavailable field (not judged)."""
    try:
        return bool(fn())
    except FieldUnavailable:
        return None


def both(previous, fn):
    """Three-valued conjunction for accumulated criteria: False wins, then not judged."""
    if previous is False:
        return False
    value = judge(fn)
    if value is False:
        return False
    return None if previous is None or value is None else True


def stream_end_ok(frame, result, dt, partial):
    """Complete run: the stream ends at final_sim_s. Partial: at the fault frame F or F-1."""
    end = round(result['final_sim_s'] / dt)
    return frame == end if partial is None else frame in (end - 1, end)


def nested_verdict(report):
    """A nested reader's verdict for its parent's criterion: complete runs use passed; partials their span verdict."""
    if report.get('complete') is not False:
        return report['passed']
    if report.get('span_checks_passed') is False:
        return False
    return None if report.get('not_judged') else bool(report.get('span_checks_passed'))


def finish(report, partial, endpoint=()):
    """Complete run: unchanged. Partial: split endpoint criteria out, list unjudged criteria, passed false."""
    if partial is None:
        return report
    checks = report.get('checks', {})
    endpoint_checks = {k: checks.pop(k) for k in list(endpoint) if k in checks}
    not_judged = sorted(k for k, v in checks.items() if v is None)
    span = [v for v in checks.values() if v is not None]
    report.update(passed=False, complete=False, fault=partial['fault'], judged_span_s=[0., partial['last_sim_s']],
                  checks=checks, endpoint_checks=endpoint_checks, not_judged=not_judged,
                  span_checks_passed=all(span), overall='FAIL')
    if partial.get('unavailable_fields'):
        report['unavailable_fields'] = sorted(partial['unavailable_fields'])
    if partial.get('reconstructed'):
        report['reconstructed_partial'] = True
    return report
