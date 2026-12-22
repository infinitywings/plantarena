"""Verify or reconstruct the 128 exact production inputs outside the running simulation.

Only reads Git blobs and five reviewed local source artifacts. Never executes
the restored tree. No network, worktree creation or checkout modification.
"""
import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import subprocess

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT/'docs/evidence/plantarena-band-20261222'
PIN = '94ed90d23d113e8fe8ca313db26e95b1bb09e4e261c4ae3691ec4a6e7bdfd9c0'
MANIFEST = 'c5f20e8539bd237e91e58875a99c798ffed6bdfef52d13c35833e6422f1d2318'


def check(value, label):
    if not value:
        raise ValueError(label)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def path_name(name):
    p = PurePosixPath(name)
    check(p.as_posix() == name and not p.is_absolute() and '..' not in p.parts and p.name and
          not set(name).intersection(':\r\n\\') and '.git' not in p.parts, 'Invalid source path')
    return name


def transform(data, mode):
    if mode == 'exact':
        return data
    check(mode == 'crlf' and b'\r' not in data and b'\0' not in data and b'\n' in data, 'Invalid text mode')
    return data.replace(b'\n', b'\r\n')


def inputs(evidence=EVIDENCE):
    index = (evidence/'sources.json').read_bytes()
    check(sha(index)==PIN, 'Source map changed')
    plan = json.loads(index)
    raw = (evidence/'manifest.json').read_bytes()
    preflight = (evidence/'preflight_only.json').read_bytes()
    check(sha(raw)==MANIFEST==plan['manifest_sha256'] and sha(preflight)==plan['preflight_sha256']
          and json.loads(preflight)==dict(manifest_sha256=MANIFEST,simulation_started=False), 'Wrong snapshot')
    entries = json.loads(raw)['source_sha256']
    tracked, derived = plan['git_modes'],plan['generated']
    check(len(entries)==128 and len(tracked)==123 and len(derived)==5 and not tracked.keys()&derived.keys()
          and set(entries)==tracked.keys()|derived.keys() and len({k.casefold() for k in entries})==128,
          'Ambiguous source selection')
    names = [path_name(k) for k in tracked]
    command = ['git','--no-replace-objects','cat-file','--batch']
    body = ''.join(plan['git']+':'+k+'\n' for k in names).encode()
    proc = subprocess.run(command,input=body,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=90)
    check(proc.returncode==0, 'Full Git history including the registered source commit is required')
    response = io.BytesIO(proc.stdout)
    restored = {}
    for name in names:
        header = response.readline().split()
        check(len(header)==3 and header[1]==b'blob', 'Missing registered Git file '+name)
        data = response.read(int(header[2]))
        check(response.read(1)==b'\n', 'Truncated Git blob')
        restored[name] = transform(data,tracked[name])
    check(not response.read(1), 'Unexpected Git output')
    for name, path in derived.items():
        check(path_name(path)=='generated/'+path_name(name),'Mismatched generated source')
        f = evidence/path
        check(f.resolve().is_relative_to(evidence.resolve()) and not f.is_symlink(), 'External input')
        restored[name] = f.read_bytes()
    check({k:sha(v) for k,v in restored.items()}==entries, 'Reconstructed source hashes differ')
    contents = {'source/'+k:v for k,v in restored.items()}
    contents.update({'manifest.json':raw, 'preflight_only.json':preflight})
    return contents, dict(exact_inputs=128,git=plan['git'],git_modes=dict(Counter(tracked.values())),
                          generated=len(derived),source_bytes=sum(map(len,restored.values())),
                          plan_sha256=PIN,manifest_sha256=MANIFEST,simulation_started=False,
                          native_runtime_installed=False,whole_testbed_qualified=False)


def inspect(directory, expected):
    filemap = {}
    for item in directory.rglob('*'):
        check(not item.is_symlink() and item.resolve().is_relative_to(directory.resolve()), 'Indirect path')
        if item.is_file():
            filemap[item.relative_to(directory).as_posix()] = sha(item.read_bytes())
    check(filemap=={k:sha(v) for k,v in expected.items()},'Missing, extra or altered source evidence')
    return sha(json.dumps(filemap,sort_keys=True,separators=(',',':')).encode())


def restore(directory, content):
    directory.mkdir(parents=True,exist_ok=False)
    for name,data in content.items():
        dest=directory/path_name(name)
        dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open('xb') as out:
            out.write(data)
    return inspect(directory,content)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--restore',type=Path,help='Write a new directory and check every restored file')
    mode.add_argument('--verify',type=Path,help='Reread a previously reconstructed directory')
    parser.add_argument('--receipt',type=Path,help='Optional fresh JSON file outside the restored directory')
    args=parser.parse_args()
    directory=(args.restore or args.verify).resolve()
    if args.receipt:
        check(not args.receipt.resolve().is_relative_to(directory),'Keep the receipt outside the snapshot')
    contents, report=inputs()
    report.update(inventory_sha256=(restore if args.restore else inspect)(directory,contents),
                  reader_sha256=sha(Path(__file__).read_bytes()),verified=True)
    if args.receipt:
        with args.receipt.open('x',encoding='utf8',newline='\n') as f:
            json.dump(report,f,indent=2)
            f.write('\n')
    print(json.dumps(report))


if __name__=='__main__':
    main()
