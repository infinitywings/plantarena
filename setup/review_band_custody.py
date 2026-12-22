"""Read-only S1 plant03 custody and inspection for the registered endpoint band.

The manifest is fixed for this study, including the observed collection and QA
policies. The source snapshot is evidence only. No recorded module is imported.
The historical readers keep their original manifest allowlists unchanged.
"""
from __future__ import annotations

from contextlib import ExitStack
import gzip
import hashlib
import math
from pathlib import Path
import sys

SETUP = Path(__file__).resolve().parent
ROOT = SETUP.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BAND = 'c5f20e8539bd237e91e58875a99c798ffed6bdfef52d13c35833e6422f1d2318'
PHYSICAL = '9de4e302b94bfb94799bdba5fa6e5f4ef8842098905f96d3dd9c4581eadb64a3'
READERS = {
    'audit_collector_qa.py': '19e633a721e3688d64f2a079967ec804dcf02069c8091aa6460c1f76f3e60847',
    'audit_s1_quality_release.py': 'a92d067fe003c6ebffd90781a7a60c61e7757cd8e1ac5436ad51c80fef1ea5e6',
    'audit_carriage_variants.py': '65ec7eda50e8ed30f8e2b0dd874dd4012e245418a27b6d085d2614c3d79ce40c',
    'audit_capping.py': '05d1c79b0561885d143248ebe08caebac59f5564563b59cf78de4cb027684a6b',
    'review_plant_handoff.py': '9ac76c06fa9d5baa8df26a04b28712ed0ab75c42bced9259518b701e55dcd849',
    'review_plant_proof.py': '41a01ff023033f7c417f1ab7f8ec473210ca180a60bf975b824e37e06a4874bc',
    'audit_collector_plant.py': PHYSICAL,
}


def _readers():
    for name, expected in READERS.items():
        if hashlib.sha256((SETUP / name).read_bytes()).hexdigest() != expected:
            raise ValueError('Changed offline reader ' + name)


_readers()
from setup import audit_collector_qa as custody, review_plant_handoff as handoff, review_plant_proof as proof

qa = custody.qa
require, read, same, digest = custody.require, custody.read, custody.same, custody.digest
JOIN = custody.JOIN


def snapshot(folder):
    """Check registered files without inventing joined observations at preflight."""
    _readers()
    folder = Path(folder)
    manifest = folder / 'manifest.json'
    require(manifest.is_file() and not manifest.is_symlink() and digest(manifest) == BAND,
            'Expected the registered plant03 band manifest')
    m = read(manifest)
    rail = m['s1_collector']['rail']
    require(rail['revision'] == 2 and rail['actuator'] == 'sampled_force_at_com'
            and rail['rate_hz'] == 120 and rail['half_width_m'] == .00001 and rail['force_limit_N'] == 15.
            and m['s1_collector']['join_tick'] == JOIN and m['s1_collector']['version'] == 3
            and m['q502_proof_plan']['control_period_s'] == .05, 'Unrecognized acquisition profile')
    same(m['s1_quality_release'], qa.POLICY, 'Changed QA profile')
    inputs = m['source_sha256']
    require(len(inputs) == 128 and inputs['sim/materialflow/collector_band.py'] ==
            'bde1e9e6d0dd3334d46f550f3446b628e62c90ea0fe0d2e6cfe21504a203b238'
            and inputs['docs/evidence/plantarena-bridge-20261222/dwell01/review.json'] == rail['dwell_review']
            and inputs['docs/evidence/plantarena-controller-20261221/rail01/review02.json'] ==
            rail['component_review'], 'Unbound band evidence')
    _sources(folder / 'source', inputs)
    return m


def _sources(source, inputs):
    """Compare the captured inventory, including all acquired nested source files."""
    require(source.is_dir() and not source.is_symlink(), 'Missing local source snapshot')
    actual = {}
    for path in source.rglob('*'):
        require(not path.is_symlink() and path.resolve().is_relative_to(source.resolve()),
                'Indirect acquisition source')
        if path.is_file():
            actual[path.relative_to(source).as_posix()] = digest(path)
    require(actual == inputs, 'Wrong acquisition source inventory or digest')


