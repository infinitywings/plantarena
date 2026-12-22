"""Private checked-study source launcher. Use python -I -B plantarena.py."""
import hashlib
import json
import os
from pathlib import Path
import sys


HOME=Path(__file__).resolve().parent
KIT='plantarena.checked.source.v1'
ENV='PLANTARENA_EPANET23_DLL'


def digest(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def check(ok,reason):
    if not ok:
        raise ValueError(reason)


def validate():
    """Review the installed files before any local study imports."""
    check(sys.flags.isolated and sys.dont_write_bytecode,'Run with python -I -B.')
    manifest=json.loads((HOME/'sources.json').read_bytes())
    check(manifest['version']==KIT and manifest['portable'] is True and
          manifest['native_robot'] is False,'Unexpected release scope')
    members=manifest['sha256']
    check(all(name in members for name in ['plantarena.py','install_dependencies.py',
          'sim/profile_demo/checked_study.py','sim/profile_demo/checked_hydraulics.py',
          'sim/profile_demo/checked_hydraulic_review.py','sim/profile_demo/checked_service.py']),
          'Required source absent from manifest')
    for name,h in members.items():
        file=HOME/name
        check(not file.is_symlink() and file.resolve().is_relative_to(HOME) and file.is_file()
              and digest(file)==h,'Changed or missing kit member '+name)
    for file in HOME.rglob('*'):
        check(not file.is_symlink() and not file.is_junction(),'Indirect path under kit root.')
        if file.is_file() and file.suffix.lower() in ('.py','.pyc','.pyd','.so','.dll','.exe','.ps1','.mjs'):
            check(file.relative_to(HOME).as_posix() in members,
                  'Unlisted executable source. Keep studies and user modules outside the extracted kit.')
    check(not (HOME/'setup/run_robotcell.py').exists(),'Portable mode cannot include the native robot launcher.')
    return manifest


def main():
    try:
        validate()
        # Refuse implicit archive resolution in a relocated source export.
        os.environ.setdefault(ENV,'')
        sys.path.insert(0,str(HOME))
        from sim.profile_demo import checked_study
        check(Path(checked_study.__file__).resolve()==HOME/'sim/profile_demo/checked_study.py',
              'Checked study was imported outside this kit.')
    except (ValueError,OSError,ImportError,TypeError,KeyError) as exc:
        print(json.dumps(dict(status='error',error=str(exc),formal_rank=None)),file=sys.stderr)
        return 2
    return checked_study.main(portable=True)


if __name__=='__main__':
    raise SystemExit(main())
