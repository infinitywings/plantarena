"""Goal 2 M1 W3a: S1 campaign admission for sim/materialflow/native_robot_cycle.py (decisions D1, D5).

docs/scenarios/S1_W3A_RUNNER_CAMPAIGN_20261204_EN.md. Pure functions, no Isaac; the driver calls them before it
writes its manifest, and tests/test_s1_w3a_runner.py exercises them directly.

- Horizon caps (D5). Every plan keeps the historical caps (simulation <= 3,600 s, wall <= 36,000 s). An S1 plan raises
  them to 10,800 s and 129,600 s. A --development-unadmitted run of any other plan may raise the wall cap to 64,800 s
  (M1e-a completion run). A plan is an S1 plan only when all of these hold:
    * it carries an 's1_campaign' section whose 'declaration' names the D5 declaration and whose caps equal the
      declared S1 caps (no other values are admitted);
    * its 'native_line' is the dual H-fix plant ('steady_local' 'SLT-HFIX' with two lines);
    * its native build is a declared campaign-horizon rebuild ('native_line.qualified_build' present).
- Wet model provenance. The wet source list of a native-line plan names the model files its build compiles. Plans on any
  other plant identity keep the historical single entry (CPSWetThermal.mo), so stored-run provenance stays comparable;
  an SLT-HFIX plan names the CPSWetHFix closure (the files plan H-fix added to the build).
- Horizon-only rebuild. A campaign build is admitted by the F1 audit of its qualified build when the two builds differ
  in their stop time only: same model, same source and library hashes, same compiler, tolerance and variable filter,
  same communication interval (horizon * 10 intervals).
- Frozen profiles. An S1 plan pins the frozen dry-cell profiles and flags it must run with (G0 freeze, D1, D3); a run
  whose arguments differ is refused.
- Batch coupling. A native programme with more than one product batch per line is refused unless the plan declares the
  W3b per-batch join (join_rule 'first_batch' with the declared native_line.release_hold); see check_batch_coupling.
- F1 mode (docs/scenarios/S1_F1_RELEASE_HOLD_20261204_EN.md). The F1 run must have run the plan's controller mode: a
  release-hold plan needs the passed F1-RH gate on its own lines; a plan without the hold needs an F1 run without it
  (M1e-a revision 9 then admits its declared source successor); see check_f1_mode.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

DEFAULT_MAXIMUM_SIM_S = 3600.
DEFAULT_MAXIMUM_WALL_S = 36000.
# M1e-a completion run (docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md, "Sixth continuation"): a --development-unadmitted run
# of a plan that is not an S1 plan may raise only the wall cap, to 64,800 s; the simulation cap stays 3,600 s. Such a run
# carries no qualification credit. Without the flag every plan keeps the historical caps.
DEVELOPMENT_MAXIMUM_WALL_S = 64800.
S1_MAXIMUM_SIM_S = 10800.
S1_MAXIMUM_WALL_S = 129600.
S1_DECLARATION = 'docs/scenarios/S1_PREREQUISITES_DECLARATION_20261203_EN.md#D5'
S1_STEADY_LOCAL = 'SLT-HFIX'

# Plan H-fix (setup/build_native_io_bounded.py): the files the CPSWetHFix build adds beyond CPSWetThermal.mo.
HFIX_MODEL_SOURCES = ('models/materialflow/CPSWetThermal.mo', 'models/materialflow/CPSWetSmoothCheck.mo',
                      'models/materialflow/CPSWetSmoothFriction.mo', 'models/materialflow/CPSWetThermalSLM.mo',
                      'models/materialflow/CPSWetHFix.mo')
LEGACY_MODEL_SOURCES = ('models/materialflow/CPSWetThermal.mo',)

# The S1 control path (D1) and the frozen tuple it runs (G0 freeze record; D3: no feedforward, no drop recovery).
S1_CONTROL = {'cell_control': 'plc_plant', 'dose_coupling': True, 'robot_jobs': 'plc_bridge', 'robot_control': 'ros2_control'}
PROFILE_ARGUMENTS = ('unload_profile', 'inspection_profile', 'boundary_supply', 'grip_hold_lock')
FLAG_ARGUMENTS = ('surface_rest_off', 'scrap_tray_exchange', 'arm_velocity_feedforward')
# M1e-a revision 14 admission (docs/scenarios/S1_M1EA_D3_FEEDFORWARD_20261205_EN.md section 9): flags an S1 plan may pin;
# an absent key pins the flag off, so plans written before the key keep their identity and refuse the flag.
OPTIONAL_FLAG_ARGUMENTS = ('ros2_arm_velocity_feedforward',)


def is_s1_plan(plan):
    return 's1_campaign' in plan


def check_s1_plan(plan):
    """Raise ValueError unless an 's1_campaign' plan satisfies every S1 condition; return the section."""
    s1 = plan['s1_campaign']
    if s1.get('declaration') != S1_DECLARATION:
        raise ValueError('An S1 campaign plan must name the D5 declaration: ' + S1_DECLARATION)
    if (s1.get('maximum_simulation_s'), s1.get('maximum_wall_s')) != (S1_MAXIMUM_SIM_S, S1_MAXIMUM_WALL_S):
        raise ValueError('S1 caps are declared as simulation 10,800 s and wall 129,600 s; no other values are admitted')
    nl = plan.get('native_line')
    if not nl or nl.get('steady_local') != S1_STEADY_LOCAL or len(nl.get('lines') or []) != 2:
        raise ValueError('An S1 campaign plan needs the dual H-fix native plant (SLT-HFIX, two lines)')
    if not nl.get('qualified_build') or nl['qualified_build'] == nl['build']:
        raise ValueError('An S1 campaign plan runs a declared campaign-horizon rebuild of its qualified build')
    if set(s1.get('control', {})) != set(S1_CONTROL) or any(s1['control'][k] != v for k, v in S1_CONTROL.items()):
        raise ValueError('An S1 campaign plan declares the D1 control path: ' + json.dumps(S1_CONTROL, sort_keys=True))
    profiles = s1.get('profiles', {})
    flags = s1.get('flags', {})
    if set(profiles) != set(PROFILE_ARGUMENTS) or not set(FLAG_ARGUMENTS) <= set(flags) <= set(FLAG_ARGUMENTS + OPTIONAL_FLAG_ARGUMENTS):
        raise ValueError('An S1 campaign plan pins every frozen profile and flag')
    if any(not isinstance(flags[k], bool) for k in OPTIONAL_FLAG_ARGUMENTS if k in flags):
        raise ValueError('An optional S1 flag is pinned true or false')
    if plan.get('planned_stop') is not None:  # S1 W5: a declared planned stop must have the declared shape
        from sim.materialflow import planned_stop
        key = planned_stop.check_config(plan['planned_stop'])
        if key['stop_at_s'] + key['stop_timeout_s'] >= S1_MAXIMUM_SIM_S:
            raise ValueError('An S1 planned stop must be declared to end inside the simulation cap')
    return s1


def horizon_caps(plan, development_unadmitted=False):
    """(maximum simulation s, maximum wall s) admitted for this plan (and run mode, for a plan that is not an S1 plan)."""
    if is_s1_plan(plan):
        check_s1_plan(plan)
        return S1_MAXIMUM_SIM_S, S1_MAXIMUM_WALL_S
    return DEFAULT_MAXIMUM_SIM_S, DEVELOPMENT_MAXIMUM_WALL_S if development_unadmitted else DEFAULT_MAXIMUM_WALL_S


def check_horizon(maximum_sim_s, maximum_wall_s, order_count, plan, development_unadmitted=False):
    sim_cap, wall_cap = horizon_caps(plan, development_unadmitted)
    if order_count < 1 or not 0 < maximum_sim_s <= sim_cap or not 0 < maximum_wall_s <= wall_cap:
        raise ValueError('Predeclare bounded finite commissioning horizon/orders')
    return sim_cap, wall_cap


def wet_model_sources(plan):
    """Repository-relative model files hashed as wet sources of a native-line plan."""
    nl = plan.get('native_line') or {}
    return HFIX_MODEL_SOURCES if nl.get('steady_local') == S1_STEADY_LOCAL else LEGACY_MODEL_SOURCES


def check_profiles(plan, args, root):
    """Refuse an S1 run whose profile paths or flags differ from the plan's pins (paths compared resolved)."""
    if not is_s1_plan(plan):
        return None
    s1 = check_s1_plan(plan)
    got = {'cell_control': args.cell_control, 'dose_coupling': bool(args.dose_coupling), 'robot_jobs': args.robot_jobs,
           'robot_control': args.robot_control}
    if got != S1_CONTROL:
        raise ValueError('The S1 campaign plan runs only on the D1 control path: ' + json.dumps(S1_CONTROL, sort_keys=True))
    for name in PROFILE_ARGUMENTS:
        value = getattr(args, name)
        want = s1['profiles'][name]
        if (value is None) != (want is None) or value is not None and Path(value).resolve() != (Path(root) / want).resolve():
            raise ValueError(f'The S1 campaign plan pins --{name.replace("_", "-")} to {want}')
    for name in FLAG_ARGUMENTS + OPTIONAL_FLAG_ARGUMENTS:
        want = bool(s1['flags'].get(name, False))  # an optional flag the plan does not name is pinned off
        if bool(getattr(args, name, False)) != want:
            raise ValueError(f'The S1 campaign plan pins --{name.replace("_", "-")} to {want}')
    return s1


