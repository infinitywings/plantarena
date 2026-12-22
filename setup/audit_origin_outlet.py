"""Independent outlet review for the frozen 3038 s H-fix commissioning test.

Offline standard library. Package names denote historical wet interval windows.
No dry bodies, phase yields, production release or qualification are inferred.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import traceback
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'outputs/plantarena_recovery_20261222'
DEST = BASE/'outlet_reviews'
HIST = ROOT/'outputs/plantarena_plc_20261221/plant03/short/run01/attempt_1'
PLAN = '610c2a79225eec4f8901d5bae18365e968e2d4d842bbf906e3c9f3c27f9fe5c3'
BUILD = '486ad5ec9d08c3a34a481838ea83c167910e396688a92b170b3d6492c415da9b'
HEADER = 'bc6d92e378f326ba5900e94ac4a9a9134440d9019f5b561b8d2788e142af822f'
PARENT_ZIP = '05623a846a49b0e397e702c8e52054df08d5e4b534e28a846d0f47218f709458'
PROJECTION = '67a5dde553be1dd05ec819858571e40399ef06891ab943ec355b066cdd78b57b'
ARMS = ('sealed','unlabelled','labelled')
HEADS = ('1A','1B','2A','2B')
JOIN, END = 29318,30380
RECEIVERS = ('CUP_B','A000','B000')
KEYS = ('owner','aperture','collector_grant','package_grant','tail')
COUNTERS = ('mass_kg','marker_kg','origin1_kg','origin2_kg')
ARM_FILES = ('plan.json','simulation.log','simulation-exit.json','trace.csv')
HISTORY = 'historical-projection.json'
PRIVATE = re.compile(rb'(?i)(?:/|\\)(?:users|home|root)(?:/|\\)|(?:password|api[_-]?key|auth[_-]?token|access[_-]?token)\s*[=:]|\bbearer\s+|-----BEGIN .*PRIVATE KEY|https?://[^/\s]+:[^/\s]+@')


def check(ok, why):
    if not ok:
        raise ValueError(why)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(file):
    with file.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()


def unique(items):
    obj=dict(items)
    check(len(obj)==len(items),'Duplicate JSON key')
    return obj


def parse(raw):
    return json.loads(raw,object_pairs_hook=unique)


def same(a,b,why):
    check(canonical(a)==canonical(b), why)


def frozen(path,pin):
    raw=path.read_bytes()
    if sha(raw)!=pin:
        raw=raw.replace(b'\r\n',b'\n')
    check(sha(raw)==pin,'Changed '+path.name)
    return parse(raw)


def plans():
    plan=frozen(ROOT/'configs/design/recovery_outlet_v1.json',PLAN)
    stock=frozen(ROOT/'configs/design/recovery_origin_fixture_v1.json',plan['stock_fixture'])
    parent=ROOT/'docs/evidence/plantarena-recovery-20261222/origin/source-readings.zip'
    check(digest(parent)==PARENT_ZIP,'Stock fixture archive')
    with ZipFile(parent) as z:
        check(sha(z.read('series.json'))==plan['parent'], 'Wrong commissioning parent')
    check(list(plan['arms'])==list(ARMS) and plan['samples']==END+1 and plan['interval_s']==.1
          and len(plan['routes'])==18 and len(plan['events'])==52,'Unexpected protocol')
    return plan,stock


def command(row, tick):
    """Validate all 28 historical actuator channels on the right wet endpoint."""
    raw=[row['applied['+str(i)+']'] for i in range(1,29)]
    check(row['consumedEpoch'].is_integer() and row['rejectedCommits']==0 and
          abs(row['time']-tick/10)<1e-7 and all(math.isfinite(v) and 0<=v<=1 for v in raw),
          'Historical clock, actuator range or rejected epoch')
    stamp=round(row['consumedAt']*10)
    check(abs(row['consumedAt']-stamp/10)<1e-7, 'Unaligned historical commit')
    return [int(row['consumedEpoch']),stamp,raw]


def project(plan):
    """Digest complete original files, then copy synchronous columns through the registered stop."""
    wet,owners = HIST/'native_line/line_res.csv',HIST/'collector_routes.jsonl'
    control=plan['historical']
    check(digest(wet)==control['wet'] and digest(owners)==control['owners'],'Changed original source')
    keys=list(control['checkpoints']['0'])
    channels=keys+['time','consumedEpoch','consumedAt','rejectedCommits']+[
        'applied['+str(j)+']' for j in range(1,29)]
    output=dict(wet=control['wet'],owners=control['owners'],commands=[],checks={},routes=[],head_totals=[])
    with wet.open('rb') as f, owners.open('rb') as b:
        names=f.readline().decode('ascii').strip().split(',')
        check(len(names)==len(set(names))==388,'Historical header')
        indexes=[names.index(k) for k in channels]
        for tick in range(END+1):
            raw=f.readline()
            cols=raw.rstrip().split(b',')
            check(raw.endswith(b'\n') and len(cols)==len(names),'Truncated historical row')
            row=dict(zip(channels,(float(cols[i]) for i in indexes),strict=True))
            output['commands'].append(command(row,tick))
            if str(tick) in control['checkpoints']:
                output['checks'][str(tick)]={k:row[k] for k in keys}
            if tick<JOIN:
                continue
            readings = [row[f'line[{i}].fill{k}.transferred{suffix}']
                        for i,k in enumerate('AB',1) for suffix in ('Mass','Tracer')]
            output['head_totals'].append(readings)
            if tick==END:
                break
            r=parse(b.readline())
            check(r['frame']==12*(tick-JOIN+1) and r['tick']==r['routed']['wet']['wet_tick']==tick,
                  'Dry/wet attribution clock')
            scan={'tick':tick}
            for k in 'AB':
                receipt=r['routed']['receipts'][k]
                check(receipt['aperture']==r['measured'][k], 'Measured aperture disagrees with owner trace')
                scan[k]={field:receipt[field] for field in KEYS}
            scan['packets']=r['packets']['A'][:2]+r['packets']['B'][:2]
            output['routes'].append(scan)
    return canonical(output)


def history(data,plan):
    control=plan['historical']
    check(data['wet']==control['wet'] and data['owners']==control['owners'],'Historic identities')
    same(data['checks'],control['checkpoints'],'Frozen historical measurements')
    events=[]
    for i, (tick,packet) in enumerate(zip(range(END+1),data['commands'],strict=True)):
        epoch,stamp,values=packet
        check(len(values)==28 and (i==0 or tick>stamp),'Historical actuator schedule')
        if not events or packet!=previous:
            check(epoch==len(events) and stamp==max(0,tick-1),'Epoch or right-endpoint shift')
            events.append(dict(epoch=epoch,tick=stamp,nonzero={str(j):v for j,v in enumerate(values,1) if v}))
        previous=packet
    same(events,plan['events'],'Control edges differ from recorded production')
    routes=[]
    heads=data['head_totals']
    check(len(heads)==END-JOIN+1,'Historical liquid horizon')
    for k,row in zip(range(JOIN,END),data['routes'],strict=True):
        check(row['tick']==k,'Missing custody tick')
        if not routes or any(routes[-1][a]!=row[a] for a in 'AB'):
            routes.append({a:row[a] for a in ('tick','A','B')})
        j=k-JOIN
        for i,meter in enumerate(row['packets']):
            check(abs(meter-(heads[j+1][i]-heads[j][i]))<= (1e-12 if i%2==0 else 1e-18),
                  'Historical packet does not match k to k+1')
    same(routes,plan['routes'],'Changed historical custody windows')
    return dict(epochs=len(events)-1,commands_checked=(END+1)*28,checkpoints=len(control['checkpoints']),
                custody_changes=len(routes),post_join_intervals=len(data['routes']))


def classify(tick,head,route):
    if head in ('1B','2A'):
        return 'unused'
    if tick<JOIN:
        return 'prejoin'
    lane=head[1]
    req=route[lane]
    who=req['owner']
    active=req['collector_grant']+req['package_grant']+req['tail']
    check(all(type(req[k]) is bool for k in KEYS[2:]) and active<=1,'Ambiguous grant')
    if active:
        check(who==req['aperture'] and who in (('A000',) if lane=='A' else ('CUP_B','B000')),
              'Transfer without matching aperture')
        check(req['tail'] or req['collector_grant']==(who=='CUP_B'),'Wrong receiver type')
        return who+('/tail' if req['tail'] else '/grant')
    if not req['aperture']:
        return 'absent'
    return 'idle' if who==req['aperture'] else 'pregrant'


def readings(row,head):
    return (row['mass'+head],row['chem'+head],row[f'head{head}[1]'],row[f'head{head}[2]'])


class Bucket:
    def __init__(self):
        self.ticks=0
        self.net=[0.]*4
        self.absolute=[0.]*4
        self.peak=[0.]*4
        self.first=self.last=None

    def add(self, tick, delta):
        self.ticks+=1
        if self.first is None:
            self.first=tick
        self.last=tick
        for i,v in enumerate(delta):
            self.net[i]+=v
            self.absolute[i]+=abs(v)
            self.peak[i]=max(self.peak[i],abs(v))

    def summary(self):
        return dict(intervals=self.ticks,first_left_tick=self.first,last_left_tick=self.last,
                    signed=dict(zip(COUNTERS,self.net)),absolute=dict(zip(COUNTERS,self.absolute)),
                    max_abs_interval=dict(zip(COUNTERS,self.peak)))


def rows(stream, endpoint, evidence):
    raw=stream.readline()
    require_header=sha(raw.strip())
    check(require_header==HEADER,'Changed 114-channel header')
    keys=next(csv.reader([raw.decode('ascii')]))
    check(len(keys)==len(set(keys))==114,'Ambiguous columns')
    h=hashlib.sha256(raw)
    for i in range(endpoint+1):
        raw=stream.readline()
        check(raw.endswith(b'\n'),'Missing or incomplete trace at '+str(i))
        h.update(raw)
        row=dict(zip(keys,map(float,raw.rstrip().split(b',')),strict=True))
        check(all(map(math.isfinite,row.values())) and abs(row['time']-i/10)<=1e-7,'Invalid exposure or time')
        yield i,row
    if endpoint==END:
        check(not stream.read(1),'Extra exposure beyond 3038 seconds')
    evidence.update(observed_sha256=h.hexdigest(),observations=endpoint+1)

def gate_peaks(results, limits):
    for key,v in results.items():
        check(v['peak']<=limits[key],f"Exceeded {key}, {v}")


def peak(peaks,k,delta,tick,tag):
    old=peaks.setdefault(k,dict(peak=-1.,checked=0))
    old['checked']+=1
    if abs(delta)>old['peak']:
        old.update(peak=abs(delta),signed=delta,tick=tick,field=tag)


def actuators(z, command_row):
    epoch,stamp,values=command_row
    check(z['instruction']==z['plant.consumedEpoch']==z['plant.latch.consumedEpoch']==epoch and
          z['plant.latch.consumedAt']==z['plant.consumedAt'] and
          z['plant.rejectedCommits']==z['plant.latch.rejectedCommits']==0,'Latched epoch disagreement')
    for j,v in enumerate(values,1):
        check(z[f'plant.applied[{j}]']==z[f'plant.latch.applied[{j}]']==v, 'Changed applied value')
    return z['plant.consumedAt']-stamp/10


def injection(label,k,z,stock,peaks):
    total=flow=0.
    for n,src in enumerate(stock['injection'],1):
        lo,hi=(round(10*src[key]) for key in ('begin_s','end_s'))
        rate=src['rate_kg_s'] if label!='sealed' else 0.
        q=rate if lo<k<=hi else 0.
        mass=rate*max(0,min(k-lo,hi-lo))/10
        tag=mass if label=='labelled' else 0.
        lane='AB'[n-1]
        check(z['flow'+lane]==q and z['source'+lane]>.05,'Wrong pulse or exhausted donor')
        peak(peaks,'admission_kg',z['source'+lane]+mass-src['source_kg'],k,'source'+lane)
        peak(peaks,'origin_kg',z[f'plant.admittedOrigin[{n}]']-tag,k,'admitted')
        total+=mass
        flow+=q
    check(abs(z['plant.admissionFlow']-flow)<1e-9 and z['massLeft']==z['plant.stock.raw.mass'],
          'Applied pulse or stock alias')
    peak(peaks,'admission_kg',z['plant.admittedMass']-total,k,'admitted')
    peak(peaks,'admission_kg',max(0,z['massLeft']-100),k,'overfill')
    peak(peaks,'marker_kg',z['plant.admittedTracer']-total*2e-6,k,'admitted')
    peak(peaks,'reverse_kg',z['plant.reverseMass'],k,'reverse')


def origins(z,k,peaks,witness,limit):
    reports=[]
    for j in (1,2):
        def v(channel):
            return z[f'{channel}[{j}]']
        entered,held,departed=[v('plant.'+key+'Origin') for key in ('admitted','stored','exported')]
        heads={key:v('head'+key) for key in HEADS}
        raw=v('rawOrigins')
        waste=[v('waste1'),v('waste2')]
        mix=[v('m1'),v('m2')]
        feed=[v('f1'),v('f2')]
        residual=held+math.fsum(heads.values())-entered
        for field,delta in [('inventory+heads',residual),('exported',departed-math.fsum(heads.values())),
                            ('reported',v('plant.originResidual')),('reported-minus-manual',v('plant.originResidual')-residual)]:
            peak(peaks,'origin_kg',delta,k,f'{field}[{j}]')
        eps=limit['origin_kg']
        check(all(-eps<=x<=entered+eps for x in [held,departed,raw,*waste,*mix,*feed,*heads.values()])
              and raw+sum(feed)<=entered+eps and raw+sum(mix)+sum(waste)<=held+eps,
              f'Impossible lot {j} at tick {k}')
        for i in (1,2):
            check(mix[i-1]+waste[i-1]+heads[str(i)+'A']+heads[str(i)+'B']<=feed[i-1]+eps,
                  'More downstream material than crossed stock meter')
        for name in ('f1','f2','m1','m2','head1A','head2B'):
            if v(name)>limit['minimum_window_each_origin_kg']:
                witness.setdefault(name+'_'+str(j),k)
        reports.append(dict(origin=j,admitted_kg=entered,retained_kg=held,raw_kg=raw,
            transferred_to_lines_kg=feed,retained_mix_kg=mix,waste_kg=waste,
            other_retained_kg=held-raw-sum(mix)-sum(waste),heads_kg=heads,
            residual_kg=residual,exported_kg=departed))
    return reports


def advance(state,z,k,route):
    for head in HEADS:
        total=readings(z,head)
        if k==0:
            check(all(x==0 for x in total),'Precharged outlet cumulative meter')
        else:
            left=k-1
            diff=[x-y for x,y in zip(total,state['prior'][head],strict=True)]
            group=classify(left,head,route)
            state['buckets'].setdefault(head+'/'+group,Bucket()).add(left,diff)
            state['all'].add(left,diff)
            if '/' in group:
                owner=group.split('/')[0]
                state['credits'].setdefault(owner,Bucket()).add(left,diff)
                if diff[0]<0:
                    state['negative_granted'].add(left,diff)
            else:
                state['unassigned'].add(left,diff)
        state['prior'][head]=total


def new_state():
    return dict(prior={},credits={},buckets={},peaks={},witness={},all=Bucket(),unassigned=Bucket(),
                negative_granted=Bucket(),closed_changes=[],previous_epoch=None)


def finish(name,state,endpoint,limits,report):
    summary={k:v.summary() for k,v in state['buckets'].items()}
    credits={}
    for key,bucket in state['credits'].items():
        m,t,x,y=bucket.net
        credits[key]=dict(bucket.summary(),marker_ppm=1e6*t/m if m>0 else None,
                          stock_equivalent_fraction=t/(2e-6*m) if m>0 else None,
                          origin_mass_fractions=[x/m,y/m] if m>0 else None)
    missing=state['unassigned']
    report.update(max_abs=state['peaks'],crossed_witness_at_tick=state['witness'],
                  commit_samples=state['closed_changes'],interval_accounts=summary,windows=credits,
                  unmatched=missing.summary(),negative_credited=state['negative_granted'].summary())
    check(missing.absolute[0]<=limits['max_unassigned_kg'] and missing.absolute[1]<=limits['marker_kg']
          and max(missing.absolute[2:])<=limits['origin_kg'],'Unmatched transfer')
    check(state['negative_granted'].absolute[0]<=limits['reverse_kg'],'Reverse flow in assigned intervals')
    for i,signal in enumerate(COUNTERS):
        raw=math.fsum(t[i] for t in state['prior'].values())
        assigned=math.fsum(v.net[i] for v in state['credits'].values())
        check(abs(raw-assigned-missing.net[i])<=limits['marker_kg' if i==1 else 'origin_kg'],
              'Classification left an unrecorded '+signal)
    gate_peaks(state['peaks'],limits)
    if endpoint<END:
        return
    check(len(state['closed_changes'])==51 and set(credits)==set(RECEIVERS),'Incomplete command or owner trace')
    check(credits['CUP_B']['signed']['mass_kg']>0 and credits['CUP_B']['intervals']==125,'Missing cup prime')
    for owner in RECEIVERS:
        head='1A' if owner=='A000' else '2B'
        check(summary[head+'/'+owner+'/tail']['intervals']==35,'Unmeasured wet tail')
        for part in ('grant','tail'):
            check(summary[head+'/'+owner+'/'+part]['signed']['mass_kg']>0,'Missing delivery or tail')
    for owner in ('A000','B000'):
        m=credits[owner]['signed']['mass_kg']
        lo,hi=limits['required_interval_mass_kg']
        check(lo<=m<=hi,'Out-of-range package window '+owner)
        for j in (1,2):
            value=credits[owner]['signed'][f'origin{j}_kg']
            check((value>limits['minimum_window_each_origin_kg'])==(name=='labelled'),
                  'Missing or unexpected witnessed origin')
    if name=='labelled':
        for i,k in ((1,'A'),(2,'B')):
            for j in (1,2):
                w=state['witness']
                check(w[f'f{i}_{j}']<=w[f'm{i}_{j}']<=w[f'head{i}{k}_{j}'],'Out-of-order custody')


def audit_rows(streams, cutoff, plan, stock, original, report):
    bounds=plan['criteria']
    peaks=report['contrasts']={}
    readers={}
    states={}
    for name,stream in streams.items():
        arm=report['arms'].setdefault(name,{})
        arm['trace']={}
        readers[name]=rows(stream,cutoff,arm['trace'])
        states[name]=new_state()
    start_fields=['plant.stock.raw.mass','plant.stock.raw.tracerMass','plant.admittedMass','plant.admittedTracer']
    descriptors={'stock.raw.mass':'massLeft','stock.raw.tracerMass':'plant.stock.raw.tracerMass'}
    for i,letter in enumerate('AB',1):
        descriptors[f'line[{i}].fill{letter}.transferredMass']=f'mass{i}{letter}'
        descriptors[f'line[{i}].fill{letter}.transferredTracer']=f'chem{i}{letter}'
    paired=start_fields+[tag+h for h in HEADS for tag in ('mass','chem')]
    for k in range(cutoff+1):
        expected=original['commands'][k]
        route=original['routes'][k-1-JOIN] if k>JOIN else None
        sample={name:next(reader)[1] for name,reader in readers.items()}
        for name,z in sample.items():
            s,detail=states[name],report['arms'][name]
            peak(s['peaks'],'clock_s',actuators(z,expected),k,'plant.consumedAt')
            if s['previous_epoch'] is not None and expected[0]!=s['previous_epoch']:
                s['closed_changes'].append(k)
            s['previous_epoch']=expected[0]
            injection(name,k,z,stock,s['peaks'])
            detail['origin_balance']=origins(z,k,s['peaks'],s['witness'],bounds)
            advance(s,z,k,route)
            detail['last_checked_tick']=k
        if 'sealed' in sample and str(k) in original['checks']:
            for name,value in original['checks'][str(k)].items():
                metric='reference_marker_kg' if 'tracer' in name.lower() else 'reference_mass_kg'
                peak(peaks,metric,sample['sealed'][descriptors[name]]-value,k,name)
        if {'unlabelled','labelled'}<=set(sample):
            for field in paired:
                marker='tracer' in field.lower() or field.startswith('chem')
                peak(peaks,'paired_marker_kg' if marker else 'paired_mass_kg',
                     sample['labelled'][field]-sample['unlabelled'][field],k,field)
    for name,reader in readers.items():
        check(next(reader,None) is None,'Grid excess')
        finish(name,states[name],cutoff,bounds,report['arms'][name])
    gate_peaks(peaks,bounds)

def inspect_build(get,folder,plan):
    check(sha(get('build.json'))==BUILD,'Changed compiled manifest')
    build=parse(get('build.json'))
    check(sha(get('inputs.json'))==build['inputs.json'] and sha(get('compile.log'))==build['compile.log'],
          'Wrong build provenance')
    for name,pin in parse(get('inputs.json')).items():
        check(sha(get(name))==pin,'Changed build input '+name)
    check(sha(get('origin_manifest.json'))==plan['origin'] and sha(get('recovery_outlet_v1.json'))==PLAN,
          'Changed origin projection')
    origin=parse(get('origin_manifest.json'))
    check(origin['controller_origin_grants']==[] and origin['origin_C_indices']==[2,3],
          'Incorrect observer grant')
    if folder:
        for name,pin in build.items():
            check(digest(folder/name)==pin,'Wrong compiled input '+name)
        for name,pin in origin['files'].items():
            check(digest(BASE/'origin_preview/v1'/name)==pin,'Different instrumented source '+name)
    return build


def read_arm(get,folder,name,plan,series,build,report):
    case=plan['arms'][name]
    key=name+'/'
    expected=dict(arm=name,value=case,build=BUILD,protocol=PLAN)
    same(parse(get(key+'plan.json')),expected,'Wrong arm assignment')
    if series is None:
        return
    receipt=get(key+'receipt.json')
    pin=series['arms'][name]['receipt']
    check(sha(receipt)==pin,'Arm receipt changed')
    manifest=parse(receipt)
    bins={k:v for k,v in build.items() if k.endswith('.bin')}
    check(set(manifest)==set(ARM_FILES)|set(bins) and all(manifest[k]==v for k,v in bins.items()),
          'Unplanned output or sparse matrix pattern')
    if folder:
        check({p.name for p in (folder/name).iterdir()}==set(manifest)|{'receipt.json'}
              and all(digest(folder/name/k)==v for k,v in bins.items()),'Changed native inventory')
    for file in ARM_FILES:
        check(sha(get(key+file))==manifest[file], 'Changed arm record '+file)
    status=parse(get(key+'simulation-exit.json'))
    cmd=['../outlet','-f=../outlet_init.xml','-s=dassl','-noEventEmit','-maxStepSize=0.1',
         '-r=trace.csv','-override=arm='+str(case)]
    log=get(key+'simulation.log')
    check(status['status']==0 and status['command']==cmd and b'The simulation finished successfully' in log,
          'Unfinished acquisition or different solver')
    warnings=re.findall(rb'has value: ([-+0-9.eE]+)',log)
    report.update(receipt_sha256=pin,trace_sha256=manifest['trace.csv'],elapsed_s=status['elapsed_s'],
                  raw_advisories=len(warnings),largest_abs_reported=max((abs(float(v)) for v in warnings),default=0.))


def files_to_pack(inputs):
    return {'series.json','inputs.json','compile.log','build.json',HISTORY,*inputs,
            *(name+'/'+file for name in ARMS for file in (*ARM_FILES,'receipt.json'))}


def safe(name,raw):
    check(re.fullmatch(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?',name)
          and all(k not in ('.','..') for k in name.split('/')),'Invalid ZIP path')
    check(not PRIVATE.search(raw), 'Private path or credential pattern in '+name)


def archive(file,expected):
    check(digest(file)==expected,'ZIP digest mismatch')
    with ZipFile(file) as zipfile:
        names=zipfile.namelist()
        check(len(set(names))==len(names) and sum(z.file_size for z in zipfile.infolist())<=64*1024**2,
              'Duplicate or oversized archive')
        check(sha(zipfile.read('build.json'))==BUILD,'Archive build mismatch')
        check(sha(zipfile.read('inputs.json'))==parse(zipfile.read('build.json'))['inputs.json'],
              'Archive input digest mismatch')
        check(set(names)==files_to_pack(parse(zipfile.read('inputs.json'))),'Unexpected archive inventory')
        members={k:zipfile.read(k) for k in names}
    for k,v in members.items():
        safe(k,v)
    return members


def pack(file,members):
    for k,v in members.items():
        safe(k,v)
    with ZipFile(file,'x') as out:
        for k in sorted(members):
            info=ZipInfo(k,date_time=(2026,12,22,0,0,0))
            info.create_system=3
            info.external_attr=0o100644 << 16
            out.writestr(info,members[k],compress_type=ZIP_DEFLATED,compresslevel=9)
    pin=digest(file)
    check(archive(file,pin)==members,'Saved archive failed readback')
    return pin


def audit(*,folder=None,zip_path=None,zip_sha256=None,series_sha256=None,through=None,selected=None,
          bundle=None,report=None):
    if report is None:
        report={}
    full=through is None
    names=tuple(selected or ARMS)
    cutoff=END if full else through
    check(type(cutoff) is int and (cutoff==END if full else 0<=cutoff<END),'Use a bounded prefix')
    check(len(names)==len(set(names)) and set(names)<=set(ARMS) and names,'Arm selection')
    check((folder is None)!=(zip_path is None) and bool(zip_path)==bool(zip_sha256),'Choose one source')
    check((full and names==ARMS and series_sha256 is not None) or
          (not full and not series_sha256 and not bundle and not zip_path),'Incorrect cut or missing series pin')
    check(not (bundle and zip_path),'No repacking')
    plan,stock=plans()
    report.update(verified=False,nozzle_gate=False,full_scope=full,through_tick=cutoff,arms={},
        protocol=PLAN,build=BUILD,series=series_sha256,reader=digest(Path(__file__)),
        physical_acquisitions=0,phase_recovery=False,package_delivery=False,customer_release=False,
        whole_testbed_qualified=False,admitted=False,formal_rank=None,
        scope='Two same-grade wet pulses. Original ownership and aperture windows only. '
              'Valid flow requires a grant or tail together with the same physical aperture. '
              'Unmatched amounts are retained with signs and absolute magnitudes. No volume conversion.')
    if zip_path:
        members=archive(zip_path,zip_sha256)
        report['archive_sha256']=zip_sha256
        report['originals']='Digest-bound projection, all three original outlet traces, no historical raw CSV'
    else:
        members={HISTORY:project(plan)}
        report['originals']='Full historical raw files independently hashed and projected locally'
    def get(k):
        if k not in members:
            check(folder is not None and not (folder/k).is_symlink(),'Missing or indirect member')
            members[k]=(folder/k).read_bytes()
        return members[k]
    build=inspect_build(get,folder,plan)
    series=None
    if full:
        check(sha(get('series.json'))==series_sha256,'Wrong external series pin')
        series=parse(get('series.json'))
        check(series['build']==BUILD and set(series['arms'])==set(ARMS)
              and all(set(v)=={'receipt'} for v in series['arms'].values())
              and series['whole_testbed_qualified'] is False and series['formal_rank'] is None,'Incomplete series')
    check(sha(get(HISTORY))==PROJECTION,'Different historical projection')
    original=parse(get(HISTORY))
    report['historical']=dict(history(original,plan),projection_sha256=PROJECTION,
                              wet_sha256=original['wet'],owners_sha256=original['owners'])
    from contextlib import ExitStack
    with ExitStack() as stack:
        streams={}
        for name in names:
            detail=report['arms'][name]={}
            read_arm(get,folder,name,plan,series,build,detail)
            streams[name]=io.BytesIO(get(name+'/trace.csv')) if full else stack.enter_context(
                (folder/name/'trace.csv').open('rb'))
        audit_rows(streams,cutoff,plan,stock,original,report)
    if full:
        for arm in report['arms'].values():
            check(arm['trace']['observed_sha256']==arm['trace_sha256'],'Trace receipt changed')
    if bundle:
        check(set(members)==files_to_pack(parse(get('inputs.json'))),'Missing compact evidence')
        report.update(archive_sha256=pack(bundle,members),archive_bytes=bundle.stat().st_size,
                      archive_members=len(members))
    report.update(verified=True,nozzle_gate=full)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    choose=parser.add_mutually_exclusive_group(required=True)
    choose.add_argument('--folder',choices=('outlet01',))
    choose.add_argument('--archive',type=Path)
    parser.add_argument('--zip-sha256')
    parser.add_argument('--series')
    parser.add_argument('--through',type=int,help='Bounded prefix through this tick, e.g. 1600 for 160 s')
    parser.add_argument('--arm',choices=ARMS,action='append')
    parser.add_argument('--pack',help='New compact ZIP basename, full acquisition only')
    parser.add_argument('--output',required=True,help='New JSON basename under outlet_reviews')
    args=parser.parse_args()
    check(re.fullmatch('[a-zA-Z0-9_-]+[.]json',args.output)
          and (args.pack is None or re.fullmatch('[a-zA-Z0-9_-]+[.]zip',args.pack)),'Use fresh basenames')
    DEST.mkdir(parents=True,exist_ok=True)
    path=DEST/args.output
    report=dict(verified=False,nozzle_gate=False,admitted=False)
    with path.open('x',encoding='utf8') as f:
        try:
            audit(folder=BASE/args.folder if args.folder else None,zip_path=args.archive,
                  zip_sha256=args.zip_sha256,series_sha256=args.series,through=args.through,
                  selected=args.arm,bundle=DEST/args.pack if args.pack else None,report=report)
        except Exception:
            report['failure']=traceback.format_exc()
            raise
        finally:
            json.dump(report,f,indent=2,allow_nan=False,sort_keys=True)
            f.write('\n')
    print(digest(path),report.get('archive_sha256'),report['verified'],report['nozzle_gate'])


if __name__=='__main__':
    main()
