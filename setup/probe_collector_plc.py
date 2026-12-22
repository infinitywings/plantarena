"""Exercise the actual freshly compiled plant on a short prefix, never a real PLC."""
import csv
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.materialflow.collector_worker import (preflight,read,BUILD,ROOT_OUTPUT,require,outputs,image,
                                               wet_plc,plc_restart,PlantPLCRuntime)


def smoke(dest):
    preflight()
    dest=dest.resolve()
    require(dest.parent==ROOT_OUTPUT and not dest.exists(),'Fresh local destination')
    dest.mkdir()
    native=read(ROOT/'configs/design/robot_packaging_native_line_hfix_s1_v4.json')['native_line']
    cfg=wet_plc.config(dict(n_lines=2,lines=native['lines']))
    runtime=PlantPLCRuntime(BUILD,dest/'plc')
    client=None
    try:
        runtime.start()
        client=wet_plc.WetPLCClient(port=15206,planned_stop=True)
        earlier=ROOT/'outputs/s1_release_20261221/trial01/short/run01/attempt_1/native_line'
        with (earlier/'line_res.csv').open() as f,(earlier/'wet_plc_trace.jsonl').open() as original, (dest/'probe.jsonl').open('x') as record:
            rows=csv.DictReader(f)
            next(rows)
            for i in range(1,26):
                row=next(rows)
                public={n:float(row[n]) for n in wet_plc.input_names()}
                switches=dict(indexed=False,home=True,up=True,high=False,available=True,low=True,
                              fault=False,quiet=True,clear=True) if i>=22 else None
                expected=json.loads(next(original))
                regs=image(i,i if i<25 else 24,cfg,public,switches)
                qw,ql=plc_restart.wet_drive(client,regs,i)
                out=outputs(qw)
                record.write(json.dumps(dict(sequence=i,image=regs,qw=qw,ql=ql,collector=out))+'\n')
                if i<22:
                    require(qw==expected['qw'] and ql==expected['ql'] and regs==expected['written'],'Baseline mismatch')
                elif i<25:
                    require(out['failure']==4 and out['phase']==9 and not any((out['move'],out['dose'],
                            out['drain'],out['permit'],qw[42])),'Premature startup')
                else:
                    require(qw[1]==1 and qw[3]==1 and out['failure']==16 and
                            not any((out['dose'],out['permit'],out['drain'],qw[42])),'Repeated tick')
        print('PASS: 21 unchanged scans, 3 inhibited, 1 repeated tick')
    finally:
        if client:
            client.close()
        if runtime.process is not None:
            runtime.stop()


if __name__=='__main__':
    smoke(Path(sys.argv[1]))