def _join(m, join):
    plan = m['plan']['native_line']
    same(join['lane_heads'], plan['lane_heads'], 'Lane-to-nozzle map')
    same(join['released'], [1, 1], 'Incorrect release order')
    require(type(join['join_tick']) is int and join['join_tick'] == m['s1_collector']['join_tick'] == JOIN
            and abs(join['join_native_time_s'] - JOIN/10) < 1e-6
            and join['join_rule'] == plan['join_rule'] == 'first_batch'
            and join['rule'] == plan['join_receiver_kg'] and
            [r['line'] for r in join['lines']] == [1, 2]
            and join['receiver_kg'] == join['lines'][0]['receiver_kg'] and
            all(math.isfinite(r['receiver_kg']) and r['receiver_kg'] >= join['rule'] for r in join['lines']),
            'Wet join clock, rule or release')


def bind(folder):
    """Require the authenticated acquisition and the actual wet join."""
    folder = Path(folder)
    m = snapshot(folder)
    join = folder / 'native_line/join.json'
    require(join.is_file() and not join.is_symlink(), 'Missing live wet join')
    _join(m, read(join))
    return m


def audit(folder):
    """Same envelope and retained negative as audit_collector_qa.audit, with BAND only."""
    folder = Path(folder)
    manifest = bind(folder)
    prior = custody.reference()
    m, result = qa.auditable(folder)
    same(m, manifest, 'Manifest changed during custody review')
    same(result['planned_stop']['key'], m['plan']['planned_stop'], 'Different stop plan')
    count = result['samples']
    dry = qa.dry_records(folder, count*60)
    restart = read(folder / 'planned_stop_restart.json')
    owners = custody.controllers(folder, restart, dry, result)
    state = custody.wet_records(folder, m, count, restart=restart, dry=dry)
    replay = custody.checked_stop(restart, dry['transitions'], state['prefix_hash'])
    replay['runtimes'] = owners
    wet = folder / 'native_line'
    chain = hashlib.sha256()
    with (wet / 'wet_plc_trace.jsonl').open('rb') as stream:
        for raw in stream:
            chain.update(raw.rstrip(b'\r\n'))
    require(chain.hexdigest() == read(wet / 'result.json')['wet_plc']['trace_sha256_chain'],
            'Wet output digest mismatch')
    lots = state['lots']
    observed, ledger = custody.packet_readback(folder, lots, set(state['cup']), result)
    collector = read(folder / 'collector_summary.json')
    require(collector['frame'] == count*12 and collector['customer_release'] is False
            and collector['whole_testbed_qualified'] is False, 'Collector scope')
    same([collector[k] for k in ('departure', 'returning', 'clearance')],
         [state[k] for k in ('dispatch', 'retract', 'permit')], 'Collector timing')
    require(all(abs(u-v) <= tol for u, v, tol in zip(collector['inventory'], ledger['collected'],
                                                        (1e-8, 1e-12, .01), strict=True)), 'Collector accounting')
    dock = custody.holds(folder, m, result, dry, lots, observed)
    same(snapshot(folder), m, 'Acquisition changed during review')
    return dict(passed=True, scope='Two-order V3 QA and controller restart only. '
                'Custody ends at the dock. No customer release, assay or motion qualification.',
                samples=count, dry_transactions=dry['count'], wet_join_tick=JOIN, stop_ticks=dry['transitions'],
                controller_restart=replay, first_per_batch=[uid for uid, lot in lots.items() if lot['first']],
                physical_grants=len(lots), priming_tick=state['priming'], completed_heads=state['done'],
                ledger=ledger, previous_commissioning=prior, movement=custody.motion(folder, state),
                evaluator_only_packet_grades={uid: observed[uid] for uid in qa.TARGETS}, **dock,
                customer_released=[], assay_performed=False, grade_certified=False, physical_pairs_added=0,
                whole_testbed_qualified=False, formal_rank=None,
                input_sha256={name: digest(folder/name) for name in custody.INPUTS})


def _valid_window(uid, frames):
    require(uid in ('A000', 'B000') and type(frames) is int and 1 <= frames <= 120*900,
            'Expected a first article and a bounded frame count')


