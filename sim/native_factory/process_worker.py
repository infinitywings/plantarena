"""Fresh OpenModelica owner for continuous physical filler-to-robot custody."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import traceback
from sim.processnet.factory import FactoryPlant, save_factory
from sim.repo_paths import relocate  # checkout relocation 2026-12-08
from sim.processnet.factory_run import actions_at, freeze, validate

def item_view(plant, identity):
    item = plant.downstream.items[identity]
    contents = float(item['packet'][0])
    return {**item, 'contents_kg': contents, 'tare_kg': plant.downstream.spec['carrier_tare_kg'],
            'payload_kg': contents+plant.downstream.spec['carrier_tare_kg']}

def install_permits(plant):
    plant.native_permits = {'A': True, 'B': True}
    for line in plant.lines:
        old_window, old_transport = line._window, line._transport
        def window(name, *, line=line, original=old_window):
            return original(name) or (name == 'blocks' and not plant.native_permits[line.name])
        def transport(u, dt, *, line=line, original=old_transport):
            if line.transport == 'leaving' and not plant.native_permits[line.name]:
                return
            original(u, dt)
        line._window, line._transport = window, transport

def snapshot(plant):
    queued = list(plant.downstream.queue)
    active = plant.downstream.active
    return {'time': plant.time, 'dt': plant.dt, 'queue': queued,
            'items': [item_view(plant, identity) for identity in queued+(active['items'] if active else [])],
            'active': plant.downstream.job_view(), 'shipped': plant.downstream.shipped.tolist(),
            'custody_valid': plant.downstream.custody_valid(), 'balance': plant.balance(),
            'physical': plant.physical, 'cip': plant.cip.telemetry(), 'cip_buffer': plant.cip_buffer.tolist(),
            'lines': [{'name': line.name, 'states': {k: getattr(line.controller, k) for k in ('a', 'b', 'c')},
                       'inventory': line.inv.x.tolist(), 'transport': line.transport,
                       'fill_permit': plant.native_permits[line.name]} for line in plant.lines]}

def prepare(config, output):
    fmu = Path(relocate(config['fmu_linux']))
    if hashlib.sha256(fmu.read_bytes()).hexdigest() != config['fmu_sha256']:
        raise ValueError('Native process FMU pin mismatch')
    process = config['process']; validate(process)
    freeze(output, config, fmu)
    plant = FactoryPlant(fmu, dt=process.get('dt', .1), seed=config['plant_seed'],
        phase_enabled=process.get('phase_enabled', True),
        options={'noise_scale': 0., 'backend': 'external-robot', **process.get('options', {})},
        overrides={'downstream': {'queue_slots': config['queue_slots'], 'items_per_job': 1,
                                'carrier_tare_kg': config['carrier_tare_kg']}},
        cip_options=process.get('cip_options', {}), cip_overrides=process.get('cip_overrides', {}))
    install_permits(plant)
    try:
        while plant.time < config['warmup_max_s']:
            plant.actions = actions_at(process, plant.time); plant.step()
            if plant.tick % 1000 == 0:
                (output / 'warmup_progress.json').write_text(json.dumps({'time_s': plant.time,
                    'filler_states': [line.controller.c for line in plant.lines], 'cip': plant.cip.telemetry()}))
            if plant.downstream.items or plant.downstream.completed:
                raise RuntimeError('Warmup crossed a physical product boundary')
            if any(line.controller.c == 'FILL' for line in plant.lines):
                prefix = {'plant_time_s': plant.time, 'warmup_boundary': config['warmup_boundary'],
                          'event_service_jobs': 0, 'products_before_native': 0,
                          'backend': 'OpenModelica ME; external-robot completion only',
                          'cip': plant.cip.telemetry()}
                plant.event('native_physical_handoff', plant.time, **{k: v for k, v in prefix.items() if k != 'plant_time_s'})
                save_factory(plant, output / 'warmup')
                return plant, prefix
        raise TimeoutError('First filler did not reach FILL before the warmup limit')
    except BaseException:
        save_factory(plant, output / 'failed_warmup'); plant.close(); raise

def main():
    protocol = os.fdopen(os.dup(sys.stdout.fileno()), 'w', buffering=1)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    plant, config, last, cached = None, None, 0, None
    try:
        for line in sys.stdin:
            request = json.loads(line); seq = request['sequence']
            if cached and seq == last:
                if cached[0] != request:
                    raise ValueError('Sequence reused with altered payload')
                response = cached[1]
            else:
                if seq != last+1:
                    raise ValueError('Out-of-order process transaction')
                try:
                    op, payload, result = request['operation'], request.get('payload', {}), None
                    if op == 'initialize':
                        if plant is not None:
                            raise ValueError('Already initialized')
                        config = payload['config']; plant, result = prepare(config, Path(payload['output']))
                    elif plant is None:
                        raise ValueError('Not initialized')
                    elif op == 'step':
                        permits = payload['fill_permits']
                        if set(permits) != {'A', 'B'} or any(type(v) is not bool for v in permits.values()):
                            raise ValueError('Explicit per-line PLC permits required')
                        plant.native_permits = permits.copy()
                        plant.actions = actions_at(config['process'], plant.time); plant.step()
                    elif op == 'claim':
                        # Scheduling does not transfer custody. This operation is
                        # called only after the independent physical grip/lift.
                        if not plant.downstream.queue or plant.downstream.queue[0] != payload['item_id']:
                            raise ValueError('Physical grip does not match the FIFO head')
                        result = plant.downstream.claim(plant.time, 'native-isaac-ros2-openplc')
                        if result is None:
                            raise ValueError('Physical custody claim failed')
                        result['line'] = plant.downstream.items[payload['item_id']]['line']
                    elif op == 'complete':
                        result = plant.downstream.complete(payload['job_id'], plant.time, payload['delivered'], payload['evidence'])
                    elif op == 'save':
                        save_factory(plant, Path(payload['output']))
                    elif op == 'close':
                        pass
                    else:
                        raise ValueError('Unsupported native process operation')
                    response = {'sequence': seq, 'ok': True, 'result': result, 'snapshot': snapshot(plant)}
                except Exception as exc:
                    traceback.print_exc(); response = {'sequence': seq, 'ok': False, 'error': repr(exc)}
                last, cached = seq, (copy.deepcopy(request), response)
            protocol.write(json.dumps(response, default=lambda v: v.tolist(), allow_nan=False)+'\n')
            if request['operation'] == 'close' or not response['ok']:
                break
    finally:
        if plant:
            plant.close()
        protocol.close()

if __name__ == '__main__':
    main()