# Build receipt / manifest fields that must be equal for a horizon-only rebuild.
SAME_MANIFEST = ('model', 'source_sha256', 'compiler', 'MSL', 'library_path', 'verified_package_files', 'compiler_options',
                 'export_mode', 'extra_source_sha256', 'extra_libraries', 'requested_solver', 'simulation_flags')


def _command_options(command):
    """Options of a build_processnet.py command, extra sources by basename (their content is hashed separately)."""
    out, k = {}, 0
    while k < len(command):
        item = command[k]
        if item.startswith('--') and k + 1 < len(command) and not command[k + 1].startswith('--'):
            value = command[k + 1]
            if item in ('--extra-source', '--extra-library'):
                out.setdefault(item, []).append(Path(value).name)
            elif item != '--output':
                out[item] = value
            k += 2
        else:
            if item.startswith('--'):
                out[item] = True
            k += 1
    return out


def horizon_only_difference(qualified_receipt, qualified_manifest, build_receipt, build_manifest):
    """Return the list of differences between two native builds other than the horizon; empty means admitted."""
    diffs = []
    if qualified_receipt.get('status') != 'terminal' or qualified_receipt.get('exit_code') != 0:
        diffs.append('qualified build did not end terminal with exit 0')
    if build_receipt.get('status') != 'terminal' or build_receipt.get('exit_code') != 0:
        diffs.append('campaign build did not end terminal with exit 0')
    if not build_manifest.get('passed') or not qualified_manifest.get('passed'):
        diffs.append('a build manifest is not passed')
    for key in ('model', 'source_sha256', 'scope', 'whole_testbed_qualified'):
        if qualified_receipt.get(key) != build_receipt.get(key):
            diffs.append('receipt ' + key)
    for key in SAME_MANIFEST:
        if qualified_manifest.get(key) != build_manifest.get(key):
            diffs.append('manifest ' + key)
    a, b = _command_options(qualified_receipt['command']), _command_options(build_receipt['command'])
    for key in sorted(set(a) | set(b)):
        if key != '--seconds' and a.get(key) != b.get(key):
            diffs.append('command ' + key)
    if not build_receipt.get('horizon_s', 0) > qualified_receipt.get('horizon_s', 0):
        diffs.append('campaign horizon is not longer than the qualified horizon')
    return diffs


