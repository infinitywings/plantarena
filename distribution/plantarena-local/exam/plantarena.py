"""Private offline exam and scheduled studies. Keep this extracted source tree separate from user files."""
import hashlib
import json
import os
from pathlib import Path
import sys

HOME = Path(__file__).resolve().parent
VERSION = 'plantarena.exam.source.v1'
PARENT = 'ec8806de1392afd8a641d5c93eb23f0ebaa46d65d625181b1fd27de929d81a20'
ADDED = ('fixed_study', 'exam_source', 'exam_selector', 'passive_rules', 'passive_readback')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    values = dict(pairs)
    require(len(values) == len(pairs), 'Duplicate source manifest entries')
    return values


def validate():
    """Check all members and reject extra sources before loading any kit module."""
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Use python -I -B plantarena.py.')
    require(sys.version_info[:2] == (3, 12), 'Use the supplied Windows CPython 3.12 environment.')
    marker = HOME / 'sources.json'
    require(marker.is_file() and not marker.is_symlink(), 'Missing or linked source manifest')
    manifest = json.loads(marker.read_bytes(), object_pairs_hook=unique)
    required = {'sim/profile_demo/' + name + '.py' for name in ADDED}
    pins = manifest['sha256']
    require(manifest['version'] == VERSION and manifest['portable'] is True
            and manifest['native_robot'] is False and manifest['parent_sources_sha256'] == PARENT
            and manifest['additions'] == sorted(required) and manifest['replacements'] == ['START_HERE.md', 'plantarena.py']
            and len(pins) == 61 and required <= set(pins), 'Wrong exam source selection')
    require({'plantarena.py', 'install_dependencies.py', 'provision_engine.py',
             'sim/profile_demo/scheduled.py', 'sim/profile_demo/calendar_review.py',
             'sim/profile_demo/bridge.py', 'sim/profile_demo/checked_study.py',
             'sim/profile_demo/completion_report.py', 'sim/profile_demo/checked_service.py',
             'sim/profile_demo/checked_hydraulic_review.py', 'sim/profile_demo/checked_hydraulics.py'} <= set(pins),
            'Missing checked sources')
    found = set()
    for item in HOME.rglob('*'):
        require(not item.is_symlink() and not item.is_junction(), 'Indirect path under kit root')
        if item.is_dir():
            continue
        name = item.relative_to(HOME).as_posix()
        if name == 'sources.json':
            continue
        require(item.is_file() and name in pins, 'Unlisted file. Keep submitted code and results outside the kit.')
        require(hashlib.sha256(item.read_bytes()).hexdigest() == pins[name], 'Changed kit member ' + name)
        found.add(name)
    require(found == set(pins) and not (HOME / 'setup/run_robotcell.py').exists(), 'Missing or unexpected kit member')


def launch():
    try:
        validate()
        os.environ.setdefault('PLANTARENA_EPANET23_DLL', '')
        sys.path.insert(0, str(HOME))
        exam = sys.argv[1:2] == ['exam']
        if exam:
            from sim.profile_demo.fixed_study import main
            name = 'fixed_study'
        else:
            from sim.profile_demo.scheduled import main
            name = 'scheduled'
        entry = Path(sys.modules['sim.profile_demo.' + name].__file__).resolve()
        require(entry == HOME / 'sim/profile_demo' / (name + '.py'), 'Entry point imported outside this kit')
    except (ImportError, ValueError, KeyError, OSError, TypeError) as exc:
        print(json.dumps(dict(status='invalid', detail=str(exc), admitted=False, formal_rank=None)), file=sys.stderr)
        return 2
    return main(sys.argv[2:]) if exam else main(portable=True)


if __name__ == '__main__':
    raise SystemExit(launch())
