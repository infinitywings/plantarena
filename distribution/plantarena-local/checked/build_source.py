"""Build an allowlisted source export. No wheel, native binary or acquisition leaves the checkout."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import zipfile


HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
BASE=HERE.parent
DEP=ROOT/'outputs/plantarena_offline_20261221'
RUNTIME=ROOT/'outputs/plantarena_plc_20261221'
VERSION='plantarena.checked.source.v1'
ENGINE='2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
PINS={
    'requirements-win-py312.lock':(BASE/'requirements-win-py312.lock','c37ed8660f864a0c6d8ddedb49dfe103c6422300a2ab5994fcef29d0f7772cf5'),
    'wheels-win-py312.json':(BASE/'offline/wheels-win-py312.json','78cfe8bfd9322f00091283679b3de7fb819545f5023221d25d6f7cd6a7d83c34'),
    'notices/notice-index.json':(DEP/'notices-02/notice-index.json','c486354cbecc59c91d00f1945fdacd92ecf356ddae5d7578d3e78813c0033652'),
    'notices/third-party-notices.txt':(DEP/'notices-02/third-party-notices.txt','38d2296647762de3a9b0ae5e76859fa4c431e834bf5dc365307a90f9d89d9908'),
    'notices/EPANET-v2.2/LICENSE':(RUNTIME/'epanet_sources/v2.2/LICENSE','f1220870f3cefa06b61e8b6fa6d70adee45c71938418279438853402c8aaec25'),
    'notices/EPANET-v2.2/AUTHORS':(RUNTIME/'epanet_sources/v2.2/AUTHORS','ee2be137bdc9c03e0b0c18fac5370e8f8fd8d1482806c68844740eafcce4df01'),
    'notices/EPANET-v2.3/LICENSE':(RUNTIME/'limit01/diagnostic/LICENSE','5eb3c40beb6ee076bc006c70878b924e068434cc971abb137553b3b05064f00d'),
    'notices/EPANET-v2.3/AUTHORS':(RUNTIME/'limit01/diagnostic/AUTHORS','f279d25f1df1e23b3c16d3d9adc96e6886f09b9bd4c71099946840031d9700b7'),
}
CHECKED=('checked_study','checked_hydraulics','checked_hydraulic_review','checked_service')
HELPERS=('plantarena.py','install_dependencies.py','provision_engine.py','START_HERE.md')


def check(ok,reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned(path,h):
    check(not path.is_symlink() and path.is_file() and path.resolve().is_relative_to(ROOT),
          'Missing source or indirect path '+path.name)
    raw=path.read_bytes()
    check(sha(raw)==h,'Pin mismatch '+path.name)
    return raw


def verify_licenses(assets):
    """Match every recorded notice byte against the selected original wheels."""
    wheels=json.loads(assets['wheels-win-py312.json'])
    notices=json.loads(assets['notices/notice-index.json'])
    check(len(wheels)==len(notices)==24,'Dependency count drift')
    expected=bytearray()
    count=0
    for item,record in zip(wheels,notices,strict=True):
        filename=item['url'].rsplit('/',1)[-1]
        path=DEP/'wheels'/filename
        check(path.name==filename and path.parent==DEP/'wheels' and path.stat().st_size==item['size'],
              'Wheel member changed')
        pinned(path,item['sha256'])
        check(item['sha256']==record['wheel_sha256'] and item['name']==record['name'] and record['notices'],
              'Incomplete dependency notices')
        with zipfile.ZipFile(path) as wheel:
            for note in record['notices']:
                content=wheel.read(note['path'])
                check(len(content)==note['bytes'] and sha(content)==note['sha256'],'License text drift')
                expected.extend(f"\n\n===== {filename} / {note['path']} =====\n\n".encode())
                expected.extend(content)
                count+=1
    check(count==54 and bytes(expected)==assets['notices/third-party-notices.txt'],'Missing notices')
    return count


def collect():
    pins=json.loads((HERE/'sources.lock.json').read_bytes())
    check(set(pins['checked'])=={f'sim/profile_demo/{name}.py' for name in CHECKED} and
          len(pins['legacy'])==30 and set(pins['launcher'])==set(HELPERS),'Changed source selection')
    files={key:pinned(path,h) for key,(path,h) in PINS.items()}
    notices=verify_licenses(files)
    for name,h in pins['launcher'].items():
        files[name]=pinned(HERE/name,h)
    for name,h in {**pins['legacy'],**pins['checked']}.items():
        check(name.startswith(('sim/','configs/robot/','docs/research/evaluation-profile-v0.2/')) and
              name.endswith(('.py','.json','.mjs','.ps1')),'Unexpected member')
        files[name]=pinned(ROOT/name,h)
    for name,data in files.items():
        check(PurePosixPath(name).as_posix()==name and '..' not in PurePosixPath(name).parts
              and not name.startswith('/') and ':' not in name and '\\' not in name,
              'Malformed kit name')
        check(not data.startswith((b'MZ',b'PK\x03\x04',b'\x7fELF')),'Binary file in source export')
        data.decode('utf8')
    manifest=dict(version=VERSION,portable=True,native_robot=False,engine_sha256=ENGINE,
                  scope='Guarded water with the separately supplied diagnostic. Recorded handoff only.',
                  external_wheels=24,third_party_notices=notices,
                  build_script_sha256=sha(Path(__file__).read_bytes()),lock_sha256=sha((HERE/'sources.lock.json').read_bytes()),
                  sha256={k:sha(v) for k,v in sorted(files.items())})
    files['sources.json']=(json.dumps(manifest,sort_keys=True,indent=2)+'\n').encode()
    return files


def build(out):
    files=collect()
    out=out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    output=out/'PlantArena-checked-source.zip'
    with zipfile.ZipFile(output,'x') as z:
        for name,data in sorted(files.items()):
            meta=zipfile.ZipInfo(name,(2026,12,22,0,0,0))
            z.writestr(meta,data,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(output) as z:
        check(len(z.namelist())==len(files) and {name:z.read(name) for name in z.namelist()}==files,
              'Export readback drift')
    (out/'sources.json').write_bytes(files['sources.json'])
    result=dict(version=VERSION,bundle=output.name,bytes=output.stat().st_size,bundle_sha256=sha(output.read_bytes()),
                sources_sha256=sha(files['sources.json']),members=len(files),third_party_notices=54,
                wheels_included=0,solver_binaries_included=0,modified_engine_required_separately=True,
                separate_engine_sha256=ENGINE,native_robot=False,admitted=False,formal_rank=None)
    (out/'build.json').write_bytes((json.dumps(result,indent=2)+'\n').encode())
    print(json.dumps(result))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    build(parser.parse_args().output)
