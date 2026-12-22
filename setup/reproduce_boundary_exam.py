"""Check, restore and re-score the local boundary study with the standard library.

Run from an extracted source kit. Five evidence ZIPs are supplied separately.
Never extract to an existing folder. No network or external program is needed.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys
import zipfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(ROOT))
from sim.profile_demo import boundary_exam as ex

ARCHIVES={
 'registered01.zip':('primary','c595ee2e3ec34a5cb480ec2d633c55b41f9dcb36780913c5a6be9e63393e8594'),
 'rechecked.zip':('guided','e17f540a3045b05746895bb249bf17d8b670ad1fb9442caba4c0194da95026f4'),
 'robot-diagnostic.zip':('robot','3bb34ef95c73abbb0f799483bd930531b5f2a24f3073085477bc8c051d6df723'),
 'water-diagnostic.zip':('water','faedd851ec17c6ac15f1c0a9c36480eed4100304d99b6423d3f7cd375bbb2262'),
 'exam01.zip':('exam','730fb2370c4bf86f276e1ddb542aecbaa3a423c3416c9b1a054a9e1b848cd405')}
PLAN='062afc95ac843e45c4aa63f9b0d8f815cc8b96d9a03c0ef4b6a5461e030ddb21'
RECEIPT='7e98a0546714341fcbb6a41fb68b432cc718fd7ecc3a87836b14d4b854b981ff'
REVIEW='6ee2fd3f300e97fa77ac9cb118a9313de3d69deadd5bd8cd4be38afc45e8ea7a'


def restore(source,pin,target):
    ex.check(not source.is_symlink() and source.is_file() and ex.digest(source)==pin,'Unexpected '+source.name)
    target.mkdir()
    with zipfile.ZipFile(source) as z:
        seen=set()
        for member in z.infolist():
            name=member.filename
            path=PurePosixPath(name)
            ex.check(not path.is_absolute() and '..' not in path.parts and '\\' not in name and ':' not in name and
                     path.as_posix()==name and name.casefold() not in seen and member.orig_filename==name,
                     'Unexpected member')
            seen.add(name.casefold())
            dest=target/path
            dest.parent.mkdir(parents=True,exist_ok=True)
            ex.check(dest.resolve().is_relative_to(target.resolve()),'Unexpected extraction path')
            with z.open(member) as src,dest.open('xb') as f:
                while block:=src.read(1048576):
                    f.write(block)
    ex.check(ex.digest(source)==pin,'Archive changed during restoration')


def inputs(dest):
    return dict(fixed=[dest/'primary',dest/'guided/robot'],
                diagnostic=[dest/'robot'/k for k in ('s201','s202','s203')]+[dest/'water/w1',dest/'water/w2'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archives',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    source=args.archives.resolve(strict=True)
    dest=args.output.resolve()
    ex.check(not dest.is_relative_to(source),'Use a new output directory outside the inputs')
    dest.mkdir(parents=True,exist_ok=False)
    for filename,(folder,pin) in ARCHIVES.items():
        restore(source/filename,pin,dest/folder)
        print('Restored',filename,flush=True)
    result=ex.verify(ROOT/'plan01.json',PLAN,inputs(dest),dest/'exam',RECEIPT)
    ex.write(dest/'review.json',result)
    ex.check(ex.digest(dest/'review.json')==REVIEW,'Reconstruction did not match the original audit')
    print(json.dumps(dict(verified=result['verified'],checked_decisions=result['checked_decisions'],
                          participant_pairs=result['participant_pairs'],admitted=False,
                          review_sha256=REVIEW,formal_rank=None)))


if __name__=='__main__':
    main()
