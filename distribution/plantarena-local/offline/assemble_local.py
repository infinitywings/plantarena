"""Assemble the pinned Windows dev6 components in a local, self-contained directory ZIP.

No downloads or dependency rewriting. This is a local staging aid and not a
license clearance. CPython 3.12 x64, uv and Node 22+ remain prerequisites.
"""
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED, ZipInfo
import argparse
import hashlib
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from pins import verify_files, digest, check, APP, LOCK, APP_SHA

ROOT=HERE.parents[2]
POOL=ROOT/'outputs/plantarena_offline_20261221'
RELEASE=ROOT/'outputs/plantarena_dev6_20261221/build02/release'
EPANET=ROOT/'outputs/plantarena_plc_20261221/epanet_sources/v2.2'
RECORD='778188f0c97b8d4e40555fe2942faba536e6d28105e88faf601633422d8fa143'
README="""# PlantArena Local dev6, Windows x64 offline bundle

Extract the entire ZIP. Use a writable folder and open PowerShell there.
You need 64-bit CPython 3.12, uv and Node.js 22 or newer already installed.
Only run detector modules you trust. The kit does not isolate submitted code.
This bundle includes application-level offline installation and all 24 locked
Python dependency wheels. Use the outer ZIP digest supplied separately.

~~~powershell
$python = 'C:/isaac/python312/python.exe'  # replace with your working CPython 3.12 path
& $python -I -B tools/install_offline.py --release release --wheels wheels --venv .venv
if ($LASTEXITCODE) { throw 'Installation failed' }
$py = '.venv/Scripts/python.exe'
& $py -I -B -m plantarena_local doctor
& $py -I -B -m plantarena_local example --rolling monitor.py
$brief = 'Monitor water delivery from one tank. Customer demand is 14.292 m3/h. I have no tank size yet.'
& $py -I -B -m plantarena_local decimal evaluate --brief $brief --layout level-guard --alternatives --detector monitor.py --output trial
~~~

If Node is not on PATH, set PLANTARENA_NODE to the full path of node.exe.
Use writable TEMP and TMP locations. Keep every trial and choose a fresh output
directory each time. Follow the command guide in release/README.md after the
installation steps above. A completed example can return code 5 with
withheld_numerical. This preserves detector evidence and withholds physical
comparison when the EPANET 2.2 response fails a pressure check. Neither a
successful numerical screen nor a clean doctor result qualifies the testbed.

The application wheel SHA-256 is
775bb1ea6260be398618a63300b799c7beef85ae3f1e8719567a9e899b970ffd.
The notice inventory includes original wheel notices. The EPANET 2.2 release
author list and license accompany them as source references. Local staging
only. No clearance to redistribute third-party materials is inferred.
"""


def contents():
    pins=verify_files(POOL/'wheels',RELEASE)
    record=POOL/'OFFLINE-SHA256SUMS'
    check(digest(record)==RECORD,'Different inventory')
    for line in record.read_text().splitlines():
        h,name=line.split('  ',1)
        p=ROOT/name
        check(p.resolve().is_relative_to(ROOT) and not p.is_symlink() and digest(p)==h,'Changed file '+name)
    items={'START_HERE.md':README.encode('utf8')}
    for filename in ('pins.py','install_offline.py','wheels-win-py312.json'):
        items['tools/'+filename]=(HERE/filename).read_bytes()
    for filename in (APP,LOCK,'README.md','LEGACY.md','SHA256SUMS','sources.json','install.py'):
        items['release/'+filename]=(RELEASE/filename).read_bytes()
    for line in (RELEASE/'SHA256SUMS').read_text().splitlines():
        h, filename = line.split(maxsplit=1)
        check(hashlib.sha256(items['release/'+filename]).hexdigest()==h,'Release content drift')
    for filename in pins:
        items['wheels/'+filename]=(POOL/'wheels'/filename).read_bytes()
    for filename in ('third-party-notices.txt','notice-index.json'):
        items['notices/'+filename]=(POOL/'notices-02'/filename).read_bytes()
    for filename in ('AUTHORS','LICENSE'):
        items['notices/EPANET-v2.2/'+filename]=(EPANET/filename).read_bytes()
    return items


def assemble(path):
    check(path.parent.resolve()==POOL.resolve() and path.suffix=='.zip' and not path.exists(),'New local ZIP only')
    items=contents()
    sums={k:hashlib.sha256(b).hexdigest() for k,b in items.items()}
    items['SHA256SUMS']=''.join(f'{sums[k]}  {k}\n' for k in sorted(sums)).encode()
    with ZipFile(path,'x') as output:
        for k,data in sorted(items.items()):
            info=ZipInfo(k,date_time=(2026,12,22,0,0,0))
            info.create_system=3
            info.external_attr=0o100644<<16
            output.writestr(info,data,compress_type=ZIP_STORED if k.endswith('.whl') else ZIP_DEFLATED)
    with ZipFile(path) as z:
        check(sorted(z.namelist())==sorted(items) and all(z.read(k)==data for k,data in items.items()),'ZIP mismatch')
    return dict(verified=True,application_sha256=APP_SHA,artifact_sha256=digest(path),
                files=len(items),bytes=path.stat().st_size,contents=sums,
                installed_runtime_included=False,redistributed=False,physical_admission=False)


if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('destination',type=Path)
    opts=a.parse_args()
    report=assemble(opts.destination)
    with opts.destination.with_suffix('.json').open('x',encoding='utf8',newline='\n') as f:
        json.dump(report,f,indent=2)
        f.write('\n')
    print(report['artifact_sha256'],report['bytes'])
