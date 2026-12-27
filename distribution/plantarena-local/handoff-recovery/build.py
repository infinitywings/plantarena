"""Build a reproducible CPS service kit from an immutable parent release."""
from hashlib import sha256
import argparse
import json
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = ROOT/'docs/evidence/plantarena-duration-20261222/revised/PlantArena-duration-source.zip'
PARENT = '7db223beeff97c66be3d327f63775c08ca3ecd6c569f68d4365e847520a73cd4'
EXTRA = ('setup/recovery_study.py', *('sim/profile_demo/'+k+'.py' for k in (
    'calendar_brief','handoff_recovery','handoff_recovery_witness','handoff_alarm_witness',
    'recovery_alarms','handoff_recovery_report')))
RENAME = {'START_HERE.md':'WATER.md','sources.json':'water-sources.json'}


def digest(raw):
    return sha256(raw).hexdigest()


def build(target):
    if digest(SOURCE.read_bytes()) != PARENT:
        raise ValueError('Original source kit mismatch')
    with ZipFile(SOURCE) as src:
        files = {RENAME.get(k,k):src.read(k) for k in src.namelist()}
        if len(files)!=114 or src.testzip() is not None:
            raise ValueError('Unexpected parent archive')
    for name in (*EXTRA, 'START_HERE.md','detector.json'):
        path = (ROOT if name in EXTRA else HERE)/name
        raw = path.read_bytes().replace(b'\r\n',b'\n')
        if name in files or path.is_symlink() or b'\0' in raw:
            raise ValueError('Duplicate or invalid addition '+name)
        if name.endswith('.py'):
            compile(raw,name,'exec')
        files[name] = raw
    reg = dict(version='plantarena.handoff_recovery.kit.v1', parent=PARENT,
               files={k:digest(v) for k,v in files.items()},
               includes_simulator=False, includes_recordings=False, admitted=False, formal_rank=None)
    files['sources.json'] = (json.dumps(reg,indent=2,sort_keys=True)+'\n').encode()
    with ZipFile(target,'x') as z:
        for key,data in sorted(files.items()):
            entry = ZipInfo(key,(2026,12,22,0,0,0))
            entry.external_attr = 0o100644 << 16
            z.writestr(entry,data,compress_type=ZIP_DEFLATED,compresslevel=8)
    with ZipFile(target) as z:
        if z.namelist()!=sorted(files) or any(z.read(k)!=v for k,v in files.items()):
            raise ValueError('Archive readback failed')
    return dict(sha256=digest(target.read_bytes()),bytes=target.stat().st_size,members=len(files))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path)
    print(json.dumps(build(parser.parse_args().destination)))
