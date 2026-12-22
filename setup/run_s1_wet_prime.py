"""Paired S1 wet commissioning slice. Never issues commands to a physical device.

Run through setup/launch_s1_wet_prime.ps1 in the dedicated local simulator.
The controller receives one reported totalizer and two simulated cup switches.
All other measured transfers are for independent accounting only.
"""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT/'configs/design/s1_wet_startup_prime_v1.json'
CFG_HASH = '4a99ae26a066077c40a72ee1c30d1cae2e184d39bed260b40364b64dd05f7059'
INPUT = ROOT/'configs/design/robot_packaging_native_line_hfix_s1_v2.json'
PLC = ROOT/'outputs/s1_release_20261221/trial01/short/run01/attempt_1/native_line/wet_plc_trace.jsonl'
HEADS = ('A','B')
FIELDS = ('outletMass','outletTracer','outletEnergy')


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def record(path, value):
    with path.open('x',encoding='utf-8',newline='\n') as f:
        json.dump(value,f,indent=2,allow_nan=False)
        f.write('\n')


def schedules(cfg, snapshots):
    join, end = cfg['join_tick'],cfg['stop_tick']
    expected = join
    for row in snapshots:
        t = row['tick']
        if t<join:
            continue
        if t>=end:
            break
        require(t==expected and row['seq']==t and row['diff']==[], 'Missing or divergent dry request')
        for i,key in enumerate(HEADS):
            require(row['req'][i]==int(any(a<=t<b for a,b in cfg['windows'][key])), 'Reference request mismatch')
        expected+=1
    require(expected==end,'Request horizon incomplete')


def check_inputs(cfg):
    require(sha(CFG)==CFG_HASH,'Commissioning protocol changed')
    for name,h in cfg['inputs'].items():
        require(sha(ROOT/name)==h,'Input drift '+name)
    with PLC.open() as f:
        schedules(cfg,map(json.loads,f))
    wet = read(INPUT)['native_line']
    require(wet==read(ROOT/'configs/design/robot_packaging_native_line_hfix_s1_v4.json')['native_line'],
            'The current plan has a different physical configuration')
    return wet


class Collector:
    """One empty, instrumented catch vessel. A failed switch latches the sequence off."""
    def __init__(self,cfg):
        self.cup = cfg['b_cup']
        self.close = None
        self.cleared = False
        self.started = self.fault = False
        self.reported = 0.

    def scan(self,t,reading,present,high,grant):
        c = self.cup
        if self.fault:
            raise ValueError('Latched cup fault')
        if self.cleared:
            require(not present and not high, 'Cup returned after clearance')
            return 'ready'
        if self.close is None or t-self.close <= c['settle_ticks']:
            self.reported = reading
        if not self.started:
            if not present:
                return 'absent'
            if high:
                return 'high'
            require(reading==0 and c['reserve_kg']<=c['capacity_kg'] and grant==1, 'No free cup or head')
            self.started = True
        if self.close is None or t-self.close < c['settle_ticks']:
            if not present or high or not 0<=reading<c['reserve_kg']:
                self.fault = True
                raise ValueError('Interrupted or excessive cup transfer')
            if self.close is None and reading >= c['target_kg']:
                self.close = t
            return 'prime' if self.close is None else 'settle'
        require(not present and not high and grant==1, 'Clearance or closed head missing')
        if t-self.close < c['settle_ticks']+c['clearance_ticks']:
            return 'clearance'
        self.cleared = True
        return 'ready'


def switches(cfg,t,closed):
    c = cfg['b_cup']
    age = t-cfg['join_tick']
    high = c['absent_ticks'] <= age < c['absent_ticks']+c['high_ticks']
    present = age >= c['absent_ticks'] and (closed is None or t-closed<c['settle_ticks'])
    return present, high


def distribution(cfg,t,phase):
    requests,receivers = [],[]
    for key in HEADS:
        windows = cfg['windows'][key]
        begun = [i for i,(a,_) in enumerate(windows) if a<=t]
        receiver = key+f'{begun[-1]:03d}' if begun else None
        command = int(any(a<=t<b for a,b in windows))
        if key=='B' and phase not in ('ready','bypass'):
            require(not begun,'Cup delayed the scheduled B workload')
            command = int(phase=='prime')
            receiver = 'cup' if phase in ('prime','settle') else None
        requests.append(command)
        receivers.append(receiver)
    return requests,receivers


def book(totals, recipients, deltas, cfg):
    for owner, packet in zip(recipients,deltas,strict=True):
        require(packet[0]>=-1e-9,'Flow reversal')
        target = totals[owner or 'unassigned']
        for i,value in enumerate(packet):
            target[i]+=value
        require(totals['cup'][0]<=cfg['b_cup']['capacity_kg'],'Overflow')
        require(abs(totals['unassigned'][0])<=cfg['limits']['unassigned_kg'],'Unassigned product')


