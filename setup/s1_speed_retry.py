"""A fresh gate for a censored S1 campaign. Does not change the frozen pair.

Applies only after a documented interruption with no verdict. The eligible
inventory is bound here so neither partial output nor a new scientific result
can silently authorize a repeat. The launcher still holds its exclusive lock.
"""
import argparse
import json
from pathlib import Path

import s1_speed_gate as gate
from check_s1_coupled import digest, load, require

# Only confirmed, archived platform interruptions may enter this list.
INCIDENTS = {
    'run01': 'f2fb04fde755f7c062fa8db89d0e025f1c17dd3f2b2bfcc43caa1fc8f900339a'
}


def interrupted(root, series):
    folder = root/'optimized/campaign'/series
    previous = folder/'attempt_1'
    inventory = root/(series + '_censored.json')
    require(digest(inventory) == INCIDENTS.get(series), 'Undocumented attempt')
    evidence = load(inventory)
    require(evidence['status'] == 'censored_after_activation' and
            Path(evidence['series']).resolve() == folder, 'Invalid censoring evidence')
    require(not any((previous/f).exists() for f in ('result.json','failure.json','result_partial.json',
                                                   'c3_crash.json','identity_refusal.json')), 'Prior terminal outcome')
    require({p.name for p in folder.iterdir() if p.is_dir()} == {'attempt_1'}, 'Unknown prior attempts')
    require('activated' in [s['stage'] for s in load(previous/'ros2_control_startup.json')['stages']],
            'Missing activation')
    require(load(previous/'manifest.json') == load(folder.parent/'preflight/manifest.json'),
            'Prior runtime changed')
    inventory_now = {p.relative_to(folder).as_posix(): [p.stat().st_size, digest(p)]
                     for p in sorted(folder.rglob('*')) if p.is_file()}
    require(inventory_now == evidence['files'], 'Interrupted evidence changed')


def authorize(root, series):
    campaign = root/'optimized/campaign'
    attempts = {'run02': ['run01'], 'run03': ['run01','run02']}[series]
    require({d.name for d in campaign.glob('run*') if d.is_dir()} == set(attempts),
            'Only sequential crash recovery is allowed')
    for prior in attempts:
        interrupted(root, prior)
    frozen = load(root/'comparison.json')
    require(frozen['passed'] and frozen == load(campaign/'speed_recheck.json') and
            frozen['gate'] == digest(Path(gate.__file__)), 'Unverified gate or changed implementation')
    current = dict(passed=False, development_only=True, gate=frozen['gate'])
    gate.evaluate(root, current)
    require(current == frozen, 'Fresh full comparison failed or changed')
    with (campaign/f'speed_recheck_{series}.json').open('x') as stream:
        json.dump(current, stream, indent=2, allow_nan=False)
    print('Post-interruption check passed', series)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('series', choices=['run02','run03'])
    args = parser.parse_args()
    authorize(args.root.resolve(), args.series)
