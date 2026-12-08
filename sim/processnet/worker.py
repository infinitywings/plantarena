"""Persistent Linux FMU owner. Local stdin/stdout JSON protocol, no network port."""
import copy
import json
import os
from pathlib import Path
import sys
import traceback
from .factory import save_factory
from sim.repo_paths import relocate  # checkout relocation 2026-12-08
from .factory_run import create,freeze,actions_at


def snapshot(plant):
    return {'time':plant.time,'dt':plant.dt,'queue':list(plant.downstream.queue),
        'shipped':plant.downstream.shipped.tolist(),'balance':plant.balance(),
        'custody_valid':plant.downstream.custody_valid(),'summary':plant.summary()}


def prepare(config,output):
    process=config.get('process',{}).copy();process['seed']=config['plant_seed']
    fmu=Path(relocate(config['fmu_linux']))
    freeze(output,config,fmu)
    plant=create(process,fmu)
    try:
        while plant.time<config['warmup_max_s']:
            plant.actions=actions_at(process,plant.time);plant.step()
            if plant.tick%round(300./plant.dt)==0:
                progress={'time_s':plant.time,'queue':len(plant.downstream.queue),'active_job':plant.downstream.job_view(),
                    'cip':plant.cip.telemetry(),'shipped_kg':float(plant.downstream.shipped[0])}
                (output/'warmup_progress.json').write_text(json.dumps(progress,indent=2))
            if plant.downstream.active is not None or not plant.downstream.full or len(plant.cip.done)<2:continue
            if config.get('require_active_cip',True) and plant.cip.active is None:continue
            prefix={'plant_time_s':plant.time,'event_service_jobs':len(plant.downstream.completed),
                'event_service_shipped_kg':float(plant.downstream.shipped[0]),
                'handoff_reason':'Full finite queue, no active service job, >=2 completed CIP cycles, active CIP required by configuration',
                'active_cip_at_handoff':plant.cip.telemetry(),'backend':'OpenModelica FMI2 ME FactoryNetwork'}
            plant.options['backend']='external-robot';plant.downstream.service_remaining=0.
            plant.event('robot_backend_handoff',plant.time,**{k:v for k,v in prefix.items() if k!='plant_time_s'})
            return plant,prefix
        raise RuntimeError('No admissible FMU handoff before warmup limit')
    except BaseException:
        save_factory(plant,output/'failed_warmup');plant.close();raise


def main():
    # Native FMU C logging also writes fd 1. Keep it off the protocol stream.
    protocol=os.fdopen(os.dup(sys.stdout.fileno()),'w',buffering=1)
    os.dup2(sys.stderr.fileno(),sys.stdout.fileno())
    plant=None;last=0;cache={};config=None
    try:
        for line in sys.stdin:
            request=json.loads(line);seq=request['sequence']
            if seq in cache:
                old,response=cache[seq]
                if old!=request:raise ValueError('Sequence reused with a different request')
            else:
                if seq!=last+1:raise ValueError('Out-of-order process transaction')
                result=None
                try:
                    op=request['operation'];payload=request.get('payload',{})
                    if op=='initialize':
                        if plant is not None:raise ValueError('Already initialized')
                        config=payload['config'];plant,prefix=prepare(config,Path(payload['output']))
                        result=prefix
                    elif plant is None:raise ValueError('Process not initialized')
                    elif op=='step':
                        plant.actions=actions_at(config.get('process',{}),plant.time);plant.step()
                    elif op=='claim':result=plant.downstream.claim(payload['time'],payload['backend'])
                    elif op=='complete':result=plant.downstream.complete(payload['job_id'],payload['time'],payload['delivered'],payload['evidence'])
                    elif op=='save':save_factory(plant,Path(payload['output']))
                    elif op=='close':pass
                    else:raise ValueError('Unsupported process operation')
                    response={'sequence':seq,'ok':True,'result':result,'snapshot':snapshot(plant)}
                except Exception as exc:
                    traceback.print_exc();response={'sequence':seq,'ok':False,'error':repr(exc)}
                cache[seq]=(copy.deepcopy(request),response);last=seq
                # Only the last transaction can be retried; bound long-run memory.
                for key in list(cache):
                    if key<seq-1:del cache[key]
            protocol.write(json.dumps(response,default=lambda v:v.tolist())+'\n')
            if request['operation']=='close':break
            if not response['ok']:break
    finally:
        if plant:plant.close()
        protocol.close()


if __name__=='__main__':main()
