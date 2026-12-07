"""Partial result written by a run that stops on a fault (M1e-a process change B, 7 December 2026).

Declared in docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md section 2. The success path writes result.json; the fault path
writes failure.json as before and then result_partial.json, clearly marked incomplete. A fault never writes result.json.
"""
import json
from pathlib import Path

SCHEMA = 'plantarena.m1ea.partial_result.v1'
NAME = 'result_partial.json'
COMPLETE_NAME = 'result.json'


def evaluate_fields(fields, *, strict):
    """fields: {name: zero-argument callable}. strict (success path): evaluate in order and let an exception propagate.
    Not strict (fault path): evaluate each field on its own; a field that raises is left out and reported."""
    values, unavailable = {}, {}
    for name, fn in fields.items():
        if strict:
            values[name] = fn()
            continue
        try:
            values[name] = fn()
        except Exception as exc:  # noqa: BLE001 - every failure is recorded, never hidden
            unavailable[name] = repr(exc)
    return values, unavailable


def build_partial(result, values, unavailable, *, error, frame, tick, sim_s):
    """result: the dict the run carried (case, flags, failure_reason, ...); values: the computable result fields."""
    out = {**result, **values}
    out.pop('error', None)
    out.update(complete=False, partial_result_schema=SCHEMA,
               fault={'error': repr(error), 'type': type(error).__name__, 'frame': frame, 'tick': tick, 'sim_s': sim_s,
                      'failure_file': 'failure.json', 'traceback_file': 'failure_traceback.txt'},
               last_frame=frame, last_sim_s=sim_s, final_sim_s=sim_s,
               component_expectation_met=False, whole_testbed_qualified=False,
               unavailable_fields=dict(sorted(unavailable.items())))
    return out


def write_partial(folder, partial, name=NAME):
    folder = Path(folder)
    if name == COMPLETE_NAME or name != NAME:
        raise ValueError('A partial result is only ever written as ' + NAME)
    if (folder / COMPLETE_NAME).exists():
        raise ValueError('result.json exists; a run with a complete result has no partial result')
    if partial.get('complete') is not False or partial.get('partial_result_schema') != SCHEMA or 'fault' not in partial:
        raise ValueError('Partial result must carry complete false, the schema and the fault record')
    path = folder / NAME
    path.write_text(json.dumps(partial, indent=2, allow_nan=False, default=repr), encoding='utf-8')
    return path
