"""Rebuild the registered essential-tank and split-tank comparisons offline."""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sim.profile_demo.gravity_compare import compare, digest


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--gravity',required=True,type=Path)
    cli.add_argument('--split',required=True,type=Path)
    cli.add_argument('--output',required=True,type=Path)
    a=cli.parse_args()
    if any(a.output.resolve().is_relative_to(p.resolve()) for p in [a.gravity,a.split]):
        cli.error('Choose a new comparison file outside both input folders.')
    result=compare(a.gravity,a.split)
    with a.output.open('x',encoding='utf-8',newline='\n') as f:
        json.dump(result,f,indent=2,ensure_ascii=False,allow_nan=False)
        f.write('\n')
    print(json.dumps(dict(sha256=digest(a.output),coverage=result['coverage'],
           confirmed=result['confirmed_recovery'],admitted=False,formal_rank=None)))


if __name__=='__main__':
    main()
