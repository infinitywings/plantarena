"""Offline timing control for the immutable HOME gate. No ROS or Isaac imports.

The gate is the registered implementation. Its clock, client and transport
below are a deterministic liveness model, not an acquired ROS measurement.
Files created by this script stay under the new preview directory.
"""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from sim.robotcell import handoff_start as start
from sim.plantwide.job_protocol import JobProtocol

TRIAL = ROOT/'outputs/plantarena_epoch_20261222/trial01'
PANEL = ROOT/'docs/evidence/plantarena-schedule-20261222'
PROTOCOL_SHA = '4ef2bf0841336d0d8b9eae14b4ec5795afcaf56eb44c79fd393faeeba1d76649'
TIMES_SHA = '6bffbe5dd940a531f5cc7a86f362b3c3e97a9e0ab881dd25430c01853042a5dc'
PHASE_SHA = '63ae960bafb5604db92fa97805f1c97b53414c14eac63d56bf0a59d9a41eaa1c'
CALENDAR_SHA = '29038b8000813fea5259a4d98f6830674d5880f3adce4f36135e8bc7ef99ccfc'
NATIVE = start.TICK / start.HZ


def check(condition, message):
    if not condition:
        raise ValueError(message)


def sha(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def pinned(file, pin):
    check(file.is_file() and not file.is_symlink() and sha(file) == pin, 'Changed source ' + file.name)
    return file


def saved(file, content):
    with file.open('x', encoding='utf8', newline='\n') as f:
        json.dump(content, f, indent=2, allow_nan=False)
        f.write('\n')


def read(file):
    return json.loads(file.read_bytes())


def review_bindings():
    plan = read(pinned(TRIAL/'protocol.json', PROTOCOL_SHA))
    for name, digest in {**plan['source_hashes'], **plan['other_hashes']}.items():
        pinned(ROOT/name, digest)
    check(start.TICK == plan['start_tick'] == 721 and start.HZ == plan['ticks_per_second'] == 60,
          'Unexpected timing policy')
    for tag in plan['order']:
        check(read(TRIAL/(tag+'.json')) == plan['runs'][tag], 'Settings changed')
    return dict(protocol=PROTOCOL_SHA, sources=len(plan['source_hashes']), other=len(plan['other_hashes']),
                arms=len(plan['order']), attempts_per_arm=plan['attempts_per_arm'])


def trace_models(output, mode):
    """Use the real gate and a synthetic callback queue. No actual wall-time wait."""
    check(mode in ('late_joint', 'timely', 'queued_joint', 'late_controller'), 'Unknown control')
    root = output / mode
    for name in ('server', 'control', 'client'):
        (root/name).mkdir(parents=True)
    active = mode != 'late_controller'
    if active:
        saved(root/'control/ready.json', dict(synthetic=True))
    # Correct server-side control messages can coexist with a client whose
    # volatile JointState subscription did not receive a single sample.
    controllers = [dict(stamp_s=NATIVE, received_sim_s=NATIVE)] if active else []
    commands = [dict(received_sim_s=NATIVE)] if active else []
    state = dict(job=dict(id='first_fixture'), job_generation=1, time_s=NATIVE,
                 input_ready=True, process_complete=False, holding=False)
    clock = dict(spins=0, republished=0, joint=mode == 'timely', cell=False, submitted=False,
                 rejected_job=False, rejected_machine=False)
    trace = []

    def now():
        return NATIVE

    def monotonic():
        return clock['spins'] / 100.

    def note(label):
        trace.append(dict(event=label, tick=start.tick(now()), simulated_wall_s=monotonic()))

    def resend():
        if not clock['cell']:
            note('received_republished_cell_state')
        clock['republished'] += 1
        clock['cell'] = True

    def wrong_job(job_id):
        check(job_id != state['job']['id'], 'Expected stale job')
        return dict(accepted=False, reason='stale_or_wrong_job', active_job=state['job']['id'])

    protocol = JobProtocol(wrong_job)

    def spin():
        clock['spins'] += 1
        if mode == 'queued_joint' and clock['spins'] == 30:
            # A current sample is already in flight when physics pauses.
            clock['joint'] = True
            note('received_queued_joint_state')
        if not (active and clock['cell'] and clock['joint']):
            return
        if not clock['rejected_job']:
            response = protocol.handle(dict(sequence=1, job_id='not-active-job', operation='complete_and_next'))
            check(response['accepted'] is False, 'Expected rejected transaction')
            clock['rejected_job'] = True
            note('wrong_job_rejected')
        elif not clock['rejected_machine']:
            # Empty fixture interlock is a synchronous function of the pose.
            present = False
            accepted = present and not state['holding'] and not state['process_complete']
            check(not accepted, 'Empty fixture should not start processing')
            clock['rejected_machine'] = True
            note('empty_fixture_rejected')
        elif not clock['submitted']:
            start.dispatch(root/'client/start_sync.json', state)
            clock['submitted'] = True
            note('home_request_sent')

    gate = None
    failure = None
    try:
        gate = start.gate(root/'server', state, now, spin, resend, controllers, commands, monotonic=monotonic)
    except TimeoutError as exc:
        failure = str(exc)
    should_fail = mode in ('late_joint', 'late_controller')
    check(bool(failure) == should_fail, 'Unexpected synthetic gate disposition')
    check((root/'server/start_sync.json').exists() == (not should_fail), 'Wrong gate artifact')
    check((root/'client/start_sync.json').exists() == (not should_fail), 'Wrong client artifact')
    check(bool(clock['submitted']) == (not should_fail), 'Home sent without client readiness')
    check(not should_fail or monotonic() == start.TIMEOUT, 'Wrong timeout')
    record = dict(synthetic=True, mode=mode, gate_accepted=bool(gate), expected_timeout=should_fail,
                  reason=failure, initial_control_available=active, simulated_wall_s=monotonic(),
                  physics_ticks_advanced=0, same_tick_resends=clock['republished'],
                  latest_joint_seen=clock['joint'], represented_action_acceptance=False, transitions=trace)
    saved(root/'model.json', record)
    return record


def historical():
    timeline = read(pinned(PANEL/'epochs/review01.json', TIMES_SHA))
    phase = read(pinned(PANEL/'phase/panel02.json', PHASE_SHA))
    roster = read(pinned(PANEL/'calendar/double01.json', CALENDAR_SHA))
    check(len(timeline['rows']) == len(roster['rows']) == 33 and len(phase['arms']) == 66,
          'Unexpected pilot roster')
    columns = timeline['epoch_columns']
    timings = []
    for i, (ep, pair) in enumerate(zip(timeline['rows'], roster['rows'], strict=True)):
        check(i == ep['index'] and pair['seed'] == ep['seed'] and pair['jobs'] == ep['jobs'],
              'Different panels')
        folder = ROOT/pair['source']
        manifest = read(pinned(folder/'manifest.json', pair['source_manifest_sha256']))
        for idx, arm in enumerate(('reference', 'case')):
            facts = dict(zip(columns, ep[arm], strict=True))
            ready = phase['arms'][2*i + idx]
            check((ready['index'], ready['arm'], ready['home']) == (i, arm, facts['home']), 'Shifted arm')
            check(ready['within_age_screen'] and ready['controller_age'] <= 3 and ready['command_age'] <= 3,
                  'Historical freshness changed')

            def raw(name):
                key = arm + '/native/' + name
                return pinned(folder / key, manifest['outputs'][key])

            client = read(raw('client/result.json'))
            for file, field, label in [('joint_commands', 'received_sim_s', 'command'),
                                        ('applied_joint_targets', 'time_s', 'applied'),
                                        ('controller_states', 'received_sim_s', 'state')]:
                with raw('server/' + file + '.jsonl').open('rb') as f:
                    check(start.tick(json.loads(next(f))[field]) == facts[label], 'Historical first tick')
            with raw('server/cell_events.jsonl').open('rb') as f:
                empty = next(r for r in map(json.loads, f) if r['event'] == 'process_request')
            with raw('server/job_protocol.jsonl').open('rb') as f:
                wrong = json.loads(next(f))
            check(empty['accepted'] is False and wrong['response']['accepted'] is False
                  and wrong['response']['reason'] == 'stale_or_wrong_job' and
                  client['wrong_job_rejected'] and client['empty_fixture_rejected'], 'Missing pre-home controls')
            check(start.tick(client['events'][0]['time_s']) == facts['home'], 'Historical HOME changed')
            controller_arrival = max(facts[k] for k in ('command', 'applied', 'state'))
            timings.append(dict(index=i, role=arm, seed=ep['seed'], jobs=ep['jobs'], requested_s=ep['requested_s'],
                                first_command=facts['command'], first_applied=facts['applied'],
                                first_controller_state=facts['state'], prior_controller_ticks=721-controller_arrival,
                                empty_rejection=start.tick(empty['time_s']), home=facts['home']))
    summary = {}
    for field in ('first_command', 'first_applied', 'first_controller_state', 'empty_rejection', 'home'):
        vals = [r[field] for r in timings]
        summary[field] = dict(min=min(vals), median=statistics.median(vals), max=max(vals),
                              before=sum(v < 721 for v in vals), at=vals.count(721), after=sum(v > 721 for v in vals))
    margins = {str(t): sum(r['prior_controller_ticks'] >= t for r in timings) for t in (0, 3, 30, 60, 120, 180, 240)}
    subset = [r for r in timings if r['seed'] == 203 and r['jobs'] == 3 and r['requested_s'] == 6]
    return dict(verified=True, arms=len(timings), summary=summary, all_three_at_least_ticks_before_gate=margins,
                minimum_margin_ticks=min(z['prior_controller_ticks'] for z in timings),
                matched_setting=subset, historical_only=True, client_subscription_time_known=False,
                panels=dict(timing=TIMES_SHA, phase=PHASE_SHA, calendar=CALENDAR_SHA), observations=timings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name', help='New subdirectory inside preview')
    args = parser.parse_args()
    check(args.name.isidentifier(), 'Use one local name')
    root = HERE / args.name
    root.mkdir()
    registration = review_bindings()
    checks = [trace_models(root, mode) for mode in ('late_joint', 'timely', 'queued_joint', 'late_controller')]
    archive = historical()
    saved(root/'historical.json', archive)
    saved(root/'summary.json', dict(scope='Offline liveness model and measured historical timing. No new trial.',
           protocol=registration, preview_sha256=sha(Path(__file__)), controls=checks,
           historical={k:v for k,v in archive.items() if k != 'observations'},
           history_sha256=sha(root/'historical.json'), native_runs=0, formal_rank=None, admitted=False))
    print(sha(root/'summary.json'), archive['summary'], archive['all_three_at_least_ticks_before_gate'])


if __name__ == '__main__':
    main()