def load_build(root, build):
    root = Path(root)
    receipt = json.loads((root / (build + '_bounded_receipt.json')).read_text())
    manifest = json.loads((root / build / 'manifest.json').read_text())
    return receipt, manifest


def admitted_build(plan, root, f1_build):
    """The native build the F1 audit must name: the plan's build, or for a campaign rebuild its qualified build.

    For a campaign rebuild the horizon-only equivalence is checked here and a ValueError lists any difference.
    """
    nl = plan['native_line']
    if not nl.get('qualified_build'):
        return nl['build']
    if not is_s1_plan(plan):
        raise ValueError('A qualified_build (campaign-horizon rebuild) is declared for S1 campaign plans only')
    diffs = horizon_only_difference(*load_build(root, nl['qualified_build']), *load_build(root, nl['build']))
    if diffs:
        raise ValueError('Campaign build differs from its qualified build beyond the horizon: ' + ', '.join(diffs))
    return nl['qualified_build']


def source_matches(path, built_sha256):
    """True when a checked-out model file equals the bytes a build hashed, up to the checkout's line endings.

    The builds hash the bytes of the checkout they ran in; with core.autocrlf=true a fresh Windows checkout holds CRLF
    where the building checkout held LF, with identical content. The raw hash is tried first, then the LF-normalized one.
    """
    data = Path(path).read_bytes()
    return built_sha256 in (hashlib.sha256(data).hexdigest(), hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest())


