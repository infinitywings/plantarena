"""Causal local Python detector ABI. Run in a fresh process per episode."""
import contextlib
import importlib.util
import json
import math
import sys

def reply(data):
    sys.stdout.write(json.dumps(data, allow_nan=False, separators=(',',':'))+'\n')
    sys.stdout.flush()

def main():
    spec=importlib.util.spec_from_file_location('submitted_detector',sys.argv[1])
    module=importlib.util.module_from_spec(spec)
    with contextlib.redirect_stdout(sys.stderr):
        spec.loader.exec_module(module)
    line=sys.stdin.readline()
    header=json.loads(line)
    with contextlib.redirect_stdout(sys.stderr):
        state=module.initialize(header)
    reply({'ready':True,'abi':header['abi']})
    for line in sys.stdin:
        frame=json.loads(line)
        with contextlib.redirect_stdout(sys.stderr):
            score=module.score(frame,state)
        if isinstance(score,bool) or not isinstance(score,(int,float)) or not math.isfinite(score):
            raise ValueError('score must return a finite scalar')
        reply({'seq':frame['seq'],'score':float(score)})

if __name__=='__main__':
    main()