def _article(receipt, uid, n, samples):
    require(receipt['manifest_sha256'] == BAND and receipt['reader_sha256'] == PHYSICAL and
            receipt['scope'] == 'closed interval' and receipt['scope_includes_stopped_restart'] is True
            and receipt['whole_testbed_qualified'] is False and receipt['production_ranking'] is False
            and receipt['physical_pairs_added'] == 0 and type(samples) is int and
            samples == receipt['intervals'] and n <= samples*12, 'Unexpected prior physical readback')
    fills = receipt['receipts']
    require(fills['first'] == {'A': 'A000', 'B': 'B000'} and fills['released_to_customer'] is False
            and fills['physical_steps'] == samples*12, 'Physical identity or scope mismatch')
    dose = fills['measured_after_station_exit'][uid]
    require(type(dose['kg']) in (int, float) and math.isfinite(dose['kg']) and dose['kg'] > 0 and
            type(dose['grant_frame']) is type(dose['station_exit_frame']) is int
            and 0 < dose['grant_frame'] < dose['station_exit_frame'] < n and
            dose['station_exit_frame'] % 12 == dose['grant_frame'] % 12 == 0, 'Wrong fill interval')
    return dose


def _line(stream):
    raw = stream.readline()
    require(raw.endswith(b'\n'), 'Incomplete physical record')
    return raw, qa.decode(raw)


def review(folder, n, uid, *, archive):
    """Follow one filled package from the physical pickup cradle onto Q502."""
    _valid_window(uid, n)
    folder, archive = Path(folder), Path(archive)
    manifest = bind(folder)
    outcome = read(folder / 'result.json')
    require(outcome['component_expectation_met'] is True and not (folder/'failure.json').exists(),
            'Completed run required for band handoff')
    receipt = archive.read_bytes()
    article = _article(qa.decode(receipt), uid, n, outcome['samples'])
    require(abs(outcome['contents']['items'][uid][0] - article['kg']) < 1e-8,
            'Physical receipt and final body inventory differ')
    witness = handoff.Pick(uid, manifest['body_tare_kg'], article['kg'])
    timing = folder.with_name(folder.name + '_timing')
    origin = read(timing / 'origin.json')
    offset = 0
    with (timing / 'guard.jsonl').open('rb') as stream:
        for frame in range(1, n+1):
            _, gate = _line(stream)
            require(gate['frame'] == frame and type(gate['offset']) is int and gate['offset'] > offset,
                    'Observer extent drift')
            offset = gate['offset']
    states, clocks, repeats = handoff.observer(timing / 'observer.jsonl', origin, n, offset)
    for frame in repeats:
        require((folder / 'native_frames' / f'{(frame-12)//240:06d}.png').is_file(),
                'Repeated clock without camera evidence')
    prior = origin['initial_target']
    raw_digest = hashlib.sha256()
    peak_error = peak_wait = 0
    with ExitStack() as stack:
        streams = [stack.enter_context(f) for f in (
            gzip.open(timing / 'clock_samples.jsonl.gz', 'rb'),
            gzip.open(folder / 'ros2_control_trace.jsonl.gz', 'rb'),
            (timing / 'guard.jsonl').open('rb'),
            gzip.open(folder / 'handling_physics_witnesses.delta.jsonl.gz', 'rb'))]
        for frame in range(1, n+1):
            rows = []
            for stream in streams:
                raw, row = _line(stream)
                raw_digest.update(raw)
                rows.append(row)
            sample, cmd, gate, delta = rows
            require(len(delta) == 4 and delta[0] == frame-1, 'Handling delta order')
            body = delta[3]
            step = origin['origin_step'] + frame
            require(frame == sample['frame'] == cmd['frame'] == body['frame'] == gate['frame'] and
                    step == gate['step'] == sample['step'] and abs(body['sim_s'] - frame/120) < 1e-7 and
                    sample['sim_s'] == cmd['sim_s'] == gate['sim_s'] and
                    abs(sample['sim_s'] - step/120) < 1e-7, 'Unmatched robot clock')
            state_offset, state = states[frame]
            clock_offset, clock = clocks[frame]
            require(max(state_offset, clock_offset) == gate['offset'] and state['state_ns'] == gate['state_ns']
                    and clock == gate['clock_ns'] and 0 <= gate['wait_ns'] <= 2e9, 'Stale observer receipt')
            peak_error = max(peak_error, handoff.joint(sample, cmd, gate, body, state, prior))
            prior = sample['after']
            peak_wait = max(peak_wait, gate['wait_ns'])
            if frame > article['station_exit_frame']:
                witness.update(frame, body)
    return dict(verified=True, scope='Fixed prefix through first support at Q502 plus recorded margin.',
                reader_sha256=digest(Path(__file__)), manifest_sha256=BAND,
                first_fills_sha256=hashlib.sha256(receipt).hexdigest(), stream_sha256=raw_digest.hexdigest(),
                frames=n, observer_states=len(states), clock_steps=len(clocks), camera_steps_with_repeats=len(repeats),
                repeated_clock_only=sum(repeats.values()), peak_wait_ms=peak_wait/1e6,
                peak_target_error_rad=peak_error, pickup=witness.result(),
                whole_testbed_qualified=False, customer_release=False, formal_rank=None)


