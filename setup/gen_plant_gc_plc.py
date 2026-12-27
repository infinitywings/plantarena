"""Generate plc/plant_gc/PlantControl.st (gate C): the plant program for the dual-line coupled cycle.

Declared in docs/PLAN_NEXT_STEPS_20261109_EN.md, gate C design:
- the C1 base for a gate-C manifest (setup/gen_plant_plc.py dry_text/wet_parts unchanged): the dry part generated as R4's
  for that manifest (order_count 4), the wet part plan P for two lines with C1's external-dosing patches;
- the C2 DoseGrant block (setup/gen_plant_c2_plc.DOSE_FB, unchanged), applied per mapped head:
  W_GA1: lane A's request FA.CFeed, line 1 (receiver W_X[6], head-1A totaliser W_X[7]) -> head 1A (Q10, S1A, T1A/W1A);
  W_GB2: lane B's request FB.CFeed, line 2 (receiver W_X[14], head-2B totaliser W_X[16]) -> head 2B (R11, S2B, T2B/W2B);
  one head per line, so OtherDosing is FALSE; heads 1B and 2A keep the disabled sequencers' value 0.
- W3b release hold (docs/scenarios/S1_W3B_PER_BATCH_JOIN_20261204_EN.md), opt-in: only when the manifest's plan declares
  native_line.release_hold (with join_rule first_batch and these lane heads; sim/materialflow/release_hold.check_native_line)
  is the C1 base generated with the mode literal TRUE and W_RHold1/2 := FALSE replaced by the hold condition: a line's
  later batch waits at cool -> release until no discharge is open, its mapped grant block is neither dosing (2) nor
  settling (4) and its receiver is below 0.74775 + 1.0 + 0.25 kg (grant states of the previous scan). Without the key the
  program is generated with the constant FALSE.
- S1 W5 planned stop (docs/scenarios/S1_W5_PLANNED_STOP_20261204_EN.md), opt-in by the plan's planned_stop key: the C1 base
  generated with the planned-stop mode TRUE; a line counts as held only when its mapped grant block is quiet (HEAD_QUIET,
  this scan's grant states: neither dosing, settling, nor a request its receiver could grant).
The generator refuses to write if any anchor is missing or repeated.

Usage: python setup/gen_plant_gc_plc.py --manifest <a dual run's manifest.json>
As for R4/C1/C2, the constants come from a run manifest written by the driver with the gate-C arguments (its plan carries
the driver's scope text, which the run's DryPLCLoop hashes). --plan/--order-count (R4's manifest with the plan file
swapped in) is kept only for development; its plan hash lacks the driver's scope and is refused by the run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'setup'))
import gen_plant_plc as c1  # noqa: E402
from gen_plant_c2_plc import DOSE_FB, RECEIVER_LOW_KG  # noqa: E402
from sim.materialflow import planned_stop as ps  # noqa: E402
from sim.materialflow import release_hold as rh  # noqa: E402

OUTPUT = ROOT / 'plc/plant_gc/PlantControl.st'
CONSTANTS = ROOT / 'plc/plant_gc/plan_constants.json'
CALLS = '''
    (* Gate C dose coupling: lane A from line 1 head A, lane B from line 2 head B; one head per line. *)
    W_LineOpen1 := W_L1.Released > 0 AND W_L1.Phase <> 8 AND NOT W_L1.DOpen;
    W_LineOpen2 := W_L2.Released > 0 AND W_L2.Phase <> 8 AND NOT W_L2.DOpen;
    W_GA1(Request := FA.CFeed, LineOpen := W_LineOpen1, OtherDosing := FALSE, Now := W_Now, Total := W_X[7], ReceiverKg := W_X[6], Tick := W_SimTick);
    W_GB2(Request := FB.CFeed, LineOpen := W_LineOpen2, OtherDosing := FALSE, Now := W_Now, Total := W_X[16], ReceiverKg := W_X[14], Tick := W_SimTick);
'''
HEAD_QUIET = ('W_GA1.State <> 2 AND W_GA1.State <> 4 AND (W_GA1.State <> 3 OR W_X[6] < 0.74775 + 1.0 + 0.25)',
              'W_GB2.State <> 2 AND W_GB2.State <> 4 AND (W_GB2.State <> 3 OR W_X[14] < 0.74775 + 1.0 + 0.25)')
RELEASE_HOLD = '''    (* W3b release hold: a line's later batch waits at cool -> release until its receiver has drained to the declared
       heel; the grant states are those of the previous scan (the grant blocks are called after the recipe scans). *)
    W_RDrained1 := NOT W_L1.DOpen AND W_GA1.State <> 2 AND W_GA1.State <> 4 AND W_X[6] < 0.74775 + 1.0 + 0.25;
    W_RDrained2 := NOT W_L2.DOpen AND W_GB2.State <> 2 AND W_GB2.State <> 4 AND W_X[14] < 0.74775 + 1.0 + 0.25;
    W_RHold1 := W_L1.Released > 0 AND NOT W_RDrained1;
    W_RHold2 := W_L2.Released > 0 AND NOT W_RDrained2;
'''


def patch(text, release_hold=False):
    def one(old, new):
        nonlocal text
        if text.count(old) != 1:
            raise ValueError('Gate C anchor missing or repeated: ' + old.strip()[:90])
        text = text.replace(old, new)
    one('PROGRAM PlantControl\nVAR\n', DOSE_FB + 'PROGRAM PlantControl\nVAR\n  W_GA1, W_GB2 : DoseGrant;\n  W_LineOpen1, W_LineOpen2 : BOOL;\n'
        + ('  W_RDrained1, W_RDrained2 : BOOL;\n' if release_hold else ''))
    if release_hold:
        one(c1.RELEASE_HOLD_OFF, RELEASE_HOLD)
    one('\n    END_IF;\n\n    W_Drained1 :=', '\n    END_IF;\n' + CALLS + '\n    W_Drained1 :=')
    one('W_A1.Fill := 0.0; W_B1.Fill := 0.0;', 'W_A1.Fill := 0.0; W_B1.Fill := 0.0; W_GA1.Fill := 0.0; W_GB2.Fill := 0.0;')
    one('W_Q10 := LREAL_TO_UINT(W_A1.Fill * 1000.0);', 'W_Q10 := LREAL_TO_UINT(W_GA1.Fill * 1000.0);')
    one('W_R11 := LREAL_TO_UINT(W_B2.Fill * 1000.0);', 'W_R11 := LREAL_TO_UINT(W_GB2.Fill * 1000.0);')
    one('W_S1AState := INT_TO_UINT(W_A1.State);', 'W_S1AState := INT_TO_UINT(W_GA1.State);')
    one('W_S1ADones := INT_TO_UINT(W_A1.Dones);', 'W_S1ADones := INT_TO_UINT(W_GA1.Dones);')
    one('W_S2BState := INT_TO_UINT(W_B2.State);', 'W_S2BState := INT_TO_UINT(W_GB2.State);')
    one('W_S2BDones := INT_TO_UINT(W_B2.Dones);', 'W_S2BDones := INT_TO_UINT(W_GB2.Dones);')
    one('W_T1A := W_A1.LastOpenTick; W_W1A := LREAL_TO_LINT(W_A1.LastReportedKg * 1099511627776.0);',
        'W_T1A := W_GA1.LastOpenTick; W_W1A := LREAL_TO_LINT(W_GA1.LastReportedKg * 1099511627776.0);')
    one('W_T2B := W_B2.LastOpenTick; W_W2B := LREAL_TO_LINT(W_B2.LastReportedKg * 1099511627776.0);',
        'W_T2B := W_GB2.LastOpenTick; W_W2B := LREAL_TO_LINT(W_GB2.LastReportedKg * 1099511627776.0);')
    return text


def manifest(plan_path, order_count):
    src = ROOT / json.loads((ROOT / 'plc/plant/plan_constants.json').read_text())['source_manifest'].replace('\\', '/')
    m = json.loads(src.read_text())
    m['plan'] = json.loads(plan_path.read_text())
    m['order_count'] = order_count
    return m, src


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--manifest', type=Path)
    p.add_argument('--plan', type=Path)
    p.add_argument('--order-count', type=int)
    p.add_argument('--source-dir',type=Path,help='Fresh isolated plant_gc directory below outputs')
    a = p.parse_args()
    out=OUTPUT
    constants_path=CONSTANTS
    if a.source_dir:
        directory=a.source_dir.resolve()
        if directory.name!='plant_gc' or not directory.is_relative_to((ROOT/'outputs').resolve()):
            raise ValueError('Use an isolated plant_gc directory below outputs')
        directory.mkdir(parents=True,exist_ok=False)
        out=directory/'PlantControl.st'
        constants_path=directory/'plan_constants.json'
    if a.manifest:
        m, src = json.loads(a.manifest.read_text()), a.manifest.absolute()  # S1 W4: absolute(), not resolve(): a junctioned outputs dir stays inside ROOT
        # Goal 2 M1e-a (docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md): S1 W4 removed the order count baked into the dry
        # program (completed ring, running count), so a run manifest of any order count >= 1 is admitted; the recorded
        # gate-C manifest keeps its 4 and regenerates unchanged.
        if type(m['order_count']) is not int or m['order_count'] < 1 or not m['plan']['native_line'].get('lane_heads'):
            raise ValueError('A dual native-line run manifest with an order count >= 1 is required')
    else:
        m, src = manifest(a.plan, a.order_count)
    hold = rh.check_native_line(m['plan'].get('native_line') or {})
    text, c, tables, r2c = c1.dry_text(m)
    pstop = ps.from_plan(m['plan'])
    fbs, wet_vars, wet_body, names = c1.wet_parts(release_hold=hold is not None, planned_stop=pstop is not None,
                                                  head_quiet=HEAD_QUIET)
    text = c1.plant_dry(text).replace('PROGRAM DryLineControl\nVAR\n', fbs + 'PROGRAM PlantControl\nVAR\n' + wet_vars, 1)
    head, tail = text.rsplit('END_PROGRAM', 1)
    text = head + '(* ---------------- wet line: plan P statements, external dosing (phase C1) ---------------- *)\n' + wet_body + 'END_PROGRAM' + tail
    text = text.replace('PROGRAM Main WITH MainTask : DryLineControl;', 'PROGRAM Main WITH MainTask : PlantControl;')
    base = text
    text = patch(base, release_hold=hold is not None)
    left = re.findall(r'\{\{\w+\}\}|\$[a-zA-Z0-9_]+\$', text)
    if left:
        raise ValueError(f'unresolved placeholders: {left[:5]}')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding='utf-8', newline='\n')
    strip = lambda plan: {k: v for k, v in plan.items() if k not in ('maximum_simulation_s', 'maximum_wall_s')}
    h = lambda x: hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()
    keys = json.loads((ROOT / 'plc/plant/plan_constants.json').read_text())['plan_sha256']
    record = {'program_sha256': hashlib.sha256(text.encode()).hexdigest(), 'base_program_sha256': hashlib.sha256(base.encode()).hexdigest(),
              'plan_sha256': {k: h(strip(m[k]) if k == 'plan' else m[k]) for k in keys}, 'order_count': m['order_count'],
              'source_manifest': str(src.relative_to(ROOT)), 'plan_id': m['plan'].get('id'), 'constants': c, 'r2_constants': r2c,
              'zone_order': json.loads((ROOT / 'plc/plant/plan_constants.json').read_text())['zone_order'],
              'gate_c_dose_coupling': {'receiver_low_kg': RECEIVER_LOW_KG, 'package_kg': 1.0, 'margin_kg': 0.25, 'tail_quiet_s': 0.5,
                                       'quiet_kg': 1e-6, 'lane_heads': {'A': [1, 'A'], 'B': [2, 'B']},
                                       'request': 'FA.CFeed -> W_GA1 (head 1A), FB.CFeed -> W_GB2 (head 2B)'},
              'w3b_release_hold': hold and {**hold, 'join_rule': rh.JOIN_RULE,
                                            'drained': 'NOT DOpen AND grant state not 2 or 4 AND receiver < 0.74775 + 1.0 + 0.25',
                                            'appended_words': {n: f'%{k}{a + c1.OFFSETS[k]}' for n, k, a in c1.RELEASE_HOLD_WORDS}},
              'w5_planned_stop': pstop and {**pstop, 'head_quiet': list(HEAD_QUIET),
                                            'appended_words': {n: f'%{k}{a + c1.OFFSETS[k]}' for n, k, a in c1.PSTOP_WORDS}}}
    constants_path.write_text(json.dumps(record, indent=2), encoding='utf-8')
    print(json.dumps({k: record[k] for k in ('program_sha256', 'base_program_sha256', 'order_count')}, indent=2))


if __name__ == '__main__':
    main()
