"""Recheck the 6,430 s material path using only the six archived segments.

Run from a checkout with Python 3.12 -I -S -B. This script does not launch
the simulator, read the live acquisition or modify a checkpoint. Output on
stdout is a compact review. Temporary storage is needed for two short tails.
"""
from __future__ import annotations
from pathlib import Path
import sys
import tempfile
import shutil
import json
import hashlib
import zipfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from review_second_charge import audit, upstream, require

SUFFIX=(
    ('rows51601-62000.csv',108517966,'824a285000e4555f353651bf00452fa8d9a2d49198ea5e04c158a6375b1f4e24'),
    ('rows62001-64300.csv',24224842,'01b2084023acddfd9d7986d32068c4f14238c1a55451bc67624b33512b509924'))
OBSERVED=upstream.OBSERVED
PIN='ec6253544ea6b8fe143fca3d613f414fa64c9743d5ae4801412d691cdd09ec16'
REPORT='04a41409848ed653ef21ed3ce4ba49f0a35d2a1e6af57d8720530c17496b90e6'


def extension(stream):
    for member,size,pin in SUFFIX:
        path=OBSERVED/Path(member).with_suffix('.zip')
        require(upstream.file_digest(path)==pin,'Unexpected charge segment')
        with zipfile.ZipFile(path) as z:
            require(z.namelist()==[member] and z.getinfo(member).file_size==size,'Unexpected extent')
            with z.open(member) as src:
                shutil.copyfileobj(src,stream,1024*1024)


def replay():
    original=OBSERVED/'charge10.json'
    require(upstream.file_digest(original)==REPORT,'Changed owner comparison')
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'extension.zip'
        with zipfile.ZipFile(path,'x') as archive:
            with archive.open(zipfile.ZipInfo('rows51601-64300.csv',(2026,12,22,0,0,0)),'w') as stream:
                extension(stream)
        actual=audit('live05-prefix10.json',PIN,path,upstream.file_digest(path))
    expected=json.loads(original.read_bytes())
    require(expected['suffix_sha256'] is None and actual['suffix_sha256'],'Unexpected storage role')
    # Only the temporary container has a different transport digest.
    actual['suffix_sha256']=None
    actual['reader_sha256']=hashlib.sha256((HERE/'review_second_charge.py').read_bytes().replace(
                                               b'\r\n',b'\n')).hexdigest()
    require(json.dumps(actual,sort_keys=True,allow_nan=False)==json.dumps(expected,sort_keys=True,allow_nan=False),
            'Reconstruction differs from recorded ledger')
    return dict(archive_reproduced=True,checkpoint_sha256=PIN,comparison_sha256=REPORT,rows=actual['rows'],
                observed={k:v for k,v in actual.items() if k.startswith('both_')},failed_checks=actual['failed_checks'],
                verified=False,admitted=False,formal_rank=None,whole_testbed_qualified=False)


if __name__=='__main__':
    print(json.dumps(replay(),allow_nan=False,indent=2))
