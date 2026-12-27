"""Check the source bytes used by the guarded S1 rehearsal. No in-place rewriting."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
EVIDENCE=ROOT/'docs/evidence/plantarena-qa-20261221'
GUARD=ROOT/'docs/evidence/plantarena-v1-20261221'


def recover(blob,pin):
    if hashlib.sha256(blob).hexdigest()==pin['sha256']:
        return blob
    if pin['endings'] not in ('lf','crlf') or b'\x00' in blob:
        raise ValueError('Unexpected source format')
    normalized=blob.replace(b'\r\n',b'\n')
    if pin['endings']=='crlf':
        normalized=normalized.replace(b'\n',b'\r\n')
    if hashlib.sha256(normalized).hexdigest()!=pin['sha256']:
        raise ValueError('Content differs beyond line endings')
    return normalized


def inspect(root,git_head=False,export=None,revision='quality'):
    if revision not in ('quality','guarded'):
        raise ValueError('Unknown experiment')
    historical=revision=='guarded'
    pins=json.loads(((GUARD if historical else EVIDENCE)/'source-pins.json').read_bytes())
    ref='5c7b44c68b67bc8848b7d5a8cfe447d84bda1d50' if historical else 'HEAD'
    if export:
        export=export.resolve()
        export.mkdir(parents=True,exist_ok=False)
    reconstructed=[]
    for name,pin in pins.items():
        path=(root/name).resolve()
        if not path.is_relative_to(root) or ':' in name:
            raise ValueError('Invalid pinned name')
        raw=(subprocess.check_output(['git','show',ref+':'+name],cwd=root) if git_head else path.read_bytes())
        try:
            verified=recover(raw,pin)
        except ValueError as error:
            raise ValueError(name+' differs from experiment') from error
        if verified!=raw:
            reconstructed.append(name)
        if export:
            dst=(export/name).resolve()
            if not dst.is_relative_to(export):
                raise ValueError('Invalid export path')
            dst.parent.mkdir(parents=True,exist_ok=True)
            with dst.open('xb') as stream:
                stream.write(verified)
    return dict(mode='git' if git_head else 'checkout',source_revision=revision,git_ref=ref if git_head else None,
                checked=len(pins),exact=len(pins)-len(reconstructed),
                line_endings_only=reconstructed,ready_for_raw_hash_checks=not reconstructed,
                export=str(export) if export else None)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--git-head',action='store_true',help='Inspect Git objects for the selected revision')
    ap.add_argument('--revision',choices=['quality','guarded'],default='quality')
    ap.add_argument('--export',type=Path,help='Write exact pinned sources into a new directory, no in-place edits')
    args=ap.parse_args()
    result=inspect(ROOT,args.git_head,args.export,args.revision)
    print(json.dumps(result,indent=2))
