"""Follow the two admitted S102 origins through a digest-bound live05 checkpoint.

Run with -I -S -B. The 5160 s reference comes from the frozen archives. A
later sample must match its external monitor digest and native byte count.
A transfer threshold is an observation only. No product credit is awarded.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import zipfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(HERE))
import review_recovery_windows as upstream
from review_wet_progress import decode, require

BASE=ROOT/'outputs/plantarena_recovery_20261222'
MONITOR=BASE/'monitor'
START=51600
REFERENCE='a0c84a6fd30e5c8d883e0121b0e2b737f2a89115f801579db86a7684c19771fb'
NATIVE='e0031ec6c154687d7aaf913b1d9ca9dd804cadf74401cd47b00bf73fe33e26dd'
HEADER='2c6cede83630f89a50d1234990c931a33fedf71836a2f422b4c058b02eda98d0'
REG='562c88441021ff0f04546acd77a5f1f9235751502e199104fe6a7c99106551c1'
READER='68bf42d80d120d1b1aeb91a522ecf3a064a7a8c40222a620f922b2d787155123'
POLICY='04a8a9dc06316a85e4a6c494e2d0356adc510987de97cfb2bdecce9dcb3d089c'
LIMITS=dict(verified=False,admitted=False,formal_rank=None,eligible=False,
            physical_body=False,customer_release=False,whole_testbed_qualified=False)
TAGS=('[1]','[2]')
LANES=('wet.line[1].','wet.line[2].')
METERS=('waterFeed','stockFeed','toReactor','toBuffer','toReceiver','toWaste','fillA','fillB')
ZONES={
    'mix':(('mix1','mix2','suction','recirculation','circulation','equalizer','toReactor'),
           ('stockFeed','waterFeed'),('toReactor',)),
    'reactor':(('reactor','toBuffer','toWaste'),('toReactor',),('toBuffer','toWaste')),
    'buffer':(('buffer','toReceiver'),('toBuffer',),('toReceiver',)),
    'receiver':(('receiver','fillA','fillB'),('toReceiver',),('fillA','fillB')),
    'waste':(('waste',),('toWaste',),())}
STORES=tuple(key for names,_,_ in ZONES.values() for key in names)
SUPPLY=('wet.stock.raw','wet.stock.header','wet.stock.pump','wet.stock.suction','wet.stock.bypass',
        *(p+'stockFeed' for p in LANES))
NAMES=set(upstream.NAMES)|{'wet.stock.raw.mass','wet.reverseMass'}
for key in ('wet.stock.raw',*SUPPLY):
    NAMES.update(key+'.originMass'+tag for tag in TAGS)
for lane in LANES:
    NAMES.add(lane+'measuredReactorMass')
    for name in STORES:
        NAMES.update(lane+name+'.originMass'+tag for tag in TAGS)
    for name in METERS:
        NAMES.add(lane+name+'.transferredMass')
        NAMES.update(lane+name+'.transferredOrigin'+tag for tag in TAGS)
NAMES.update(f'applied[{index}]' for index in (*range(3,15),25,26,27,28))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def reference(name,pin):
    require(type(name) is str and re.fullmatch(r'live05-prefix[0-9]{2,4}\.json',name)
            and type(pin) is str and re.fullmatch('[0-9a-f]{64}',pin),'Expected a checkpoint basename and digest')
    path=MONITOR/name
    if not path.exists():
        path=upstream.OBSERVED/name
    require(path.is_file() and not path.is_symlink(),'Missing checkpoint')
    raw=path.read_bytes()
    require(sha(raw)==pin,'Unexpected owner checkpoint digest')
    report=decode(raw)
    end=report['through_tick']
    require(type(end) is int and START<=end<=115000 and end%100==0 and report['samples']==end+1
            and report['through_s']==end/10 and report['registration_sha256']==REG
            and report['monitor_sha256']==READER and report['verified'] is False and
            report['admitted'] is False and report['source_threshold_kg']==1e-6,'Different observation protocol')
    failures=report['balance']['failures']
    require('balance' in report['issues'] and
            [(x['sample'],x['check']) for x in failures[:3]]==[(28787,'phase_energy_J'),
            (28791,'whole_energy_J'),(34199,'wet_energy_J')],'Prior energy failures missing')
    return report


def bounded(stream,size):
    """Stop exactly at the sealed bytes, ignoring all subsequent appends."""
    require(type(size) is int and 0<size<2_000_000_000,'Invalid prefix length')
    left=size
    while left:
        line=stream.readline(min(left,65536))
        require(line.endswith(b'\r\n') and len(line)<65536,'Truncated checkpoint')
        left-=len(line)
        yield line


def source(report,suffix,suffix_sha):
    end=report['through_tick']
    size=report['source_prefixes']['native.csv']['bytes']
    if suffix:
        require(end>START and suffix_sha and upstream.file_digest(suffix)==suffix_sha,'Suffix archive identity')
        yield from upstream.stream()
        member=f'rows51601-{end}.csv'
        with zipfile.ZipFile(suffix) as z:
            require(z.namelist()==[member] and z.getinfo(member).file_size==size-397012877,
                    'Extra members or wrong suffix length')
            with z.open(member) as f:
                yield from bounded(f,size-397012877)
    elif end==START:
        yield from upstream.stream()
    else:
        path=BASE/'live05/native.csv'
        require(path.is_file() and not path.is_symlink(),'Missing native stream')
        with path.open('rb') as f:
            yield from bounded(f,size)


def samples(report,suffix,suffix_sha):
    stream=source(report,suffix,suffix_sha)
    header=next(stream)
    require(sha(header)==HEADER,'Wrong capture columns')
    columns=header.decode('ascii').strip().split(',')
    indexes={name:columns.index(name) for name in sorted(NAMES)}
    digest=hashlib.sha256(header)
    size=len(header)
    count=0
    for raw in stream:
        digest.update(raw)
        size+=len(raw)
        fields=raw.rstrip().split(b',')
        require(len(fields)==618 and fields[indexes['rec.trip']]==b'False','Trip or malformed observation')
        z={name:float(fields[ix]) for name,ix in indexes.items() if name!='rec.trip'}
        require(all(map(math.isfinite,z.values())) and abs(z['time']-count*.1)<1e-7,'Missing or invalid wet step')
        z['rec.trip']=False
        if count==START:
            require(digest.hexdigest()==NATIVE and size==397012877,'Different opening history')
        count+=1
        yield z
    require(count==report['samples'] and report['source_prefixes']['native.csv']==
            dict(sha256=digest.hexdigest(),bytes=size),'Checkpoint extent or bytes disagree')


def packet(z,p,name):
    base=p+name+'.transferred'
    return (z[base+'Mass'],z[base+'Origin[1]'],z[base+'Origin[2]'])


def delta(a,b):
    return tuple(x-y for x,y in zip(a,b,strict=True))


def label(values):
    return dict(mass_kg=values[0],origin_kg=list(values[1:]),untagged_kg=values[0]-math.fsum(values[1:]))


def when(tick):
    return tick/10 if tick is not None else None


def same_grid(ticks,stamps,epsilon):
    """The owner keeps native time, while this reader indexes the 10 Hz output grid."""
    if type(stamps) is not list or len(ticks)!=len(stamps) or not 0<epsilon<.05:
        return False
    for k,value in zip(ticks,stamps,strict=True):
        if k is None:
            if value is not None:
                return False
        elif (type(k) is not int or type(value) not in (int,float) or not math.isfinite(value)
              or abs(value-k/10)>epsilon or round(value*10)!=k):
            return False
    return True


def lag(tick,previous):
    if tick is None or previous is None:
        return None
    return (tick-previous)/10


def first(tick,value,prior,threshold):
    return tick if prior is None and value>threshold else prior


def observation(path):
    """An observed prefix may be incomplete but no observed stage may skip its parent."""
    previous=None
    missing=False
    result=[]
    for stage,tick in path:
        if tick is None:
            missing=True
        else:
            require(not missing and (previous is None or tick>=previous),'Unordered evidence at '+stage)
        result.append(dict(stage=stage,first_s=when(tick),lag_s=lag(tick,previous)))
        previous=tick
    return result


class Slot:
    """Reconstruct the first quiet point only from visible command and totalizer edges.
    A slot that has not reached quiet cannot contribute a completed crossing.
    """
    def __init__(self):
        self.open=None
        self.close=None
        self.moved=None
        self.total=[0.,0.,0.]
        self.unassigned=[0.,0.,0.]
        self.earlier=[0.,0.,0.]
        self.confirmed=[]
        self.first_confirmed=[None,None]

    def update(self,tick,opening,prior,now,after_release,threshold):
        # A row k carries the command for [k-1, k). Quiet is checked at k-1.
        start=tick-1
        if self.open is None and opening:
            self.open=(start,prior,after_release)
        if self.open is not None and not opening:
            if self.close is None:
                self.close=self.moved=(start,prior)
            else:
                if prior[0]>self.moved[1][0]+1e-6:
                    self.moved=(start,prior)
                if start*.1-self.moved[0]*.1>=.5:
                    at,base,later=self.open
                    delivered=delta(prior,base)
                    if later:
                        require(self.close[1][0]-base[0]>=.997,'Premature second product closure')
                        self.total=[a+b for a,b in zip(self.total,delivered,strict=True)]
                        self.confirmed.append(dict(open_s=when(at),close_s=when(self.close[0]),
                                                   quiet_s=when(start),amount=label(delivered)))
                        for j in (0,1):
                            self.first_confirmed[j]=first(start,self.total[j+1],self.first_confirmed[j],threshold)
                    else:
                        self.earlier=[a+b for a,b in zip(self.earlier,delivered,strict=True)]
                    self.open=self.close=self.moved=None
        if self.close is not None:
            require(not opening,'New head command before quiet')
        if self.open is None:
            self.unassigned=[a+b for a,b in zip(self.unassigned,delta(now,prior),strict=True)]

    def report(self,last,baseline):
        pending=None
        current=(0.,0.,0.)
        if self.open:
            tick,base,later=self.open
            current=delta(last,base)
            pending=dict(open_s=when(tick),after_release=later,amount=label(current))
        expected=delta(last,baseline) if baseline is not None else (0.,0.,0.)
        residual=delta(expected,tuple(map(math.fsum,zip(self.total,self.unassigned,self.earlier,current,strict=True))))
        require(max(map(abs,residual))<=1e-10,'Unaccounted gross head motion')
        return dict(closed_after_release=self.confirmed,total_closed=label(self.total),
                    first_confirmed_s=list(map(when,self.first_confirmed)),pending=pending,
                    closed_before_release=label(self.earlier),partition_residual=label(residual),
                    idle_and_post_quiet=label(self.unassigned),
                    scope='Meter from opening to observed quiet. Independent stand and production gates still apply.')


def inventory_keys(p,tag):
    return {name:([p+v+'.originMass'+tag for v in stores],
                  [p+v+'.transferredOrigin'+tag for v in inlet],
                  [p+v+'.transferredOrigin'+tag for v in outlet])
            for name,(stores,inlet,outlet) in ZONES.items()}


def closure(z,keys):
    stores,inlet,outlet=keys
    return math.fsum(z[v] for v in stores+outlet)-math.fsum(z[v] for v in inlet)


class Lane:
    def __init__(self,i,policy):
        self.i=i
        self.p=LANES[i-1]
        self.head='fillA' if i==1 else 'fillB'
        self.other='fillB' if i==1 else 'fillA'
        self.g=policy['gates']
        self.earliest=10*policy['program'][i-1]['second_charge_not_before_s']
        self.sequence=['stockFeed','toReactor','reactor','toBuffer','toReceiver',self.head]
        self.hold=[inventory_keys(self.p,tag) for tag in TAGS]
        self.threshold=self.g['origin_witness_kg']
        self.peaks={key:[0.,0.] for key in ZONES}
        self.first={key:[None,None] for key in self.sequence}
        self.pre_max={key:[0.,0.] for key in (*METERS,'reactor')}
        self.minimum={key:[0.,0.] for key in (*METERS,'reactor')}
        self.pre_min={key:[0.,0.] for key in (*METERS,'reactor')}
        self.reverse={key:[0.,0.] for key in METERS}
        self.baseline=None
        self.last=None
        self.begin={}
        self.slot=Slot()
        self.second_release=None
        self.received=False
        self.initial_open=None

    def update(self,k,z):
        p=self.p
        threshold=self.threshold
        values={key:packet(z,p,key) for key in METERS}
        values['reactor']=(None,*(z[p+'reactor.originMass'+tag] for tag in TAGS))
        if k==self.earliest:
            self.baseline=values
        post=k>self.earliest
        for j,items in enumerate(self.hold):
            for key,fields in items.items():
                error=closure(z,fields)
                self.peaks[key][j]=max(self.peaks[key][j],abs(error))
                require(abs(error)<=self.g['origin_kg'],'Origin balance '+p+key)
        for key,amounts in values.items():
            if key!='reactor':
                require(amounts[1]+amounts[2]<=amounts[0]+self.g['origin_kg'],'Tag sum exceeds meter')
                if self.last is not None and key in (self.head,self.other):
                    require(amounts[0]-self.last[key][0]>=-self.g['reverse_kg'],'Reverse head flow')
            for j,val in enumerate(amounts[1:]):
                self.minimum[key][j]=min(val,self.minimum[key][j])
                require(val>=-self.g['origin_kg'],'Negative tagged quantity '+key)
                if self.last is not None and key!='reactor':
                    step=val-self.last[key][j+1]
                    self.reverse[key][j]=min(step,self.reverse[key][j])
                    require(step>=-self.g['origin_kg'],'Reverse tag '+key)
                if not post:
                    self.pre_max[key][j]=max(val,self.pre_max[key][j])
                    self.pre_min[key][j]=min(val,self.pre_min[key][j])
                    require(val<=threshold,'Premature downstream tag '+key)
                elif key in self.first:
                    new=val-self.baseline[key][j+1]
                    self.first[key][j]=first(k,new,self.first[key][j],threshold)
                elif key in ('waterFeed',self.other):
                    require(abs(val)<=self.g['origin_kg'],'Water or inactive head contamination')
        command=25 if self.i==1 else 28
        unused=27 if self.i==1 else 26
        require(not z[f'applied[{unused}]'] and abs(values[self.other][0])<=self.g['mass_kg'],
                'Unmapped head in use')
        if post:
            for label,offset in [('water',3),('stock',4),('transfer',6),('release',7),('discharge',8)]:
                if z[f'applied[{offset+6*(self.i-1)}]']:
                    self.begin.setdefault(label,k-1)
            if 'release' in self.begin and self.last_reactor_kg<=1. and self.second_release is None:
                self.second_release=k-1
            opened=z[f'applied[{command}]']
            require(opened in (0.,1.),'Nonbinary grant')
            if opened and self.initial_open is None:
                self.initial_open=k-1
            self.slot.update(k,bool(opened),self.last[self.head],values[self.head],
                             self.second_release is not None,threshold)
        self.last=values
        self.last_reactor_kg=z[p+'measuredReactorMass']

    def report(self,entry,raw,prior):
        require(self.last['stockFeed'][0]==prior['stock_kg'] and self.last['waterFeed'][0]==prior['water_kg']
                and self.last['stockFeed'][1:]==tuple(prior['stock_source_kg']),'Changed line totals')
        require(self.second_release is None or prior['releases_completed']==2,'Unconfirmed second release')
        meters={}
        for key in METERS:
            current=self.last[key]
            before=self.baseline[key] if self.baseline else None
            meters[key]=dict(through=label(current),at_schedule=label(before) if before else None,
                             since_schedule=label(delta(current,before)) if before else None)
        steps=[]
        for j in (0,1):
            ordered=[('admission',entry[j]),('S102',raw[j])]
            ordered.extend((key,self.first[key][j]) for key in self.sequence)
            ordered.append(('closed_after_release',self.slot.first_confirmed[j]))
            for name,cmd in [('stockFeed','stock'),('toReactor','transfer'),('toBuffer','release'),
                             ('toReceiver','discharge')]:
                stamp=self.first[name][j]
                if stamp is not None:
                    require(cmd in self.begin and self.begin[cmd]<stamp,'Tag before command '+name)
            out=self.first[self.head][j]
            require(out is None or (self.second_release is not None and self.initial_open is not None and
                    self.second_release<=self.initial_open<out),'Head trace before batch release or grant')
            steps.append(dict(source=j+1,path=observation(ordered),
                              admission_to_stock_s=lag(self.first['stockFeed'][j],entry[j]),
                              admission_to_reactor_s=lag(self.first['reactor'][j],entry[j]),
                              admission_to_head_s=lag(out,entry[j])))
        return dict(lane=self.i,phase=prior['phase'],recipe_index=prior['program_index'],
                    earliest_charge_s=self.earliest/10,first_commands_s={k:when(t) for k,t in self.begin.items()},
                    second_release_observed_s=when(self.second_release),meters=meters,
                    held_in_reactor_kg=list(self.last['reactor'][1:]),origin_paths=steps,
                    max_origin_balance_error_kg=self.peaks,pre_charge_peak_kg=self.pre_max,
                    pre_charge_min_kg=self.pre_min,minimum_kg=self.minimum,minimum_meter_step_kg=self.reverse,
                    second_head=self.head,second_head_grants=self.slot.report(
                        self.last[self.head],self.baseline[self.head] if self.baseline else None))


def readback(rows,policy,report):
    g=policy['gates']
    threshold=g['origin_witness_kg']
    require(threshold==1e-6,'Origin threshold changed')
    lanes=[Lane(i,policy) for i in (1,2)]
    raw=[None,None]
    entry=[None,None]
    supply_peak=[0.,0.]
    supply_keys=[[s+'.originMass'+j for s in SUPPLY]+[p+'stockFeed.transferredOrigin'+j for p in LANES]
                 for j in TAGS]
    count=0
    previous=None
    episodes=[]
    def upstream_rows():
        nonlocal count,previous
        for k,z in enumerate(rows):
            if k==START:
                episodes.append(dict(time_s=k/10,stock_kg=z['wet.stock.raw.mass'],
                    stock_origin_kg=[z['wet.stock.raw.originMass'+tag] for tag in TAGS]))
            for j,tag in enumerate(TAGS):
                admitted=z['wet.admittedOrigin'+tag]
                physical=z['wet.stock.raw.originMass'+tag]
                require(abs(admitted-z['rec.acceptedOrigin'+tag])<=g['origin_kg'],'Junction origin changed')
                entry[j]=first(k,admitted,entry[j],threshold)
                raw[j]=first(k,physical,raw[j],threshold)
                error=abs(math.fsum(z[key] for key in supply_keys[j])-admitted)
                supply_peak[j]=max(supply_peak[j],error)
                require(error<=g['origin_kg'] and physical>=-g['origin_kg'],'S102 stock origin balance')
            for lane in lanes:
                lane.update(k,z)
            require(z['wet.reverseMass']<=g['reverse_kg'],'Recovery backflow')
            previous=z
            count+=1
            # The interval reader reconstructs admission windows independently.
            yield {key:z[key] for key in upstream.NAMES}
    received=upstream.integrate(upstream_rows(),g)
    require(count==report['samples'] and previous is not None,'Short observation')
    require(list(map(when,entry))==report['first_accepted_source_s'] and
            list(map(when,raw))==report['first_stock_source_s'],'Admission timeline disagrees')
    for left,right in zip(received['windows'],report['observed_inlet_intervals'],strict=True):
        require(left['intervals']==right['samples'] and abs(left['open_s']-right['start'])<=g['clock_s']
                and abs(left['closed_s']-right['end'])<=g['clock_s']
                and abs(left['admitted_kg']-right['mass'])<1e-10
                and max(abs(left[f'lot{i+1}_kg']-v) for i,v in enumerate(right['origin']))<1e-10,
                'Different S102 windows')
    require(len(report['lines'])==2 and len(episodes)==1,'Incomplete control reference')
    lines=[]
    for i,lane in enumerate(lanes):
        require(same_grid(lane.first['stockFeed'],report['first_stock_meter_source_s'][i],g['clock_s']),
                'Stock crossing disagrees with checkpoint')
        observed=report['heads'][str(i+1)+lane.head[-1]]
        require(lane.first[lane.head]==observed['first_source_tick']
                and lane.last[lane.head]==(observed['kg'],*observed['source_kg']),'Head meter disagreement')
        lines.append(lane.report(entry,raw,report['lines'][i]))
    return dict(source_threshold_kg=threshold,windows=received['windows'],
                gross_admitted_kg=received['gross_admission_kg'],gross_rejected_kg=received['gross_rejected_kg'],
                opening=episodes[0],terminal_observation=dict(stock_kg=previous['wet.stock.raw.mass'],
                    stock_origin_kg=[previous['wet.stock.raw.originMass'+tag] for tag in TAGS]),
                upstream_peak_origin_error_kg=received['peak_origin_error_kg'],
                supply_peak_origin_error_kg=supply_peak,lines=lines,rows=count,
                both_meters_witnessed=all(t is not None for lane in lanes for t in lane.first['stockFeed']),
                both_reactors_witnessed=all(t is not None for lane in lanes for t in lane.first['reactor']),
                both_gross_heads_witnessed=all(t is not None for lane in lanes for t in lane.first[lane.head]),
                both_closed_heads_witnessed=all(t is not None for lane in lanes for t in lane.slot.first_confirmed))


def audit(name='live05-prefix08.json',pin=REFERENCE,suffix=None,suffix_sha=None):
    require(bool(suffix)==bool(suffix_sha),'Provide both suffix and digest')
    report=reference(name,pin)
    cfg=(ROOT/'configs/design/recovery_wet_control_v1.json').read_bytes().replace(b'\r\n',b'\n')
    require(sha(cfg)==POLICY,'Changed frozen policy')
    checks=readback(samples(report,suffix,suffix_sha),json.loads(cfg),report)
    return dict(version='wet.source_timeline.v1',through_s=report['through_s'],
                checkpoint_sha256=pin,reader_sha256=sha(Path(__file__).read_bytes()),
                native=report['source_prefixes']['native.csv'],prefix5160_sha256=NATIVE,
                suffix_sha256=suffix_sha,registration_sha256=REG,policy_sha256=POLICY,
                checkpoint_issues=report['issues'],failed_checks=report['balance']['failures'],
                balance_passed=False,check_source='Failures retained from the pinned owner checkpoint.',
                scope='Two S102 windows and two distinct discharge origins. Signed quantities in kg, '
                      'with observed delays on the 100 ms observation grid. A crossing is the first '
                      'observed increment strictly over 1 mg relative to its scheduled charge edge. '
                      'Equal observation times cannot resolve sub-grid order. Source identity and end-of-dose '
                      'readings confer no product, stand, dry-process, terminal or qualification credit.',
                **checks,**LIMITS)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkpoint',default='live05-prefix08.json',help='Closed owner checkpoint basename')
    parser.add_argument('--sha256',default=REFERENCE,help='External checkpoint digest')
    parser.add_argument('--suffix',type=Path,help='Optional ZIP containing only rows51601-<end>.csv')
    parser.add_argument('--suffix-sha256')
    parser.add_argument('--output',type=Path,help='New JSON file in the independent monitor directory')
    args=parser.parse_args()
    try:
        result=audit(args.checkpoint,args.sha256,args.suffix,args.suffix_sha256)
        raw=(json.dumps(result,indent=2,allow_nan=False)+'\n').encode()
        if args.output:
            require(args.output.resolve().parent==MONITOR.resolve() and args.output.suffix=='.json' and
                    not MONITOR.is_symlink() and not MONITOR.is_junction(),'Use a new monitor JSON')
            with args.output.open('xb') as f:
                f.write(raw)
            print(json.dumps(dict(sha256=sha(raw),through_s=result['through_s'],
                                  **{k:v for k,v in result.items() if k.startswith('both_')},**LIMITS)))
        else:
            print(raw.decode(),end='')
        return 0
    except (OSError,ValueError,TypeError,ArithmeticError,IndexError,KeyError,zipfile.BadZipFile) as exc:
        print(json.dumps(dict(error=str(exc),**LIMITS)))
        return 2


if __name__=='__main__':
    raise SystemExit(main())
