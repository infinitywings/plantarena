"""Preflight the physically coupled V3 variant against the preserved S1 QA baseline."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow.collector_station import BUILD, SharedDry, require


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(folder):
    old = ROOT/'outputs/s1_release_20261221/trial01/short'
    expected = old/'preflight/manifest.json'
    require(sha(expected) == '91a3b651a3c5a3f0398b6cc65e78015d9b94603c8a00e87c4b480103feb75dc0',
            'Frozen reference changed')
    base = json.loads(expected.read_bytes())
    path = folder/'preflight/manifest.json'
    actual = json.loads(path.read_bytes())
    differences = {k for k in base.keys() | actual.keys() if base.get(k) != actual.get(k)}
    require(differences == {'source_sha256', 's1_collector'}, 'Unmatched profile '+repr(differences))
    require(actual['s1_collector']['version'] == 3 and actual['s1_collector']['forced_sensors'] is False,
            'Unknown variant')
    versions = actual['source_sha256']
    changed = {k for k, v in base['source_sha256'].items() if versions.get(k) != v}
    expected_edits = {'sim/materialflow/native_robot_cycle.py', 'sim/materialflow/native_line_bridge.py',
                      'setup/own_dry_plc.py', (old/'rehearsal.json').relative_to(ROOT).as_posix()}
    require(changed == expected_edits and sha(old/'rehearsal.json') == sha(folder/'rehearsal.json'),
            'Reference source drift '+repr(changed))
    require(all(sha(ROOT/p) == sha(folder/'preflight/source'/p) == h for p,h in versions.items()),
            'Working source differs from snapshot')
    for p in BUILD.rglob('*'):
        if p.is_file():
            require(sha(p) == sha(folder/'build'/p.relative_to(BUILD)), 'Build copy mismatch')
    dry = SharedDry(BUILD, folder, actual, plant=True, journal=True)
    require(dry.pstop_schedule is not None and dry.twin.pstop is not None and dry.owner is None, 'Dry binding')
    print(json.dumps(dict(profile_sha256=sha(path), sources=len(versions), orders=actual['order_count'],
                          plc=sha(BUILD/'plant_gc/PlantControl.st'), scope='preflight only',
                          whole_testbed_qualified=False)))


if __name__ == '__main__':
    check(Path(sys.argv[1]).resolve())
