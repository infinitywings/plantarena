"""Persistent owner of the native production-and-filling plant for the Isaac discrete chain (plan F2).

The same OpenModelica FillingLineInput that F1 qualifies headless is served here to the Isaac packaging driver through
the JSON-lines transaction protocol of the legacy dosing worker. Upstream, the recipe soft-PLC runs the production
programme; the plant then advances alone (no packages exist yet) until the receiver holds the declared join inventory.
From the join on, every Isaac control scan sets the two dosing-head commands, the recipe PLC scans as usual, any
change becomes one native transaction and the plant advances exactly one 0.1 s tick. Reported time is native time
minus the join time, so the Isaac clock and the plant clock are one clock with a recorded offset.

Lane snapshots keep the dosing worker's field names: outlet* are the head's integrated transfer (mass, tracer,
enthalpy), stored* is the whole plant on lane A (zero on lane B; the plant is one stock), inlet* are zero (closed
plant), mechanicalExchange is the declared energy exchange since the join.

Phase C1 (cfg wet_plc_port): the wet commands come from the plant PLC's wet channel (plan P program, external dosing).
Every scan after tick 0 is one wet PLC transaction on the observed row; its decoded commands are staged. RecipePLC runs
as the twin witness on the same 2^-40 quantized row; any command difference (dosing heads excepted), latch, fault or
echo error raises and ends the run. Each transaction is logged with its tick (wet_plc_trace.jsonl).

Phase C2 (cfg dose_grant, with wet_plc_port): the plant program grants the dry fillers' feed requests itself (DoseGrant,
read inside the PLC); the head commands are staged from the PLC, never overridden here. The request the driver passes is
used only by the twin (sim.materialflow.dose_grant.DoseTwin), which must match the PLC's head image at every tick.

Phase C3 (coordinated restart): operation 'checkpoint' captures the native owner (sim.processnet.native_checkpoint) and
pickles this worker's own state (tick, staged payload, join, twins, wet PLC sequence and statistics, the owner's
transactions). An 'initialize' whose payload carries 'restore' starts the owner from that checkpoint instead of
running to the join, copies the checkpoint run's line rows and wet trace up to the checkpoint tick into the fresh
output (the trace chain is recomputed over the copied lines, so it continues), reconnects the wet PLC channel and
requires the PLC's retained wet acknowledgement to equal the checkpoint's sequence.

Gate C (cfg 'lines' and 'lane_heads'): two production lines in one plant (the dual SLM-2b); each dry lane is served by one
mapped head, {'A': [1, 'A'], 'B': [2, 'B']}. The join waits for every line. Without 'lines' the worker is the single-line
worker above, unchanged in behaviour (lane A and lane B on line 1's heads A and B).

W3b (cfg 'join_rule': 'first_batch' with 'release_hold', docs/scenarios/S1_W3B_PER_BATCH_JOIN_20261204_EN.md): the join
waits until every line has released its first batch, its discharge has closed and its receiver holds the join
inventory; every later batch is held at cool -> release until its receiver has drained to the declared heel
(sim.materialflow.release_hold), in the plant PLC and in the twin. The hold reads the grant states, so it needs the PLC
dose coupling (wet_plc_port + dose_grant: the appended wet words must equal the twin's every tick) or, for wet-only
evidence, 'python_grant' (no wet PLC; the grant twin DoseTwin grants the heads from the requests, as the plant program
does). The bridge never sets python_grant. Without these keys nothing changes.
"""
import pickle
import asyncio
import copy
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import traceback

from sim.materialflow import release_hold as rh
from sim.materialflow import planned_stop as ps
from sim.materialflow.line_channels import thermal_line_spec
from sim.materialflow.recipe_plc import RecipePLC
from sim.processnet.native_io import NativeIOOwner

# sim.materialflow.wet_worker.FIELDS, repeated so this worker does not import the FMI stack.
FIELDS=('bufferMass','hoseMass','cupMass','storedMass','storedTracer','storedEnergy',
        'valvePosition','nozzleFlow','nozzleFraction','nozzleEnthalpy','nozzleDensity',
        'outletMass','outletTracer','outletEnergy','inletMass','inletTracer','inletEnergy','mechanicalExchange')