# M1e-a revision 9 (docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md): declared successors of F1-recorded native-line
# sources. W3b (73e8ef3) changed the wet twin recipe_plc.py opt-in only: without RecipePLC(release_hold=...) every
# statement and log entry is as before. Admitted only for a plan without native_line.release_hold; a release-hold plan
# (S1 v2) still needs its own F1 decision.
F1_SOURCE_SUCCESSORS = {
    # Revision 9a (docs/scenarios/S1_W5_PLANNED_STOP_20261204_EN.md, merge section): W5 added the opt-in
    # RecipePLC.pstop_hold; with it None every statement is as before. Admitted for a plan with neither key.
    'sim/materialflow/recipe_plc.py': ('13282c43bbc1e8b0bf6b9d5f4c6fc0988a8fa2e25fda4abd11610b2aa07bc15a',
                                       '0f329a7c590e1558f02e5e5b4bfc1c1fce263c6eb2aa28db6e5e9054a23d0105'),
}


def f1_source_matches(plan, path, name, recorded_sha256):
    """The F1 source check: the recorded bytes, or a declared opt-in successor for a plan without a release hold
    or a planned stop."""
    if source_matches(path, recorded_sha256):
        return True
    if plan.get('native_line', {}).get('release_hold') is not None or plan.get('planned_stop') is not None:
        return False
    return any(source_matches(path, h) for h in F1_SOURCE_SUCCESSORS.get(name, ()))


# F1-RH (docs/scenarios/S1_F1_RELEASE_HOLD_20261204_EN.md): a release-hold plan is admitted only by an F1 run of its
# own mode. No source successor is declared for release-hold plans; f1_source_matches already refuses one for them.
F1_RELEASE_HOLD_DECLARATION = 'docs/scenarios/S1_F1_RELEASE_HOLD_20261204_EN.md#decision'
F1_PINNED_SOURCES = ('sim/materialflow/line_channels.py', 'sim/materialflow/recipe_plc.py', 'sim/processnet/native_io.py')


def _lines(lines):
    return [(x['program'], float(x['start_s'])) for x in lines or []]


def check_f1_mode(plan, f1_plan, line_gate):
    """Refuse an F1 run whose controller mode differs from the plan's; return the plan's release-hold key or None.

    A plan without native_line.release_hold needs an F1 run without it (revision 9 then applies unchanged). A plan
    with it needs the F1-RH gate: an F1 run that declared the identical key on the plan's lines, whose release-hold
    reader passed under this declaration."""
    nl = plan.get('native_line') or {}
    key, f1_key = nl.get('release_hold'), f1_plan.get('release_hold')
    if key is None:
        if f1_key is not None:
            raise ValueError('The F1 run named by --native-line-gate ran the release hold; a plan without '
                             'native_line.release_hold needs an F1 run without it (' + F1_RELEASE_HOLD_DECLARATION + ')')
        return None
    if f1_key != key:
        raise ValueError('A release-hold plan needs an F1 run of its own mode (F1-RH, ' + F1_RELEASE_HOLD_DECLARATION
                         + '): the F1 run named by --native-line-gate declares release_hold '
                         + ('absent' if f1_key is None else 'with other values'))
    if _lines(f1_plan.get('lines')) != _lines(nl.get('lines')):
        raise ValueError('The F1-RH run ran other lines (programmes, starts) than the plan declares')
    if line_gate.get('declaration') != F1_RELEASE_HOLD_DECLARATION or line_gate.get('release_hold_gate_passed') is not True:
        raise ValueError('A release-hold plan needs the passed F1-RH gate (setup/audit_f1_release_hold.py, '
                         + F1_RELEASE_HOLD_DECLARATION + ')')
    if line_gate.get('release_hold') != key:
        raise ValueError('The F1-RH gate names another release-hold key')
    return key


