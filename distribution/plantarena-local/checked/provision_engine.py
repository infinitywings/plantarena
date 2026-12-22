"""Prepare a separate, local-only folder for an already supplied diagnostic library.

No solver is loaded, downloaded or searched for by the helper.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil


HOME=Path(__file__).resolve().parent
ENGINE='2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
NOTICES={
    'LICENSE':'5eb3c40beb6ee076bc006c70878b924e068434cc971abb137553b3b05064f00d',
    'AUTHORS':'f279d25f1df1e23b3c16d3d9adc96e6886f09b9bd4c71099946840031d9700b7'
}


def require(ok,why):
    if not ok:
        raise ValueError(why)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def provision(source,output):
    require(source.is_absolute() and not source.drive.startswith('\\\\') and
            source.suffix.casefold()=='.dll' and source.is_file() and
            not source.is_symlink(),'Provide a local, absolute path to a regular DLL.')
    source=source.resolve(strict=True)
    require(not source.drive.startswith('\\\\') and digest(source)==ENGINE,'Unexpected diagnostic binary.')
    notes=HOME/'notices/EPANET-v2.3'
    require(all(digest(notes/name)==h for name,h in NOTICES.items()),'Missing or altered license or author list.')
    require(not output.exists() and not output.is_symlink() and output.parent.is_dir(),
            'Choose a fresh local output folder with a writable parent.')
    output=output.resolve()
    require(not output.drive.startswith('\\\\') and not output.is_relative_to(HOME),'Keep the engine outside the kit.')
    output.mkdir()
    for name in NOTICES:
        shutil.copyfile(notes/name,output/name)
    dll=output/'epanet23-local-demand.dll'
    shutil.copyfile(source,dll)
    require(digest(source)==digest(dll)==ENGINE,'Copy did not preserve the supplied binary.')
    require(all(digest(output/n)==h for n,h in NOTICES.items()),'Notice copy failed.')
    report=dict(sha256=ENGINE,diagnostic='local_23_demand_1e-5_cfs',official_epanet_release=False,
                base_commit='8a15ba7c7eb216aaa33dcf19b6276149bbc196eb',library=dll.name,
                modified_file='src/hydsolver.c',
                modified_sha256='5dd94bfc3e755629f2511adc53011285316691adf5daf0d3c9fcaec8a4273950',
                change='Demand convergence criterion 1e-5 cfs. Deficit reporting threshold unchanged.',
                scope='Local diagnostic. No field qualification or distribution permission asserted.',
                notices=NOTICES)
    with (output/'DIAGNOSTIC.json').open('x',encoding='utf8',newline='\n') as f:
        json.dump(report,f,indent=2)
        f.write('\n')
    return dict(status='copied',engine=str(dll),sha256=ENGINE,notices=NOTICES,loaded=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    try:
        print(json.dumps(provision(args.source,args.output),indent=2))
    except (ValueError,OSError) as exc:
        parser.exit(2,f'No approved engine copy. {exc}\n')
