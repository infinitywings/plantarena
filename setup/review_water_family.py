"""Recompute a folder of water-family evidence using only the Python standard library."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sim.profile_demo import family_contrasts, family_portable


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path,help='Directory containing receipt.json and plan.json')
    parser.add_argument('--receipt-sha256',required=True,help='Independently recorded receipt digest')
    parser.add_argument('--output',type=Path,help='Optional new JSON file outside the results folder')
    parser.add_argument('--contrasts',type=Path,help='Optional separate JSON for the 32+8 registered study')
    args=parser.parse_args()
    destinations=[p.resolve() for p in (args.output,args.contrasts) if p]
    if len(set(destinations))!=len(destinations) or any(
            p.is_relative_to(args.folder.resolve()) or p.exists() for p in destinations):
        parser.error('Use separate new files outside the results folder.')
    try:
        report=family_portable.verify(args.folder,args.receipt_sha256)
        if args.contrasts:
            if not report['verified'] or not family_portable.read(args.folder/'plan.json')['registered']:
                raise ValueError('Contrasts require a complete registered 32+8 study')
            summary=args.folder/'summary.json'
            checked=family_portable.read(args.folder/'receipt.json')['files']['summary.json']
            analysis=family_contrasts.analyze(family_portable.read(summary))
            if (family_portable.digest(summary)!=checked or
                    family_portable.digest(args.folder/'receipt.json')!=args.receipt_sha256):
                raise ValueError('Evidence changed during analysis')
            with args.contrasts.open('x',encoding='utf-8') as f:
                json.dump(analysis,f,indent=2,allow_nan=False)
                f.write('\n')
        if args.output:
            with args.output.open('x',encoding='utf-8') as f:
                json.dump(report,f,indent=2,allow_nan=False)
                f.write('\n')
        print(json.dumps({k:v for k,v in report.items() if k!='rows'},allow_nan=False))
        return 0 if report['verified'] else 3
    except (ValueError,OSError,KeyError,TypeError) as exc:
        print(json.dumps(dict(error=str(exc),verified=False,admitted=False,formal_rank=None)))
        return 2


if __name__=='__main__':
    sys.exit(main())
