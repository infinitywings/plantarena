"""Local OpenPLC and wet owner for the gram-instrumented collector variant."""
import asyncio
import json
import os
import sys
import traceback
from sim.materialflow import collector_worker as prior
from sim.materialflow import wet_plc, plc_restart
from sim.materialflow.dry_plc import PlantPLCRuntime
from sim.materialflow.native_line_worker import NativeLine
from sim.materialflow.collector_worker import ROOT,ROOT_OUTPUT,require,read,digest,outputs,FIELDS
from pathlib import Path

BUILD=ROOT_OUTPUT/'build02'
PROGRAM='c42fda5fe60c0a325a9052a238576184af3c4cea8f032f1995e30b1a1b3800c4'
BUILD_HASH='d6bbb9d63158fa3e33dff32f25e72cbb53f4249722d5143ef696fc3166fe7895'


def preflight():
    require(digest(BUILD/'build_receipt.json')==BUILD_HASH and digest(BUILD/'plant_gc/PlantControl.st')==PROGRAM,
            'Plant build changed')
    meta=read(BUILD/'plant_gc/plan_constants.json')
    require(meta['program_sha256']==PROGRAM and meta['collector']['version']==2
            and meta['collector']['source']==digest(ROOT/'plc/collector/StartupCollectorV2.st')
            and meta['collector']['generator']==digest(ROOT/'setup/build_collector_v2.py'),'IEC source drift')
    require('INADDR_LOOPBACK' in (ROOT/'plc/plant/modbus_io.c').read_text(),'Local emulator binding')


def image(seq,tick,config,row,sensors=None):
    if sensors is None:
        return prior.image(seq,tick,config,row)
    require(type(sensors) is dict and set(sensors)==set(FIELDS)|{'cup_g','draw_g'},'Signal list')
    grams=[sensors[name] for name in ('cup_g','draw_g')]
    require(all(type(g) is int and 0<=g<=65535 for g in grams),'Invalid indicated grams')
    regs=prior.image(seq,tick,config,row,{k:sensors[k] for k in FIELDS})
    regs[5:8]=[1+2*regs[6]+4*regs[7],*grams]
    return regs


class GramLink(prior.InstrumentLink):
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
        self.line.request={'A':0.,'B':float(result['dose'])}
        return qw,ql,regs


class CollectedLine(prior.CollectedLine):
    def wet_scan(self,seen):
        if not isinstance(self.wet,GramLink):
            self.wet=GramLink(self.wet,self)
        return NativeLine.wet_scan(self,seen)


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