def f1_release_hold_log(f1_plan, controller_log):
    """Release-hold evidence in an F1-RH run's controller log; returns (per-line evidence, list of problems).

    Per line: exactly one release_held and one release_hold_released on every recipe batch after the line's first and
    none on its first; held strictly before released; the batch's cool -> release transition at the released time; the
    public receiver mass in that event below the declared drained threshold; the first charge plan on the measured
    heel and every later one on the declared planning heel."""
    from sim.materialflow import release_hold as rh
    evidence, problems = {}, []
    for i, line in enumerate(f1_plan.get('lines') or [], 1):
        program = line['program'].split(',')
        batches = [k for k, s in enumerate(program) if s != 'CIP']
        first, later = batches[:1], batches[1:]
        log = [e for e in controller_log if e.get('line') == i]
        by = lambda event, k: [e for e in log if e.get('event') == event and e.get('step') == k]
        rows = []
        for k in first:
            if by('release_held', k) or by('release_hold_released', k):
                problems.append(f'line {i} step {k}: the first batch was held')
            plans = by('charge_plan', k)
            if len(plans) != 1 or plans[0].get('heel_basis') != 'measured':
                problems.append(f'line {i} step {k}: the first charge plan is not on the measured heel')
        for k in later:
            held, released = by('release_held', k), by('release_hold_released', k)
            plans = by('charge_plan', k)
            row = {'step': k, 'recipe': program[k], 'held_events': len(held), 'released_events': len(released)}
            if len(held) != 1 or len(released) != 1:
                problems.append(f'line {i} step {k}: {len(held)} release_held and {len(released)} release_hold_released events, 1 and 1 required')
            else:
                t0, t1 = held[0]['time_s'], released[0]['time_s']
                to_release = [e['time_s'] for e in log if e.get('to') == 'release' and e.get('step') == k]
                row.update(held_s=t0, released_s=t1, held_duration_s=round(t1 - t0, 1),
                           receiver_at_release_kg=released[0].get('receiver_kg'), buffer_at_release_kg=released[0].get('buffer_kg'),
                           cool_to_release_s=to_release)
                if not t1 > t0:
                    problems.append(f'line {i} step {k}: released at {t1} s, not after held at {t0} s')
                if len(to_release) != 1 or abs(to_release[0] - t1) > .05:
                    problems.append(f'line {i} step {k}: cool -> release at {to_release}, not at the hold release {t1} s')
                if not (released[0].get('receiver_kg') is not None and released[0]['receiver_kg'] < rh.DRAINED_RECEIVER_KG):
                    problems.append(f'line {i} step {k}: receiver {released[0].get("receiver_kg")} kg at the hold release, '
                                    f'not below {rh.DRAINED_RECEIVER_KG} kg')
            if len(plans) != 1 or plans[0].get('heel_basis') != 'planning' or plans[0].get('downstream_heel_kg') != rh.PLANNING_HEEL_KG:
                problems.append(f'line {i} step {k}: the charge plan is not on the {rh.PLANNING_HEEL_KG} kg planning heel')
            else:
                row.update(planned_batch_share=plans[0]['planned_batch_share'], measured_downstream_heel_kg=plans[0].get('measured_downstream_heel_kg'))
            rows.append(row)
        if not later:
            problems.append(f'line {i}: no batch after the first, so the hold cannot be shown')
        evidence[i] = rows
    if not evidence:
        problems.append('the F1-RH plan declares no lines')
    return evidence, problems