async def interval(line, cfg, wet, result, arm, folder):
    native = {k:wet[k] for k in ('lines','lane_heads','join_rule','release_hold','join_receiver_kg',
                                  'maximum_join_s','steady_local','step_wall_timeout_s')}
    native.update(build=str((ROOT/wet['build']).resolve()),input_bridge=str((ROOT/wet['input_bridge']).resolve()),
                  python_grant=True,output=str(folder/'native_line'))
    snapshot = await line.open(native)
    require(line.tick==cfg['join_tick'] and line.dt==1/cfg['clock_hz'],'Unexpected join or step')
    cup = Collector(cfg)
    base = snapshot['B']['outletMass']
    result['join'] = line.tick
    result['receiver_totals'] = {k:[0.,0.,0.] for k in ('cup','A000','B000','A001','B001','unassigned')}
    print(arm,'join',line.tick,flush=True)
    with (folder/'ledger.jsonl').open('x',buffering=1) as log:
        for t in range(line.tick,cfg['stop_tick']):
            require(line.tick==t and abs(snapshot['native_time_s']-.1*t)<1e-6,'Off clock')
            present, high, phase = False, False, 'bypass'
            if arm=='prime':
                present,high = switches(cfg,t,cup.close)
                value = round((snapshot['B']['outletMass']-base)*1000)/1000
                phase = cup.scan(t,value,present,high,line.dose.lanes['B'].state)
            requests,recipients = distribution(cfg,t,phase)
            next_snapshot = await line.step(dict(zip(HEADS,requests,strict=True)))
            states = [line.dose.lanes[h].state for h in HEADS]
            delta = [[next_snapshot[h][k]-snapshot[h][k] for k in FIELDS] for h in HEADS]
            log.write(json.dumps(dict(tick=t,phase=phase,present=present,high=high,reported_kg=cup.reported,
                                      requests=requests,states=states,recipients=recipients,delta=delta),
                                 allow_nan=False,separators=(',',':'))+'\n')
            require(all((s==2)==bool(r) for s,r in zip(states,requests,strict=True)),'Unexpected grant')
            book(result['receiver_totals'],recipients,delta,cfg)
            snapshot = next_snapshot
    result['ledger_sha256'] = sha(folder/'ledger.jsonl')
    result['cup_close_tick'] = cup.close
    require(arm=='reference' or cup.cleared,'No cup clearance')
    require(states==[1,1] and line.tick==cfg['stop_tick'],'Incomplete native arm')


async def run(folder,arm):
    from sim.materialflow.native_line_worker import NativeLine
    cfg = read(CFG)
    folder.mkdir()
    result = dict(status='incomplete',arm=arm,whole_testbed_qualified=False,customer_release=False,assay=False)
    started = time.monotonic()
    line = NativeLine()
    try:
        wet = check_inputs(cfg)
        await asyncio.wait_for(interval(line,cfg,wet,result,arm,folder),cfg['wall_limit_s'])
    except Exception as exc:
        result['failure'] = repr(exc)
    finally:
        if getattr(line,'owner',None) is not None:
            try:
                await line.close()
                require(read(folder/'native_line/result.json')['native_process_exit_code']==0,'Native exit')
            except Exception as exc:
                result['close_failure'] = repr(exc)
        result['wall_s'] = time.monotonic()-started
        if 'failure' not in result and 'close_failure' not in result and result['wall_s']<=cfg['wall_limit_s']:
            result['status']='complete'
        record(folder/'summary.json',result)
        print(json.dumps(result),flush=True)
    return result['status']=='complete'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    args = ap.parse_args()
    root = args.folder.resolve()
    require(root.is_relative_to(ROOT/'outputs') and not root.exists(),'Use fresh project output')
    cfg = read(CFG)
    check_inputs(cfg)
    root.mkdir()
    sources = [Path(__file__),CFG,ROOT/'setup/launch_s1_wet_prime.ps1',
               *(ROOT/'sim/materialflow'/(name+'.py') for name in
                 ('release_hold','dose_grant','recipe_plc','native_line_worker','line_channels')),
               ROOT/'sim/processnet/native_io.py']
    pins = {f.resolve().relative_to(ROOT).as_posix():sha(f) for f in sources}
    record(root/'protocol.json',dict(config=cfg,sources=pins,python=sys.version))
    runs = [asyncio.run(run(root/arm,arm)) for arm in cfg['arms']]
    require(all(sha(ROOT/name)==h for name,h in pins.items()),'Source drift during experiment')
    return 0 if all(runs) else 1


if __name__=='__main__':
    sys.path.insert(0,str(ROOT))
    raise SystemExit(main())
