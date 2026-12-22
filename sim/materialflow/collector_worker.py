"""Local simulation only. Drive native wet inventory from the extended Gate C IEC program.

The WSL child owns the emulator and native solver. The parent may release
position and level switches, never valve or pump commands. The original
worker independently compares every applied recipe and grant against its
twin. The new supervisor has a separate offline readback.
"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
import traceback

from sim.materialflow import wet_plc, plc_restart
from sim.materialflow.dry_plc import PlantPLCRuntime
from sim.materialflow.native_line_worker import NativeLine

ROOT = Path(__file__).resolve().parents[2]
ROOT_OUTPUT = ROOT/'outputs/plantarena_plc_20261221'
BUILD = ROOT_OUTPUT/'build01'
PROGRAM = '10999f8713e371a6c8b345a1280d38d52cb82e3127b6494839848cd92781a99f'
BUILD_HASH = 'c233d944aa6c52309fcebc11152c73c042406db46240013970a63486ee916220'
FIELDS = ('indexed','home','up','high','available','low','fault','quiet','clear')
POSITIONS = dict(phase=15,move=27,dose=28,drain=29,permit=30,failure=31,
                 destination=43,cup_doses=44,blocked=45,age=46,echo=47)


def require(condition,message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def preflight():
    require(digest(BUILD/'build_receipt.json')==BUILD_HASH and digest(BUILD/'plant_gc/PlantControl.st')==PROGRAM,
            'Plant build changed')
    meta=read(BUILD/'plant_gc/plan_constants.json')
    require(meta['program_sha256']==PROGRAM and meta['collector']['source']==digest(ROOT/'plc/collector/StartupCollector.st')
            and meta['collector']['generator']==digest(ROOT/'setup/build_collector_source.py'),'IEC source drift')
    require('INADDR_LOOPBACK' in (ROOT/'plc/plant/modbus_io.c').read_text(),'Local emulator binding')


def image(seq,tick,config,row,sensors=None):
    regs=wet_plc.input_image(seq,tick,config,row)
    if sensors is not None:
        require(type(sensors) is dict and set(sensors)==set(FIELDS) and
                all(type(x) is bool for x in sensors.values()),'Unexpected signal')
        bits=[int(sensors[k]) for k in FIELDS]
        regs[5:16]=[1,*bits[:-1],seq,bits[-1]]
    require(len(regs)==108,'Register count')
    return regs


def outputs(qw):
    return {k:qw[n] for k,n in POSITIONS.items()}


class InstrumentLink:
    """An existing live WetPLCClient with additional inputs in its reserved words."""
    def __init__(self,link,line):
        self.link,self.line=link,line
        self.sequence=0

    def exchange(self,tick,cfg,seen):
        self.sequence=self.sequence%65535+1
        sensors=self.line.signals
        regs=image(self.sequence,tick,cfg,seen,sensors)
        qw,ql=plc_restart.wet_drive(self.link,regs,self.sequence)
        result=outputs(qw)
        self.line.observed=result
        require(result['echo']==regs[14] and result['dose'] in (0,1) and ql[0]==tick,'Collector echo')
        if sensors is None:
            require(not any(result.values()),'Collector advanced before join')
        # Feed the request recorded at the IEC arbitration point to the existing
        # DoseGrant witness. Only the independently decoded Q outputs drive the plant.
        self.line.request={'A':0.,'B':float(result['dose'])}
        return qw,ql,regs

    def close(self):
        self.link.close()


class CollectedLine(NativeLine):
    signals=None
    observed=None

    def wet_scan(self,seen):
        if not isinstance(self.wet,InstrumentLink):
            self.wet=InstrumentLink(self.wet,self)
        return super().wet_scan(seen)

    async def command(self,request):
        require(type(request) is dict and set(request)=={'frame','signals'} and
                type(request['frame']) is int and request['frame']==(self.tick-self.join_tick)*12,
                'Missing sensor clock')
        require(request['signals'] is not None,'Missing sensor image')
        self.signals=request['signals']
        try:
            await self.step({'A':0.,'B':0.})
            require(self.observed is not None and self.observed['failure']==0,'Latched collector interlock')
            return dict(collector=self.observed,grant=self.public_grants)
        finally:
            self.signals=None


async def serve(protocol):
    seq=0
    line=runtime=None
    try:
        while True:
            text=await asyncio.to_thread(sys.stdin.readline)
            if not text:
                break
            req=json.loads(text)
            seq+=1
            require(set(req)=={'sequence','operation','payload'} and type(req['sequence']) is int
                    and req['sequence']==seq,'Sequence')
            operation,payload=req['operation'],req['payload']
            try:
                if operation=='initialize':
                    require(seq==1 and set(payload)=={'folder'},'Initialization scope')
                    output=Path(payload['folder']).resolve()
                    require(output.is_dir() and output.parent==ROOT_OUTPUT.resolve() and not (output/'plc').exists(),
                            'Fresh local run directory')
                    preflight()
                    plan=read(ROOT/'configs/design/robot_packaging_native_line_hfix_s1_v4.json')
                    wet=plan['native_line']
                    cfg={k:wet[k] for k in ('lines','lane_heads','join_rule','release_hold','join_receiver_kg',
                                         'maximum_join_s','steady_local','step_wall_timeout_s')}
                    cfg.update(build=str(ROOT/wet['build']),input_bridge=str(ROOT/wet['input_bridge']),
                               output=str(output/'native_line'),wet_plc_port=15206,dose_grant=True,report_grants=True,
                               planned_stop=plan['planned_stop'])
                    runtime=PlantPLCRuntime(BUILD,output/'plc')
                    runtime.start()
                    line=CollectedLine()
                    result=await line.open(cfg)
                elif operation=='step' and line:
                    result=await line.command(payload)
                elif operation=='close' and line:
                    require(payload=={},'Close payload')
                    await line.close()
                    result=None
                    line_closed=line
                    line=None
                    protocol.write(json.dumps(dict(sequence=seq,ok=True,result=result,snapshot=line_closed.read()),
                                              allow_nan=False)+'\n')
                    break
                else:
                    raise ValueError('Unknown operation')
                response=dict(sequence=seq,ok=True,result=result,snapshot=line.read())
            except Exception as exc:
                traceback.print_exc()
                response=dict(sequence=seq,ok=False,error=repr(exc))
            protocol.write(json.dumps(response,allow_nan=False)+'\n')
            if not response['ok']:
                break
    finally:
        try:
            if line is not None and hasattr(line,'owner'):
                await line.close()
        finally:
            if runtime is not None and runtime.process is not None:
                runtime.stop()


if __name__=='__main__':
    channel=os.fdopen(os.dup(sys.stdout.fileno()),'w',buffering=1)
    os.dup2(sys.stderr.fileno(),sys.stdout.fileno())
    asyncio.run(serve(channel))