def _observation(current, baseline, image, policy):
    """Apply frozen support, force and lid-separation thresholds at one 20 Hz sample."""
    dz = abs(current['lid_z_m'] - baseline['lid_z_m'])
    motion = math.dist(current['body'], baseline['body'])
    require(motion <= policy['maximum_body_displacement_m'] and
            current['support_N']/9.81 > policy['minimum_deck_weight_fraction'] * policy['minimum_gross_kg'],
            'Unsupported or moving package')
    limit = policy['maximum_relative_displacement_m']
    separated = dz > limit or current['gap_m'] > limit
    held = (abs(current['contact_pull_N'] - policy['proof_force_N']) <= policy['proof_force_tolerance_N']
            and abs(image['fine_velocity_m_s']) <= .001 and image['body_speed_m_s'] <= policy['maximum_body_speed_m_s'])
    return dict(current, displacement_m=dz, body_shift_m=motion, exceeded=separated, force_hold=held)


def assess(folder, uid, stop):
    """Recompute the first completed contact proof within the requested prefix."""
    _valid_window(uid, stop)
    folder = Path(folder)
    manifest = bind(folder)
    policy = manifest['q502_proof_plan']
    duration = round(120*policy['proof_hold_s'])
    observations = []
    baseline = previous = since = None
    chain = hashlib.sha256()
    with gzip.open(folder / 'q502_physics_witnesses.jsonl.gz', 'rb') as stream:
        for frame in range(1, stop+1):
            raw, row = _line(stream)
            chain.update(raw)
            require(frame == row['frame'] == row['raw']['frame'] and row['tick'] == 5*frame
                    and abs(row['sim_s'] - frame/120) < 1e-6, 'Missing Q502 interval')
            if frame % 6:
                continue
            control = row['control']
            state = control['state']
            prior, previous = previous, (control['item_id'], state)
            if control['item_id'] != uid:
                require(not baseline, 'Lost proof identity')
                continue
            if prior == (uid, 'CLAMP') and state == 'DOCK':
                require(baseline is None and not observations, 'Repeated proof baseline')
                baseline = proof.resolve(row, manifest['package'], uid)
            if prior != (uid, 'PROOF'):
                continue
            require(baseline is not None and control['lid_id'] == 'L'+uid, 'Missing paired proof baseline')
            current = _observation(proof.resolve(row, manifest['package'], uid), baseline, row['image'], policy)
            observations.append(current)
            since = (since or frame) if current['force_hold'] else None
            decision = 'REJECT' if current['exceeded'] else (
                'PASS' if since is not None and frame - since >= duration else None)
            require(control['verdict'] == decision, 'Contact proof decision changed')
            if decision is not None:
                if decision == 'REJECT':
                    require(control['reason'] == 'lid_relative_separation', 'Unexpected rejection reason')
                return dict(verified=True, scope='First article proof only', item=uid, lid='L'+uid,
                            frames=frame, manifest_sha256=BAND, control_period_s=policy['control_period_s'],
                            threshold_m=policy['maximum_relative_displacement_m'],
                            raw_prefix_sha256=chain.hexdigest(), baseline=baseline, observations=observations,
                            result=decision, reason=control['reason'], reader=digest(Path(__file__)),
                            whole_testbed_qualified=False, customer_release=False)
    raise ValueError('No completed proof')