class NativeLine:
    def configure(self,cfg):
        """Lines, lane -> (line, head) map and command names; single-line defaults as before gate C."""
        self.lines=[(x['program'],x['start_s']) for x in cfg['lines']] if cfg.get('lines') else [(cfg['program'],cfg['start_s'])]
        self.n_lines=len(self.lines)
        self.lane_heads={L:(int(v[0]),v[1]) for L,v in cfg['lane_heads'].items()} if cfg.get('lane_heads') else {'A':(1,'A'),'B':(1,'B')}
        self.heads={L:f'line{n}_fill_{H.lower()}' for L,(n,H) in self.lane_heads.items()}
        self.all_heads=tuple(f'line{n}_fill_{h}' for n in range(1,self.n_lines+1) for h in 'ab')
        self.spec,self.hw=thermal_line_spec(self.n_lines,cip=True,filling=True,steady_local=cfg.get('steady_local',False))
        self.public=list(dict.fromkeys(self.hw['public_controller_channels']+['hot.reservoirTemperature','cold.reservoirTemperature']))
        # W3b: the per-batch join and release hold (both or neither), on the PLC dose path or the explicit Python grant.
        self.release_key=rh.check_native_line(cfg);self.release_mode=self.release_key is not None
        self.stop_key=ps.from_plan(cfg)
        if self.stop_key and not (self.release_mode and cfg.get('wet_plc_port') and cfg.get('dose_grant')):
            raise ValueError('Native planned stop requires the dual release-hold PLC and metered dosing')
        self.join_rule=cfg.get('join_rule');self.python_grant=bool(cfg.get('python_grant'))
        if self.python_grant and (cfg.get('wet_plc_port') or not self.release_mode):
            raise ValueError('python_grant is for wet-only release-hold evidence: no wet PLC, release hold declared')
        if self.release_mode and not self.python_grant and not (cfg.get('wet_plc_port') and cfg.get('dose_grant')):
            raise ValueError('The release hold reads the plant PLC grant states: wet_plc_port and dose_grant are required')

    def plc_config(self):
        return self.wp.config({'n_lines':self.n_lines,'lines':[{'program':p,'start_s':t} for p,t in self.lines],'purge':False})

    async def open(self,cfg):
        self.cfg=cfg;self.dt=.1;self.out=Path(cfg['output']);self.out.mkdir(parents=True,exist_ok=False)
        self.configure(cfg)
        self.owner=NativeIOOwner(Path(cfg['build']),self.out/'owner',self.spec,input_bridge=Path(cfg['input_bridge']),request_timeout=cfg.get('step_wall_timeout_s',120))
        self.plc=RecipePLC(list(self.lines),release_hold=self.release_key);self.payload={k:0. for k in self.spec['payload']};self.tick=0
        self.wet=None;self.dose=None
        if self.python_grant:
            from sim.materialflow.dose_grant import DoseTwin
            self.dose=DoseTwin(self.lane_heads);self.request={L:0. for L in self.lane_heads}
        if cfg.get('wet_plc_port'):
            from sim.materialflow import wet_plc
            self.wp=wet_plc;self.wet_cfg=self.plc_config()
            self.wet=wet_plc.WetPLCClient(port=cfg['wet_plc_port'],release_hold=self.release_mode,planned_stop=bool(self.stop_key));self.wet_chain=hashlib.sha256()
            self.wet_stats={'transactions':0,'first_tick':None,'last_tick':None,'command_differences':0,'protocol_errors':0,
                'phase_disagreements':0,'exchange_wall_s':0.,'max_exchange_ms':0.}
            self.wet_log=(self.out/'wet_plc_trace.jsonl').open('x',buffering=1)
            self.dose=None;self.request={L:0. for L in self.lane_heads}
            if cfg.get('dose_grant'):
                from sim.materialflow.dose_grant import DoseTwin
                self.dose=DoseTwin(self.lane_heads);self.wet_stats['dose_differences']=0
            if self.release_mode:self.wet_stats['release_hold_differences']=0
            if self.stop_key:self.wet_stats['planned_stop_differences']=0
        await self.owner.open()
        self.stream=(self.out/'line_res.csv').open('x',newline='',buffering=1)
        self.writer=csv.DictWriter(self.stream,fieldnames=self.spec['read_channels']);self.writer.writeheader()
        self.row={k:self.owner.snapshot[k] for k in self.spec['read_channels']};self.writer.writerow(self.row)
        while not self.joinable():
            if self.tick*self.dt>=cfg['maximum_join_s']:raise RuntimeError('Receiver never reached the join inventory')
            await self.advance()
        self.join_tick=self.tick;self.base=self.totals(self.row)
        (self.out/'join.json').write_text(json.dumps({'join_native_time_s':self.row['time'],'join_tick':self.tick,
            'receiver_kg':self.row['line[1].receiver.mass'],'phase':self.plc.lines[0].phase,'rule':cfg['join_receiver_kg'],
            **({'lines':[{'line':i,'receiver_kg':self.row[f'line[{i}].receiver.mass'],'phase':self.plc.lines[i-1].phase}
                for i in range(1,self.n_lines+1)],'lane_heads':self.lane_heads} if self.n_lines>1 else {}),
            **({'join_rule':self.join_rule,'released':[L.released for L in self.plc.lines]} if self.release_mode else {})})+'\n')
        return self.read()

    async def restore(self,cfg):
        """C3: continue a checkpointed line in a fresh process (see the module docstring)."""
        from sim.processnet.native_checkpoint import RestoredNativeIOOwner
        r=cfg['restore'];folder=Path(r['folder']);state=pickle.loads((folder/'worker_state.pkl').read_bytes())
        record=json.loads((folder/(r['label']+'.json')).read_text());src=Path(r['source_output'])
        self.cfg=cfg;self.dt=.1;self.out=Path(cfg['output']);self.out.mkdir(parents=True,exist_ok=False)
        self.configure(cfg)
        restore={'file':str(folder/(r['label']+'.mat')),'time':record['native_time_s'],'inputs':record['inputs']}
        self.owner=RestoredNativeIOOwner(Path(cfg['build']),self.out/'owner',self.spec,input_bridge=Path(cfg['input_bridge']),
            request_timeout=cfg.get('step_wall_timeout_s',120),restore=restore)
        for k in ('tick','payload','join_tick','base','row','plc','dose','request'):setattr(self,k,state[k])
        self.previous_transactions=state['transactions'];self.previous_native_requests=state['native_requests']
        self.wet=None;ack=None
        if cfg.get('wet_plc_port'):
            from sim.materialflow import wet_plc
            self.wp=wet_plc;self.wet_cfg=self.plc_config()
            self.wet=wet_plc.WetPLCClient(port=cfg['wet_plc_port'],release_hold=self.release_mode,planned_stop=bool(self.stop_key));self.wet.sequence=state['wet_sequence'];self.wet.transaction=state['wet_transaction']
            ack=self.wet.read(wet_plc.QW_BASE,1)[0]
            if ack!=state['wet_sequence']:raise RuntimeError(f"Restored PLC wet acknowledgement {ack} differs from the checkpoint sequence {state['wet_sequence']}")
            self.wet_stats=state['wet_stats'];self.wet_chain=hashlib.sha256()
            self.wet_log=(self.out/'wet_plc_trace.jsonl').open('x',buffering=1)
            for line in (src/'wet_plc_trace.jsonl').open():
                if json.loads(line)['tick']>=self.tick:break
                self.wet_chain.update(line.rstrip('\n').encode());self.wet_log.write(line)
        await self.owner.open()
        if self.owner.epoch!=record['owner_epoch']:raise RuntimeError('Restored owner epoch differs from the checkpoint')
        self.stream=(self.out/'line_res.csv').open('x',newline='',buffering=1)
        self.stream.writelines((src/'line_res.csv').open().read().splitlines(keepends=True)[:self.tick+2])
        self.writer=csv.DictWriter(self.stream,fieldnames=self.spec['read_channels'])
        restored={k:self.owner.snapshot[k] for k in self.spec['read_channels']}
        differing=sorted(k for k in restored if restored[k]!=self.row[k])
        (self.out/'join.json').write_text((src/'join.json').read_text())
        self.restore_record={'checkpoint':{k:record[k] for k in ('label','native_time_s','variables','mat_sha256','owner_epoch')},
            'tick':self.tick,'wet_sequence':getattr(self.wet,'sequence',None),'wet_ack':ack,'pre_step_differing_channels':differing}
        (self.out/'restore.json').write_text(json.dumps(self.restore_record,indent=1)+'\n')
        return self.read()

    async def checkpoint(self,folder):
        """C3: capture the native owner at this tick boundary and pickle this worker's state beside it."""
        from sim.processnet.native_checkpoint import capture
        folder=Path(folder);label='tick%d'%self.tick
        record,_=await capture(self.owner,folder,label)
        state={'tick':self.tick,'payload':self.payload,'join_tick':self.join_tick,'base':self.base,'row':self.row,'plc':self.plc,
            'dose':getattr(self,'dose',None),'request':getattr(self,'request',None),
            'transactions':{**getattr(self,'previous_transactions',{}),**self.owner.transactions},
            'native_requests':getattr(self,'previous_native_requests',0)+self.owner.native_requests}
        if self.wet:state.update(wet_sequence=self.wet.sequence,wet_transaction=self.wet.transaction,wet_stats=self.wet_stats)
        (folder/'worker_state.pkl').write_bytes(pickle.dumps(state))
        return {'label':label,'folder':str(folder),'tick':self.tick,'native_time_s':record['native_time_s'],
            'owner_epoch':record['owner_epoch'],'wet_sequence':state.get('wet_sequence'),'mat_sha256':record['mat_sha256'],
            'source_output':str(self.out)}

    def plc_connection(self,connect):
        if not self.stop_key or not self.wet:
            raise ValueError('No planned-stop PLC connection')
        if connect:
            if not getattr(self,'disconnected',False):raise RuntimeError('PLC link is still open')
            seq=self.wet.sequence
            self.wet=self.wp.WetPLCClient(port=self.cfg['wet_plc_port'],planned_stop=True)
            self.wet.sequence=seq
            if self.wet.read(self.wp.QW_BASE,1)[0]!=seq:raise RuntimeError('Wet PLC sequence changed across restart')
            self.disconnected=False
        else:
            if getattr(self,'disconnected',False):raise RuntimeError('PLC link already suspended')
            self.wet_log.flush();self.stream.flush()
            self.wet.close();self.disconnected=True
        return {'tick':self.tick,'seq':self.wet.sequence,'connected':connect}

    def joinable(self):
        if self.join_rule=='first_batch':
            # W3b: join once every line has released its first batch and its discharge has closed; later batches are
            # coupled by the release hold.
            return all(self.plc.lines[i-1].released>=1 and not self.plc.discharge[i]['open']
                and self.row[f'line[{i}].measuredReceiverMass']>=self.cfg['join_receiver_kg'] for i in range(1,self.n_lines+1))
        # Same batch-complete rule as F1 v2: join once the batch is released and the buffer discharge has closed.
        return all(self.plc.lines[i-1].phase=='done' and not self.plc.discharge[i]['open']
            and self.row[f'line[{i}].measuredReceiverMass']>=self.cfg['join_receiver_kg'] for i in range(1,self.n_lines+1))

    async def advance(self,fill=None):
        # Scan at the time of the observed row and apply from it, as setup/run_native_recipe does (F1-qualified timing).
        seen={k:self.row[k] for k in self.public}
        dose=bool(getattr(self,'dose',None))  # the grant twin exists only with the PLC dose coupling or python_grant
        if dose:self.request={L:float(fill[L]) for L in self.lane_heads} if fill is not None else {L:0. for L in self.lane_heads}
        if self.wet and self.tick:cmd=self.wet_scan(seen)
        elif getattr(self,'python_grant',False) and self.tick:cmd=self.grant_scan(seen)
        else:cmd=self.plc.scan(self.tick*self.dt,seen,self.payload) if self.tick else None;cmd=dict(self.payload if cmd is None else cmd)
        if fill is not None and not dose:cmd.update({self.heads[L]:float(fill[L]) for L in self.lane_heads})
        if cmd!=self.payload:self.payload=cmd;await self.owner.stage(f'native-line-{self.tick}',dict(cmd))
        self.tick+=1;row=await self.owner.advance_to(self.tick*self.dt)
        self.row={k:row[k] for k in self.spec['read_channels']};self.writer.writerow(self.row)

    def grant_scan(self,seen):
        # W3b wet-only evidence: the grant twin grants the heads from the requests, as the plant program's grant blocks do;
        # the hold reads its states of the previous scan, before the recipe scan (same order as the plant program).
        rh.update(self.plc,self.dose,self.lane_heads,seen)
        scanned=self.plc.scan(self.tick*self.dt,seen,self.payload);cmd=dict(self.payload if scanned is None else scanned)
        self.dose.scan(self.tick,self.plc,seen,self.request)
        for k in self.all_heads:cmd[k]=0.
        for L in self.lane_heads:cmd[self.heads[L]]=self.dose.lanes[L].fill
        return cmd

    def wet_scan(self,seen):
        # C1: the PLC commands; RecipePLC is the twin witness on the same quantized row and the staged "current".
        wp=self.wp;st=self.wet_stats;t0=time.perf_counter()
        qw,ql,regs=self.wet.exchange(self.tick,self.wet_cfg,seen);ms=(time.perf_counter()-t0)*1e3
        cmd,status,numbers=wp.decode(qw,ql,self.n_lines)
        st['transactions']+=1;st['last_tick']=self.tick;st['first_tick']=st['first_tick'] or self.tick
        st['exchange_wall_s']+=ms/1e3;st['max_exchange_ms']=max(st['max_exchange_ms'],ms)
        bad=(status['configured']!=1 or status['safe_latched'] or status['fault'] or ql[0]!=self.tick
             or status['config_echo']!=[self.wet_cfg['lines'],self.wet_cfg['purge']]+self.wet_cfg['steps'])
        plc={k:cmd[k]/1000 for k in self.payload}
        quantized={k:wp.dequantize(wp.quantize(v)) for k,v in seen.items()}
        if self.release_mode:rh.update(self.plc,self.dose,self.lane_heads,quantized)  # W3b: W_RHold1/2, before the recipe scan
        if self.stop_key:
            stop_image=ps.decode(qw)
            self.stop_image=stop_image
            ps.set_wet_hold(self.plc,bool(stop_image['hold']))
        scanned=self.plc.scan(self.tick*self.dt,quantized,self.payload);twin=dict(self.payload if scanned is None else scanned)
        diff={k:(plc[k],twin[k]) for k in twin if k not in self.all_heads and plc[k]!=twin[k]}
        if self.dose:diff.update({k:(plc[k],0.) for k in self.all_heads if k not in self.heads.values() and plc[k]!=0.})  # unmapped heads stay closed
        extra={}
        if self.dose:
            self.dose.scan(self.tick,self.plc,quantized,self.request);ddiff=self.dose.compare(cmd,status,numbers)
            st['dose_differences']+=bool(ddiff);diff.update({'dose.'+k:v for k,v in ddiff.items()})
            extra={'req':[self.request[L] for L in self.lane_heads],'dose':[self.dose.lanes[L].state for L in self.lane_heads]}
        if self.release_mode:
            rq=rh.decode(qw,ql);rdiff=rh.compare(rq,rh.image(self.plc))
            st['release_hold_differences']+=bool(rdiff);diff.update(rdiff);extra['rq']=[rq['hold'],rq['held'],rq['episodes']]
        if self.stop_key:
            quiet={i:ps.head_quiet(self.dose.lanes[lane].state,quantized[f'line[{i}].measuredReceiverMass'])
                   for lane,(i,_) in self.lane_heads.items()}
            pdiff=ps.compare(stop_image,ps.image(ps.held_codes(self.plc,quiet),bool(stop_image['hold'])))
            st['planned_stop_differences']+=bool(pdiff);diff.update(pdiff)
            # The dry state is independently matched to this word in the combined reader.
            extra.update(planned_stop=stop_image,written=regs)
        plc_phase=wp.PHASES[status['lines'][1]['phase']];twin_phase=self.plc.lines[0].phase
        if self.n_lines>1:
            phases=[wp.PHASES[status['lines'][i]['phase']] for i in range(1,self.n_lines+1)];twins=[x.phase for x in self.plc.lines]
            extra={**extra,'plc_phases':phases,'twin_phases':twins};disagree=phases!=twins
        else:disagree=plc_phase!=twin_phase
        st['protocol_errors']+=bool(bad);st['command_differences']+=bool(diff);st['phase_disagreements']+=disagree
        line=json.dumps({'tick':self.tick,'seq':self.wet.sequence,'qw':qw,'ql':ql,'exchange_ms':round(ms,3),'diff':sorted(diff),
            'plc_phase':plc_phase,'twin_phase':twin_phase,**extra},separators=(',',':'))
        self.wet_chain.update(line.encode());self.wet_log.write(line+'\n')
        if bad or diff:raise RuntimeError(f'Wet PLC divergence at tick {self.tick}: protocol_error={bool(bad)} diff={diff}')
        if self.cfg.get('report_grants'):
            self.public_grants={'wet_tick':self.tick,**{
                lane:{'batch':int(status['lines'][i]['released']),
                      'granted':bool(status['heads'][str(i)+head]['state']==2)}
                for lane,(i,head) in self.lane_heads.items()}}
        out=dict(plc)
        if not self.dose:
            for k in self.all_heads:out[k]=self.payload[k]  # C1: the heads follow the dry fillers (set by advance), never the wet program
        return out

    def totals(self,r):
        hw=self.hw;m=sum(r[x+'.mass'] for x in hw['nodes']);tr=sum(r[x+'.tracerMass'] for x in hw['nodes'])
        e=sum(r[x+'.energy'] for x in hw['nodes'])+sum(r[c+'.storedEnergy'] for c in ['hot','cold'])
        w=sum(r[x+'.work'] for x in hw['pumps'])+sum(r[x+'.mechanicalExchange'] for x in hw['nodes'] if x not in hw['pumps'])
        w+=sum(r[c+'.'+f] for c in ['hot','cold'] for f in ['sourceHeat','pumpWork','ambientHeat','mechanicalExchange'])
        return {'mass':m,'tracer':tr,'energy':e,'exchange':w}

    def read(self):
        r=self.row;tot=self.totals(r);lanes={}
        for L,(n,H) in self.lane_heads.items():
            h=f'line[{n}].fill{H}.';plant=L=='A'
            lanes[L]={'bufferMass':r[f'line[{n}].receiver.mass'],'hoseMass':r[h+'mass'],'cupMass':0.,
                'storedMass':tot['mass'] if plant else 0.,'storedTracer':tot['tracer'] if plant else 0.,'storedEnergy':tot['energy'] if plant else 0.,
                'valvePosition':r[h+'drive.position'],'nozzleFlow':r[h+'massFlow'],
                'nozzleFraction':r[f'line[{n}].receiver.tracerMass']/r[f'line[{n}].receiver.mass'],'nozzleEnthalpy':0.,'nozzleDensity':r[f'line[{n}].productDensity'],
                'outletMass':r[h+'transferredMass'],'outletTracer':r[h+'transferredTracer'],'outletEnergy':r[h+'transferredEnthalpy'],
                'inletMass':0.,'inletTracer':0.,'inletEnergy':0.,'mechanicalExchange':tot['exchange']-self.base['exchange'] if plant else 0.}
            if set(lanes[L])!=set(FIELDS):raise ValueError('Lane snapshot does not match the dosing contract')
        extra={'planned_stop':self.stop_image} if self.stop_key else {}
        return {'time':round((self.tick-self.join_tick)*self.dt,10),'native_time_s':r['time'],'dt':self.dt,'solver_events':0,'root_counts':[],**lanes,**extra}

    async def step(self,commands):
        if set(commands)!={'A','B'} or any(not 0<=v<=1 for v in commands.values()):raise ValueError('Explicit bounded two-lane valve commands required')
        await self.advance(commands);return self.read()

    async def close(self):
        if getattr(self,'stream',None):self.stream.close()
        txs={**getattr(self,'previous_transactions',{}),**self.owner.transactions}
        result={'transactions':txs,'native_requests':getattr(self,'previous_native_requests',0)+self.owner.native_requests,
            'controller_log':[e for L in self.plc.lines for e in L.log],'final_phase':self.plc.lines[0].phase,
            'join_tick':getattr(self,'join_tick',None),'last_tick':self.tick,'whole_testbed_qualified':False}
        if getattr(self,'restore_record',None):result['restored_from']=self.restore_record
        if getattr(self,'release_mode',False):
            result['release_hold']={'key':self.release_key,'join_rule':self.join_rule,'python_grant':self.python_grant,
                'lines':[{'line':L.line,'released':L.released,'held_episodes':L.held_episodes,'last_release_heel_kg':L.release_heel_kg,
                    'events':[e for e in L.log if e.get('event') in ('release_held','release_hold_released','charge_plan')]} for L in self.plc.lines]}
        if getattr(self,'wet',None):
            self.wet_log.close()
            try:self.wet.close()
            except OSError:pass
            st=self.wet_stats;result['wet_plc']={**st,'port':self.cfg['wet_plc_port'],'trace_sha256_chain':self.wet_chain.hexdigest(),
                'mean_exchange_ms':round(st['exchange_wall_s']/max(st['transactions'],1)*1e3,3)}
        await self.owner.close(graceful=True);result['native_process_exit_code']=self.owner.process.returncode
        (self.out/'result.json').write_text(json.dumps(result,indent=2,allow_nan=False,default=str)+'\n')


