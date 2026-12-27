"""Make a deterministic source-only overlay of the reviewed gravity kit."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PARENT = ROOT/'docs/evidence/plantarena-gravity-20261222/revised/PlantArena-gravity-source.zip'
PIN = '68af35e730132ace3598748984b2ca8ce1b1a730481dedba93540752d300b48b'
OVERLAY = (
    'configs/design/elevated_native_duration_v1.json',
    'configs/design/elevated_recovery_extension_v1.json',
    'sim/profile_demo/gravity_duration.py',
    'sim/profile_demo/gravity_duration_physics.py',
    'sim/profile_demo/gravity_duration_witness.py',
    'sim/profile_demo/service_recovery.py',
    'sim/profile_demo/recovery_report.py',
    'sim/profile_demo/layout_request.py',
    'setup/extend_gravity_reference.py',
    'setup/observe_duration.py',
    'setup/evaluate_service.py',
)
RENAME = {'START_HERE.md':'GRAVITY.md','sources.json':'gravity-sources.json'}


def digest(raw):
    return sha256(raw).hexdigest()


def assemble():
    if digest(PARENT.read_bytes()) != PIN:
        raise ValueError('Changed parent kit')
    with ZipFile(PARENT) as archive:
        bundle = {RENAME.get(n,n):archive.read(n) for n in archive.namelist()}
        if len(bundle) != 100 or archive.testzip() is not None:
            raise ValueError('Invalid parent archive')
    for name in (*OVERLAY, 'START_HERE.md', 'example.json'):
        path = (ROOT if name in OVERLAY else HERE)/name
        data = path.read_bytes().replace(b'\r\n', b'\n')
        if name in bundle or path.is_symlink() or not data or b'\0' in data:
            raise ValueError('Unexpected source '+name)
        if name.endswith('.py'):
            compile(data, name, 'exec')
        if name.endswith('.json'):
            json.loads(data)
        bundle[name] = data
    meta = dict(version='plantarena.duration.kit.v1.1', parent_sha256=PIN,
                files={k:digest(v) for k,v in bundle.items()}, admitted=False, formal_rank=None)
    bundle['sources.json'] = (json.dumps(meta, sort_keys=True, indent=2)+'\n').encode()
    return bundle


def build(target):
    data = assemble()
    with ZipFile(target, 'x') as archive:
        for name, body in sorted(data.items()):
            entry = ZipInfo(name, (2026,12,22,0,0,0))
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, body, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(target) as archive:
        if archive.namelist() != sorted(data) or any(archive.read(k)!=v for k,v in data.items()):
            raise ValueError('Source readback failed')
    return dict(sha256=digest(target.read_bytes()), members=len(data), bytes=target.stat().st_size)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', type=Path)
    print(json.dumps(build(parser.parse_args().target)))