def check_f1_release_hold_plan(campaign_plan, f1_plan):
    """Problems with an F1-RH run's plan against the campaign plan it is to admit (empty list: none)."""
    from sim.materialflow import release_hold as rh
    nl = campaign_plan['native_line']
    problems = []
    if f1_plan.get('release_hold') != nl.get('release_hold') or f1_plan.get('release_hold') != rh.KEY:
        problems.append('release_hold differs from the campaign plan or the W3b declaration')
    if _lines(f1_plan.get('lines')) != _lines(nl.get('lines')):
        problems.append('lines differ from the campaign plan')
    build = (nl.get('qualified_build') or nl['build']).replace('\\', '/')
    if not str(f1_plan.get('build', '')).replace('\\', '/').endswith(build):
        problems.append('build is not the campaign plan\'s admitted build ' + build)
    if f1_plan.get('steady_local') != nl.get('steady_local'):
        problems.append('steady_local differs from the campaign plan')
    for flag in ('cip', 'filling', 'purge'):
        if f1_plan.get(flag) is not True:
            problems.append(flag + ' is not set')
    if not f1_plan.get('filling_pace'):
        problems.append('filling_pace is not declared')
    return problems


def check_build_sources(plan, root, receipt):
    """Every wet model source hashed by the driver must equal the build receipt's hash of it."""
    root = Path(root)
    for name in wet_model_sources(plan):
        built = receipt['source_sha256'].get(name)
        if built is None or not source_matches(root / name, built):
            raise ValueError('Plant model changed since the F1 build: ' + name)


def required_join_s(plan, maximum_sim_s):
    """Native time the build horizon must cover: the latest admitted join plus the Isaac horizon."""
    return plan['native_line']['maximum_join_s'] + maximum_sim_s


# Per-batch coupling (W3a report section "Per-batch join and downstream hold"). By default the coupled worker joins the
# dry cell only when every line has finished its WHOLE programme, and the plant PLC runs with the per-batch downstream
# hold off (setup/gen_plant_plc.py: W_Hold1 := FALSE; W_Hold2 := FALSE), so a programme with more than one product batch
# would produce all its batches into the receiver before the robot cell starts filling, mixing them.
# W3b (docs/scenarios/S1_W3B_PER_BATCH_JOIN_20261204_EN.md) adds 'first_batch': the worker joins after every line's first
# batch, and every later batch is held at cool -> release until its receiver has drained (plant PLC W_RHold1/2, generated
# by setup/gen_plant_gc_plc.py from native_line.release_hold, and its twin sim/materialflow/release_hold.py).
SUPPORTED_JOIN_RULES = ('first_batch',)


def product_batches(program):
    steps = program.split(',') if isinstance(program, str) else list(program)
    return sum(1 for s in steps if s != 'CIP')


def check_batch_coupling(plan):
    """Refuse a coupled native-line plan whose programmes produce more than one batch per line without a per-batch join.

    Admitted (returns the join rule) only with join_rule 'first_batch' and the declared release hold on the gate-C dual
    line (sim.materialflow.release_hold.check_native_line)."""
    from sim.materialflow import release_hold
    nl = plan.get('native_line') or {}
    lines = nl.get('lines') or ([{'program': nl['program']}] if 'program' in nl else [])
    if not any(product_batches(x['program']) > 1 for x in lines):
        return None
    rule = nl.get('join_rule')
    if rule not in SUPPORTED_JOIN_RULES or nl.get('release_hold') is None:
        raise ValueError(f'Multi-batch native programmes need a per-batch join (declared join_rule {rule!r}, release_hold '
                         f'{"declared" if nl.get("release_hold") is not None else "absent"}): without join_rule "first_batch" '
                         'and the W3b release hold the worker would join after the whole programme and the plant PLC would hold '
                         'no batch, so batches would mix in the receiver (docs/scenarios/S1_W3B_PER_BATCH_JOIN_20261204_EN.md).')
    try:
        release_hold.check_native_line(nl)
    except ValueError as exc:
        raise ValueError('Multi-batch native programmes need a valid per-batch join: ' + str(exc)) from None
    return rule