def main():
    protocol=os.fdopen(os.dup(sys.stdout.fileno()),'w',buffering=1)
    os.dup2(sys.stderr.fileno(),sys.stdout.fileno());loop=asyncio.new_event_loop();line=None;last=0;cached=None;restored_sequence=None
    try:
        while True:
            # C3 revision (c3_v1_seg2): wait for the next request inside the event loop, so the OPC UA client's secure-channel
            # renewal keeps running while the bridge is idle (the plant server times a channel out after 10 min).
            text=loop.run_until_complete(loop.run_in_executor(None,sys.stdin.readline))
            if not text:break
            request=json.loads(text);seq=request['sequence'];op=request['operation'];payload=request['payload']
            if cached and seq==last:
                if cached[0]!=request:raise ValueError('Altered request replay')
                response=cached[1]
            else:
                if seq!=last+1:raise ValueError('Out-of-order native-line transaction')
                try:
                    result=None
                    if op=='initialize':
                        if line:raise ValueError('Already initialized')
                        line=NativeLine()
                        if payload.get('restore'):
                            # C3: the bridge continues its own numbering from the checkpoint call.
                            result=loop.run_until_complete(line.restore(payload));restored_sequence=payload['restore']['bridge_sequence']
                        else:result=loop.run_until_complete(line.open(payload))
                    elif op=='checkpoint':result=loop.run_until_complete(line.checkpoint(payload['folder']))
                    elif not line:raise ValueError('Not initialized')
                    elif op in ('plc_reconnect','plc_disconnect'):result=line.plc_connection(op=='plc_reconnect')
                    elif op=='step':
                        loop.run_until_complete(line.step(payload['commands']))
                        if line.cfg.get('report_grants'):result=line.public_grants
                    elif op=='close':loop.run_until_complete(line.close())
                    else:raise ValueError('Unknown native-line transaction')
                    response={'sequence':seq,'ok':True,'result':result,'snapshot':line.read()}
                except Exception as exc:
                    traceback.print_exc();response={'sequence':seq,'ok':False,'error':repr(exc)}
                last=seq;cached=(copy.deepcopy(request),response)
                if restored_sequence is not None:last=restored_sequence;restored_sequence=None;cached=None
            protocol.write(json.dumps(response,allow_nan=False)+'\n')
            if op=='close' or not response['ok']:break
    finally:
        if line and op!='close':
            try:loop.run_until_complete(line.close())
            except Exception:traceback.print_exc()


if __name__=='__main__':main()
