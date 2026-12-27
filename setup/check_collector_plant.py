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
    if 'rail' in actual['s1_collector']:
        prior=BUILD.parent/'plant01/short/preflight/manifest.json'
        require(sha(prior)=='76fea51b6e27a55b4ef2fa03499a9f8bf33c5498b98fee135747e0a52f2087b6',
                'Unrecognized baseline')
        historical=json.loads(prior.read_bytes())
        require({k:v for k,v in actual['s1_collector'].items() if k!='rail'}==historical['s1_collector']
                and actual['s1_collector']['rail']['actuator']=='sampled_force_at_com' and
                versions['sim/materialflow/collector_force.py']=='1aaa28573f925e3200b8cc57ea2858e16db43d1149e40688f76d957ee56074bd',
                'Actuator definition drift')
        delta={k for k,v in historical['source_sha256'].items() if v!=versions.get(k)}
        require(delta=={'setup/check_collector_plant.py','setup/launch_collector_plant.ps1',
                'sim/materialflow/collector_station.py','sim/materialflow/native_robot_cycle.py',
                'outputs/plantarena_plc_20261221/plant01/short/rehearsal.json'},
                'Unmatched V3 production changes '+repr(delta))
        revision = actual['s1_collector']['rail']['revision']
        require(type(revision) is int and revision in (1,2), 'Unknown force actuator mode')
        if revision == 2:
            point = BUILD.parent/'plant02/short/preflight/manifest.json'
            require(sha(point)=='10823eb5f8a8bc2c5db2234abdd6440f642722cbf782a56d75b633edac1359ef',
                    'Point control changed')
            baseline = json.loads(point.read_bytes())
            names = baseline['source_sha256']
            replacement = (folder/'rehearsal.json').relative_to(ROOT).as_posix()
            original = 'outputs/plantarena_plc_20261221/plant02/short/rehearsal.json'
            archive = 'docs/evidence/plantarena-bridge-20261222/dwell01/'
            additions = {
                archive+'review.json':'a04ccaef2a6745815c93033849cafc05f8e80765a357194fd02fee4b1ba4f2cd',
                archive+'protocol.json':'e4b97d2f321f4644e4b260bb93a87672a3ce8a89c3f37a0ea7639e3d00aa8dfc',
                'docs/scenarios/S1_BAND_PLAN_20261222_EN.md':'44a1141be040b6e8096f7cc357126bab2539fe1f41cd9970c7d53c47a09cfe44',
                'sim/materialflow/collector_band.py':'bde1e9e6d0dd3334d46f550f3446b628e62c90ea0fe0d2e6cfe21504a203b238',
                replacement:names[original]}
            require(set(versions)-set(names)==set(additions) and set(names)-set(versions)=={original}
                    and all(versions[k]==v for k,v in additions.items()), 'Unexpected band source set')
            altered = {k for k in versions.keys() & names.keys() if versions[k]!=names[k]}
            require(altered=={'setup/check_collector_plant.py','setup/launch_collector_plant.ps1',
                              'sim/materialflow/collector_station.py','sim/materialflow/native_robot_cycle.py'},
                    'Unknown production delta '+repr(altered))
            require(actual['s1_collector']['rail']==dict(baseline['s1_collector']['rail'],
                    revision=2, half_width_m=1e-5, dwell_review=additions[archive+'review.json']),
                    'Unregistered endpoint law')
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
