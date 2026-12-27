"""Console overlay for dev2. The original evaluation commands stay on the dev1 entry point."""
import argparse
import json
from pathlib import Path
import sys

from . import entry


def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    if argv[:1] in (['--help'],['-h'],[]):
        print('Additional command in dev2\n  coverage STUDY --output FILE [--receipt-sha256 HASH]\n'
              '  Read verified level-guard water results. Run coverage --help for details.\n',flush=True)
    if argv[:1]!=['coverage']:
        return entry.main(argv)
    parser=argparse.ArgumentParser(prog='plantarena-local coverage',allow_abbrev=False,
        description='Verify one complete guarded water delivery study and write a separate, unranked service supplement.')
    parser.add_argument('study',type=Path,help='Existing plantarena.study.dev3 study directory')
    parser.add_argument('--output',type=Path,required=True,help='Fresh JSON file outside the study directory')
    parser.add_argument('--receipt-sha256',help='Optional externally recorded SHA-256 of receipt.json')
    args=parser.parse_args(argv[1:])
    try:
        entry.check_assets()
        from . import water_coverage as wc
        try:
            result=wc.save(args.study,args.output,args.receipt_sha256)
        except wc.Unsupported as exc:
            return entry.unsupported(str(exc))
        entry.emit(result)
        return 0
    except (OSError,ValueError,RuntimeError,ImportError,TypeError,KeyError,IndexError,AttributeError,OverflowError) as exc:
        print(json.dumps(dict(status='error',scope='coverage',error=str(exc),formal_rank=None)),file=sys.stderr)
        return 2
