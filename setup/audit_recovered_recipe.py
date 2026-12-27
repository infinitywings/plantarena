"""Independent one-pass H-fix recipe/CIP witness for the recovered liquid bench.

Uses only the credited wet grid. Reconstruct the controller's guards from
public readings at k, compare its action at k+1, and test the actual process
using private inventories. No outlet credit or recipe repair is supplied.
The inherited treatment and rinse checks are those of audit_native_line_filling
and audit_native_line_readback. Neither chemical assay nor sanitation is proven.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import hashlib
import json
import math

RECIPES = {'R1':(20.,.30,328.15,180.),'R2':(18.,.60,333.15,240.)}
SENSORS = ('measuredMixMass','measuredReactorMass','measuredBufferMass',
           'measuredReceiverMass','measuredFraction1','measuredFraction2')
HEADS = ('A','B')
ORIGINS = ('[1]','[2]')
PLAN = 'e24574a47566b3ee2bae85e49a394257383c12d0c3182e4e140c2ea92718b0c7'
FIELDS = 'c4180758ad1598e6f3a5698f3172ab326fa5049334e6796653887f0f2d4b2512'


def _hash(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def _same(left,right):
    if type(right) is float:
        return type(left) in (int,float) and math.isclose(left,right,rel_tol=1e-12,abs_tol=1e-12)
    return type(left) is type(right) and left==right


def _history(actual, expected):
    """Ignore prose, but refuse a stall promoted into a routine transfer."""
    if not isinstance(actual,list) or len(actual)!=len(expected):
        return 'event count'
    for j,(a,e) in enumerate(zip(actual,expected)):
        if not isinstance(a,dict):
            return f'event {j} shape'
        if 'STALL' in str(a.get('why','')).upper() or 'STALL' in str(a.get('event','')).upper():
            return f'event {j} stalled'
        for k,v in e.items():
            if not _same(a.get(k),v):
                return f'event {j} {k}'
        if set(a)-set(e)-{'why'}:
            return f'event {j} unexpected fields'
    return None


def _edge(set_now,clear_now,prior):
    latched,old_set,old_clear=prior
    if set_now and not old_set:
        latched=True
    elif clear_now and not old_clear:
        latched=False
    return latched,set_now,clear_now


def _meter(row,prefix,k,quantity='Mass'):
    return row[prefix+k+'.transferred'+quantity]


class _Line:
    def __init__(self,index,plan):
        self.index=index
        self.design=plan['program'][index-1]
        self.g=plan['gates']
        self.names=self.design['sequence'].split(',')
        self.p=f'wet.line[{index}].'
        self.head=HEADS[index-1]
        self.hot=f'wet.hot.deliveredHeat[{index}]'
        self.cold=f'wet.cold.deliveredHeat[{index}]'
        self.true=f'wet.reactorTemperature[{index}]'
        self.sensor=f'wet.measuredReactorTemperature[{index}]'
        self.phase='wait'
        self.step=0
        self.entered=0.
        self.hold=0.
        self.blocked=False
        self.dosing=False
        self.tail=None
        self.buffer_mark=None
        self.low=self.high=(False,False,False)
        self.expected=[]
        self.batches=[]
        self.cip={}
        self.holds=[]
        self.faults={}
        self.exposure=Counter()
        self.first_draw=[None,None]
        self.waste_peak=0.
        self.waste_gap=0.
        self.recycle=0.
        self.held_flow=0.
        self.discharging=False

    def assert_at(self,ok,code,tick):
        if not ok:
            self.faults.setdefault(code,tick/10)

    def enters(self,stage,t,step=None):
        if step is not None:
            self.step=step
        self.expected.append({'line':self.index,'step':self.step,'time_s':round(t,1),
            'program_step':self.names[self.step] if self.step<3 else None,'from':self.phase,'to':stage})
        self.phase=stage
        self.entered=t

    def event(self,name,t,**details):
        self.expected.append(dict(event=name,line=self.index,step=self.step,time_s=round(t,1),**details))

    def physical(self,tick,z):
        p=self.p
        i=self.index
        def val(name):
            return z[p+name]
        lo,hi=sorted((val('mix1.level'),val('mix2.level')))
        mid=(lo+hi)/2
        if tick:
            self.high=_edge(hi>.85,hi<.8,self.high)
            self.low=_edge(mid<.015,mid>.04,self.low)
        else:
            self.high=(False,hi>.85,hi<.8)
            self.low=(False,mid<.015,mid>.04)
        rx,buf,rcv=val('reactor.level'),val('buffer.level'),val('receiver.level')
        signals=dict(inletHigh=self.high[0],recirculationLow=val('mix1.level')<.015,
                     reactorHigh=rx>.85,bufferHigh=buf>.68,receiverHigh=rcv>.85,
                     receiverLow=rcv<.015,wasteHigh=val('waste.level')>.85,
                     temperatureHigh=z[self.true]>343.15)
        for k,v in signals.items():
            self.assert_at(val(k)==v,'switch.'+k,tick)
            if v:
                self.exposure[k]+=1
        if tick:
            self.assert_at(not any(signals[k] for k in ('wasteHigh','receiverHigh','temperatureHigh')),
                           'thermal_or_destination_high',tick)
        blocks=[signals['inletHigh'],signals['inletHigh'],signals['inletHigh'] or signals['recirculationLow'],
                signals['reactorHigh'] or self.low[0],signals['bufferHigh'] or rx<.015 or signals['temperatureHigh'],
                signals['receiverHigh'] or buf<.015]
        for n,disabled in enumerate(blocks,1):
            requested=z[f'applied[{n+2+(i-1)*6}]']
            self.assert_at(val(f'effective[{n}]')==(0 if disabled else requested),f'interlock.{n}',tick)
        for label,channel,disabled in [('Waste',22+i,signals['wasteHigh'] or rx<.015),
                                       ('FillA',24+i,signals['receiverLow']),('FillB',26+i,signals['receiverLow'])]:
            self.assert_at(val('effective'+label)==(0 if disabled else z[f'applied[{channel}]']),
                           'interlock.'+label,tick)
        q=val('waste.mass')
        self.waste_peak=max(self.waste_peak,q)
        self.waste_gap=max(self.waste_gap,abs(q-.5-_meter(z,p,'toWaste')))
        self.assert_at(q>=0 and val('waste.level')<1 and self.waste_gap<=self.g['mass_kg'],'waste_stock',tick)
        self.assert_at(abs(val('waste.tracerMass')-_meter(z,p,'toWaste','Tracer'))<=self.g['marker_kg'],
                       'waste_marker',tick)
        for j,tag in enumerate(ORIGINS):
            self.assert_at(abs(val('waste.originMass'+tag)-_meter(z,p,'toWaste','Origin'+tag))
                           <=self.g['origin_kg'],'waste_origin'+tag,tick)
            crossed=_meter(z,p,'stockFeed','Origin'+tag)
            if crossed>self.g['origin_witness_kg'] and self.first_draw[j] is None:
                self.first_draw[j]=tick/10
            self.assert_at(-self.g['origin_kg']<=crossed<=z['wet.admittedOrigin'+tag]+self.g['origin_kg'],
                           'draw_before_admission'+tag,tick)
        hot=z[f'applied[{17+2*i}]']
        cold=z[f'applied[{18+2*i}]']
        self.assert_at(not(hot and cold),'simultaneous_heating_and_cooling_commands',tick)
        self.assert_at(not(val('effective[5]') and val('effectiveWaste')),'waste_product_overlap',tick)
        self.assert_at(not(val('effective[1]') and val('effective[2]')),'water_stock_overlap',tick)
        self.exposure['hot_requested']+=int(hot)
        self.exposure['cold_requested']+=int(cold)

    def charge(self,t,z):
        p=self.p
        recipe=self.names[self.step]
        kilograms,share,_,_=RECIPES[recipe]
        heel=z[p+'measuredBufferMass']+z[p+'measuredReceiverMass']
        allowance=1.75 if self.step else heel
        previous=RECIPES[self.names[0]][1] if self.step else 0.
        reactor=z[p+'measuredReactorMass']
        estimate=kilograms+reactor-1.8-1
        planned=share+(share-previous)*allowance/estimate
        self.target=min(max(planned*(kilograms+reactor),0.),kilograms-z[p+'measuredMixMass'])
        self.hold=0.
        self.event('charge_plan',t,planned_batch_share=planned,downstream_heel_kg=allowance,
                   assumed_downstream_share=previous,delivered_batch_kg=estimate,
                   measured_downstream_heel_kg=heel,heel_basis='planning' if self.step else 'measured')
        self.batches.append(dict(recipe=recipe,charge_s=round(t,1),planned_share=planned,stock_target_kg=self.target,
            measured_downstream_heel_kg=heel,planning_heel_kg=allowance,true_band_samples=0,stage_s={},
            first_increment_s=[None,None],complete=False))
        self.begin=z
        self.enters('water',t)

    def close_batch(self,k,z):
        p=self.p
        batch=self.batches[-1]
        def delta(tag,quantity='Mass'):
            return _meter(z,p,tag,quantity)-_meter(self.begin,p,tag,quantity)
        delivered=delta('toBuffer')
        marker=delta('toBuffer','Tracer')
        ratio=marker/(delivered*2e-6) if delivered>0 else None
        hold=batch['true_band_samples']/10
        recipe=batch['recipe']
        draws=[delta('stockFeed','Origin'+tag) for tag in ORIGINS]
        batch.update(complete=True,end_s=k/10,true_in_band_hold_s=hold,
                     receiver_transfer_kg=delta('toReceiver'),stock_draw_kg=delta('stockFeed'),
                     water_draw_kg=delta('waterFeed'),mix_to_reactor_kg=delta('toReactor'),
                     buffer_received_kg=delivered,stock_equivalent_share=ratio,
                     stock_origin_kg=draws,buffer_marker_kg=marker,
                     reactor_heel_kg=z[p+'reactor.mass'])
        for check,ok in {
            'hold':hold>=RECIPES[recipe][3], 'temperature':batch['release_true_K']<=309.15+.5,
            'batch_delivered':delivered>=15., 'share':ratio is not None and abs(ratio-batch['planned_share'])<=.03,
            'charge':batch['stock_draw_kg']>self.g['dual_stock_draw_kg'] and batch['water_draw_kg']>0,
            'physical_transfer':batch['mix_to_reactor_kg']>.05 and
                                delta('toReactor','Tracer')>1e-10,
            'heat_witness':batch['heat_J']>0 and batch['cooling_J']<0,
        }.items():
            self.assert_at(ok,recipe+'.'+check,k)
        if self.step==2:
            for j,value in enumerate(draws):
                self.assert_at(value>self.g['origin_witness_kg'],f'no_second_batch_origin_{j+1}',k)
            self.enters('done',k*.1,3)
        else:
            self.enters('wait',k*.1,1)
            self.cip=dict(start_s=k/10,rinses=[],true_hot_samples=0,complete=False)
            self.clean_start=z
            self.rinse(k,z)

    def rinse(self,k,z):
        self.rinse_start=z
        self.cip['rinses'].append(dict(start_s=k/10))
        self.enters('cip_fill',k*.1)

    def after_drain(self,k,z):
        p=self.p
        r=self.cip['rinses'][-1]
        def delta(name):
            return _meter(z,p,name)-_meter(self.rinse_start,p,name)
        r.update(end_s=k/10,water_kg=delta('waterFeed'),reactor_receipt_kg=delta('toReactor'),
                 waste_receipt_kg=delta('toWaste'),remaining_reactor_kg=z[p+'reactor.mass'])
        self.assert_at(min(r['water_kg'],r['reactor_receipt_kg'],r['waste_receipt_kg'])>0,
                       'rinse_missing_receipt',k)
        if len(self.cip['rinses'])<3:
            self.rinse(k,z)
            return
        self.enters('wait',k*.1,2)
        b=self.batches[0]
        previous=b['stock_equivalent_share']
        fraction=z[p+'reactor.tracerMass']/z[p+'reactor.mass']
        drained=_meter(z,p,'toWaste')-_meter(self.clean_start,p,'toWaste')
        hot=self.cip['true_hot_samples']/10
        self.cip.update(end_s=k/10,complete=True,hot_s=hot,reactor_heel_fraction=fraction,
                        prior_marker_fraction=previous*2e-6 if previous else None,drained_kg=drained,
                        to_buffer_tail_kg=_meter(z,p,'toBuffer')-_meter(self.clean_start,p,'toBuffer'),
                        stock_feed_tail_kg=_meter(z,p,'stockFeed')-_meter(self.clean_start,p,'stockFeed'))
        self.assert_at(hot>=59.5,'rinse_hot_time',k)
        self.assert_at(drained>=10.,'rinse_drain',k)
        self.assert_at(bool(previous) and fraction<=.10*previous*2e-6,'rinse_marker',k)

    def guard(self,k,z):
        """Public sensor transition witness. Read the previous head state for W3b."""
        t=k*.1
        p=self.p
        mix,reactor,buf,receiver,f1,f2=[z[p+n] for n in SENSORS]
        sensor=z[self.sensor]
        if self.phase=='done':
            return
        if self.step==1:
            r=self.cip['rinses'][-1]
            if self.phase=='cip_fill' and mix>=self.rinse_start[p+'measuredMixMass']+4:
                r.update(transfer_s=k/10,measured_charge_kg=mix-self.rinse_start[p+'measuredMixMass'])
                self.enters('cip_transfer',t)
                self.mark=(t,mix)
            if self.phase=='cip_transfer' and self.transfer(k,mix):
                self.enters('cip_heat' if len(self.cip['rinses'])==1 else 'cip_drain',t)
                if self.phase=='cip_drain':
                    r['drain_s']=k/10
            if self.phase=='cip_heat' and sensor>=318.15:
                self.enters('cip_circulate',t)
                r['circulate_s']=k/10
            if self.phase=='cip_circulate':
                if t-self.entered>=60:
                    self.enters('cip_drain',t)
                    r['drain_s']=k/10
                elif k-round(10*self.entered)<600 and z[self.true]>=318.15:
                    self.cip['true_hot_samples']+=1
            if self.phase=='cip_drain' and reactor<=.6:
                self.after_drain(k,z)
            return
        earliest=self.design['second_charge_not_before_s' if self.step else 'start_s']
        if self.phase=='wait':
            if t<earliest:
                return
            self.charge(t,z)
        batch=self.batches[-1]
        kg,_,setpoint,required=RECIPES[batch['recipe']]
        if self.phase=='water' and mix>=kg-self.target:
            self.enters('stock',t)
        if self.phase=='stock' and mix>=kg:
            self.enters('mix',t)
        if self.phase=='mix' and t-self.entered>=120. and abs(f1-f2)<3e-8:
            batch.update(mix_s=round(t-self.entered,1),sensor_fraction_gap=abs(f1-f2))
            self.enters('transfer',t)
            self.mark=(t,mix)
        if self.phase=='transfer' and self.transfer(k,mix):
            self.enters('heat',t)
            self.heat_open=z[self.hot]
        if self.phase=='heat' and sensor>=setpoint-1.5:
            self.enters('hold',t)
        if self.phase=='hold':
            if abs(sensor-setpoint)<=1.:
                self.hold+=.1
            if self.hold>=required:
                batch.update(heat_J=z[self.hot]-self.heat_open,controller_in_band_s=round(self.hold,1))
                self.cold_open=z[self.cold]
                self.enters('cool',t)
            elif abs(z[self.true]-setpoint)<=1.:
                batch['true_band_samples']+=1
        if self.phase=='cool' and sensor<=309.15:
            held=self.step==2 and (self.discharging or self.dosing or self.tail is not None or receiver>=1.99775)
            if held!=self.blocked:
                self.event('release_held' if held else 'release_hold_released',t,receiver_kg=receiver,buffer_kg=buf)
                self.holds.append(dict(tick=k,held=held,receiver_kg=receiver,buffer_kg=buf,
                                  dose=self.dosing,settling=self.tail is not None,discharging=self.discharging))
                self.blocked=held
            if not held:
                batch.update(release_true_K=z[self.true],release_sensor_K=sensor,cooling_J=z[self.cold]-self.cold_open,
                             release_heel_kg=receiver+buf)
                self.enters('release',t)
        if self.phase=='release' and reactor<=1:
            self.close_batch(k,z)
        if self.step in (0,2):
            batch['stage_s'].setdefault(self.phase,k/10)

    def transfer(self,k,mix):
        t=k*.1
        if t-self.mark[0]>=60.:
            if self.mark[1]-mix<.05:
                self.assert_at(False,'transfer_stalled',k)
                return True
            self.mark=t,mix
        return mix<1.8

    def command(self,k,left,right):
        """The observed applied payload belongs to the interval starting at k."""
        i,p=self.index,self.p
        now=k*.1
        mix=left[p+'measuredMixMass']
        buf=left[p+'measuredBufferMass']
        stage=self.phase
        valve=[0]*5
        valve[0]=int(stage in ('water','cip_fill'))
        valve[1]=int(stage=='stock')
        valve[2]=int(stage in ('water','stock','mix','cip_fill') and mix>4.)
        valve[3]=int(stage in ('transfer','cip_transfer'))
        valve[4]=int(stage=='release' and buf<10.)
        hot,cold=int(stage in ('heat','cip_heat')),int(stage=='cool')
        if stage=='hold':
            err=left[self.sensor]-RECIPES[self.names[self.step]][2]
            hot,cold=int(err<-.5),int(err>.5)
            if .25<abs(err)<=.5:
                hot=left[f'applied[{17+2*i}]']
                cold=left[f'applied[{18+2*i}]']
        if self.discharging:
            if buf<.5:
                self.discharging=False
            elif now-self.buffer_mark[0]>=60.:
                if not valve[4] and self.buffer_mark[1]-buf<.02:
                    self.assert_at(False,'buffer_stalled',k)
                self.buffer_mark=(now,buf)
        elif buf>=2.:
            self.discharging=True
            self.buffer_mark=(now,buf)
        request=list(zip(range(3+6*(i-1),9+6*(i-1)),valve+[int(self.discharging)]))
        request.extend([(17+2*i,hot),(18+2*i,cold),(22+i,int(stage=='cip_drain'))])
        for n,expected in request:
            self.assert_at(right[f'applied[{n}]']==expected,'command_'+str(n),k)
        if self.blocked:
            self.held_flow+=abs(_meter(right,p,'toBuffer')-_meter(left,p,'toBuffer'))
        # A tail can outlast the falling command. Use the actual public meter,
        # not a nominal valve delay, to reconstruct the prior-scan busy bit.
        total=_meter(left,p,'fill'+self.head)
        opening=right[f'applied[{25 if i==1 else 28}]']
        self.assert_at(not right[f'applied[{27 if i==1 else 26}]'],'unused_fill_head',k)
        if self.tail is not None:
            if total>self.tail[1]+1e-6:
                self.tail=(now,total)
            if now-self.tail[0]>=.5:
                self.tail=None
        if opening and not self.dosing:
            self.assert_at(self.tail is None and self.step>0 and stage!='release' and not self.discharging
                            and left[p+'measuredReceiverMass']>=1.99775,'dose_interlock',k)
        if self.dosing and not opening:
            self.tail=now,total
        self.dosing=bool(opening)

    def observe(self,k,left,right):
        self.physical(k,right)
        if k<=1:
            return
        self.guard(k-1,left)
        self.command(k-1,left,right)
        if self.batches and not self.batches[-1]['complete']:
            active=self.batches[-1]
            for j,tag in enumerate(ORIGINS):
                delta=(_meter(right,self.p,'stockFeed','Origin'+tag)-
                       _meter(self.begin,self.p,'stockFeed','Origin'+tag))
                if delta>self.g['origin_witness_kg'] and active['first_increment_s'][j] is None:
                    active['first_increment_s'][j]=k/10
        flow=self.p+'recirculation.dischargeCheck.m_flow'
        self.recycle+=(left[flow]+right[flow])*.05
        if right[f'wet.hot.branchFlow[{self.index}]']>0 and right[f'wet.cold.branchFlow[{self.index}]']>0:
            self.exposure['both_branch_flows_positive']+=1

    def summary(self,last,actual,full):
        failures=dict(self.faults)
        discrepancy=_history(actual,self.expected)
        if discrepancy:
            failures['recorded_history']=discrepancy
        if full:
            if self.phase!='done' or len(self.batches)!=2 or not self.cip.get('complete'):
                failures['unfinished_recipe_sequence']=self.phase
            if self.recycle<=.05 or _meter(last,self.p,'toReceiver')<=.05:
                failures['physical_movement']='missing'
        return dict(line=self.index,stage=self.phase,observed_checks_passed=not failures,
                    failures=failures,events=deepcopy(self.expected),batches=deepcopy(self.batches),
                    cleaning=deepcopy(self.cip),release_holds=deepcopy(self.holds),held_to_buffer_abs_kg=self.held_flow,
                    recirculation_trapezoid_kg=self.recycle,physical_exposure_samples=dict(self.exposure),
                    first_stock_origin_s=list(self.first_draw),peak_waste_kg=self.waste_peak,
                    peak_waste_balance_error_kg=self.waste_gap,
                    stock_meter_kg=_meter(last,self.p,'stockFeed'),water_meter_kg=_meter(last,self.p,'waterFeed'),
                    stock_meter_origins_kg=[_meter(last,self.p,'stockFeed','Origin'+j) for j in ORIGINS])

class RecipeWitness:
    """Use add once per native wet grid row. report never advances the terminal scan."""
    def __init__(self,plan):
        if _hash(plan)!=PLAN:
            raise ValueError('Expected the frozen recovery_wet_control_v1 plan')
        self.plan=deepcopy(plan)
        self.g=self.plan['gates']
        self.count=0
        self.previous=None
        self.lines=[_Line(i,self.plan) for i in (1,2)]
        self.errors={}
        self.receipts=[None,None]
        self.crossed=[None,None]
        self.peaks=Counter()
        self.join=None

    def check(self,test,name):
        if not test:
            self.errors.setdefault(name,self.count/10)

    def add(self,row):
        k=self.count
        if len(row)!=618 or (not k and _hash(sorted(row))!=FIELDS):
            raise ValueError('Expected the 618 native channels')
        if not all(type(x) in (bool,float,int) and math.isfinite(x) for x in row.values()):
            raise ValueError('Missing, nonnumeric or nonfinite observation')
        if abs(row['time']-k/10)>self.g['clock_s'] or k>self.plan['stages']['production']*10:
            raise ValueError('Missing, repeated or extra wet tick')
        self.check(not row['rejectedCommits'],'rejected_commit')
        for a,b,limit in [('wet.admittedMass','rec.acceptedKg','mass_kg'),
                           ('wet.admittedTracer','rec.acceptedT','marker_kg'),
                           ('wet.admittedEnthalpy','rec.acceptedJ','energy_J')]:
            diff=abs(row[a]-row[b])
            self.check(diff<=self.g[limit],a)
            self.peaks[a]=max(self.peaks[a],diff)
        for i,tag in enumerate(ORIGINS):
            accepted=row['rec.acceptedOrigin'+tag]
            amount=row['wet.admittedOrigin'+tag]
            raw=row['wet.stock.raw.originMass'+tag]
            delta=abs(accepted-amount)
            self.peaks['admission'+tag]=max(self.peaks['admission'+tag],delta)
            self.check(delta<=self.g['origin_kg'],'origin_junction'+tag)
            if min(accepted,amount)>self.g['origin_witness_kg'] and self.receipts[i] is None:
                self.receipts[i]=k/10
            if raw>self.g['origin_witness_kg'] and self.crossed[i] is None:
                self.crossed[i]=k/10
            inventory=sum(row['wet.stock.'+v+'.originMass'+tag] for v in ('raw','suction','pump','header','bypass'))
            total=inventory+sum(row[L.p+'stockFeed.originMass'+tag]+_meter(row,L.p,'stockFeed','Origin'+tag)
                                for L in self.lines)
            self.peaks['stock_line'+tag]=max(self.peaks['stock_line'+tag],abs(total-amount))
            self.check(abs(total-amount)<=self.g['origin_kg'],'stock_line_balance'+tag)
        if k>1 and self.join is None:
            if all(L.step>0 and not L.discharging and self.previous[L.p+'measuredReceiverMass']>=6.
                   for L in self.lines):
                self.join=k-1
            else:
                self.check(not row['applied[25]'] and not row['applied[28]'],'premature_stand_release')
        for L in self.lines:
            L.observe(k,self.previous,row)
        self.previous=dict(row)
        self.count+=1

    def report(self, history):
        if not self.count or not isinstance(history,dict) or not isinstance(history.get('stages'),list) or len(history['stages'])!=2:
            raise ValueError('Expected credited rows and both line histories')
        full=self.count-1==10*self.plan['stages']['production']
        details=[L.summary(self.previous,h,full) for L,h in zip(self.lines,history['stages'])]
        failures=dict(self.errors)
        for row in details:
            for k,v in row['failures'].items():
                failures[f"line{row['line']}.{k}"]=v
        if full:
            if self.join is None:
                failures['join']='not observed'
            for i in range(2):
                arrival=self.receipts[i]
                mixed=self.crossed[i]
                for line in self.lines:
                    draw=line.batches[1]['first_increment_s'][i] if len(line.batches)>1 else None
                    if None in (arrival,mixed,draw) or not arrival<=mixed<draw:
                        failures[f'line{line.index}.admitted_then_drawn_{i+1}']='missing or out of order'
        ok=not failures
        return dict(passed=full and ok,complete=full,observed_checks_passed=ok,rows=self.count,
                    end_s=(self.count-1)/10,failures=failures,reasons=list(failures)+([] if full else ['incomplete_horizon']),
                    lines=details,stock_receipts_s=list(self.receipts),first_raw_stock_origin_s=list(self.crossed),
                    join_tick=self.join,peak_errors=dict(self.peaks),
                    basis='Frozen wet recovery control and H-fix recipe, rinse, movement and protection checks. '
                          'Cumulative in-band duration, not continuous sterilization. Origin and thermal states '
                          'are evaluator readings only. No physical pot, package, assay, outlet or customer credit.',
                    admitted=False,whole_testbed_qualified=False,formal_rank=None)
