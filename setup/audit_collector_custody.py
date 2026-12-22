"""Independent solver, message, timing and total-stock audit of S1 collector commissioning.

The physical owner readback follows audit_live_prime.py with a 420-scan
horizon and native OpenPLC supervision. It consumes data only. The clock
offset interval is calculated without fitting a speed or assuming equal
wall-clock origins. The PLC and motion readers audit separate obligations.
"""
import argparse
import csv
from decimal import Decimal
import json
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit_live_prime as old
from audit_live_prime import ROOT,wet,digest,encode,read,lines,linux,check

JOIN,COUNT=29318,420
STOP=JOIN+COUNT
BASE=ROOT/'outputs/plantarena_plc_20261221'
CONFIG=ROOT/'configs/design/s1_collector_join_v1.json'
CONFIG_PIN='293e87d1f8759591be997772d31be8bb5e10fa0f45637801e76ed67182ee45a9'
SOURCE='278aef4202b4b1aa7ce6e3aeddebc946d25dfe0d47c77ae42e26e3322afa0592'
OWNER='5c6eb6b4b42ed16f6f26316078bb97a752346ec9b4fae6b0d39bf8e448f9ee5e'
MONITOR='ab84d5b9a0a0cd365960ddd92c3443b6e5aa527e6698cd68c53fa513f12426e5'
ASSAY='c5ebea0e2ebdb9374b70bf5a284493b3c033766927f1e19810b94ad313a7c132'
EXPECTED={'matched':325,'recovery':388}
FILES={'clock.json','native_line/line_res.csv','native_line/join.json','native_line/result.json',
       'native_line/wet_plc_trace.jsonl','plc/runtime.log','plc/ready.json','plc/exit.json',
       'wet_transactions.jsonl','rpc_timing.jsonl','receipts.jsonl','waste.jsonl','waste_summary.json',
       'frames.jsonl','scene.usda','protocol.json'}


def dispatch(calls,intervals):
    check(len(calls)==COUNT+2 and len(intervals)==COUNT,'Timing count')
    expected=['initialize']+['step']*COUNT+['close']
    previous=0
    for i,(row,name) in enumerate(zip(calls,expected,strict=True),1):
        check(set(row)=={'sequence','operation','begin_ns','end_ns'} and type(row['sequence']) is int
              and row['sequence']==i and row['operation']==name and
              type(row['begin_ns']) is type(row['end_ns']) is int and
              0<row['begin_ns']<row['end_ns'] and previous<=row['begin_ns'],'RPC clock or sequence')
        previous=row['end_ns']
    spans=[]
    lower=[]
    upper=[]
    previous=0.
    for i,(row,(start,finish)) in enumerate(zip(calls[1:-1],intervals,strict=True)):
        check(wet.finite(start) and wet.finite(finish) and previous<=start<finish,'Invalid owner clock')
        previous=finish
        lower.append(Decimal(row['begin_ns'])/10**9-Decimal(str(start)))
        upper.append(Decimal(row['end_ns'])/10**9-Decimal(str(finish)))
        spans.append((row['end_ns']-row['begin_ns'])/1e9)
    lo,hi=max(lower),min(upper)
    return dict(calls=len(calls),positive_steps=len(spans),earliest_step_s=min(spans),
                slowest_step_s=max(spans),advance_total_s=math.fsum(spans),
                initialization_s=(calls[0]['end_ns']-calls[0]['begin_ns'])/1e9,
                total_span_s=(calls[-1]['end_ns']-calls[0]['begin_ns'])/1e9,
                strict_pass=lo<=hi,offset_lower_s=str(lo),offset_upper_s=str(hi),
                short_intervals=[i for i in range(COUNT) if lower[i]>upper[i]],
                signed_offset_slack_s=float(hi-lo),lower_scan=lower.index(lo),upper_scan=upper.index(hi))


def owner_history(folder,plan,result,edges):
    """Confirm the runtime launched under this output path and all solver returns are acknowledged."""
    base = folder/'native_line/owner'
    source = iter(lines(base/'io_events.jsonl'))
    latest = -1.
    def event(name):
        nonlocal latest
        e = next(source,None)
        check(e is not None and e['event']==name,'owner event out of order, expected '+name)
        now = e['owner_wall_s']
        check(wet.finite(now) and now>=latest,'owner order')
        latest = now
        return e
    bridge = read(ROOT/plan['input_bridge']/'manifest.json')
    model = read(ROOT/plan['build']/'manifest.json')
    check(event('input_bridge_selected')['manifest']==bridge,'unexpected input bridge')
    proc = event('process_started')
    args = [linux(base/'runtime'/Path(model['artifact']).name),
            '-embeddedServer='+linux(base/'runtime'/Path(bridge['artifact']).name),
            '-embeddedServerPort=4841','-lv=LOG_STATS','-r='+linux(base/'native_res.csv')]
    check(proc['command']==args and proc['template_sha256']==model['artifact_sha256'] and
          proc['group']==proc['pid']>0,'different owner or output path')
    check(event('native_namespace_ready')['marker']==bridge['namespace_ready_marker'],'namespace')
    initial = event('initialized')['snapshot']
    with (folder/'native_line/line_res.csv').open(newline='') as f:
        check(all(str(initial[k])==v for k,v in next(csv.DictReader(f)).items()),'missing initial row')
    event('canonical_read_bindings')
    head_edges = dict(edges)
    intervals = []
    raw = iter(lines(base/'native_frames.jsonl'))
    prior = initial
    count = 0
    for t in range(STOP):
        start = None
        if t in head_edges:
            key = f'native-line-{t}'
            tx = result['transactions'][key]
            w = event('prepare_write')
            start = latest
            tags = [wet.SPEC['payload'][name]['node'] for name in wet.COMMANDS]+[wet.SPEC['epoch']]
            values = [head_edges[t][name] for name in wet.COMMANDS]+[tx['epoch']]
            check(w['transaction_id']==key and w['tags']==tags and w['values']==values and
                  w['epoch']==tx['epoch'],'changed prepared command')
            prepared = event('prepared')
            commit = event('commit_write')
            check(prepared['transaction_id']==commit['transaction_id']==key and
                  prepared['snapshot']['time']==prior['time']==commit['time_s'] and
                  commit['bit'] is tx['commit_bit'],'commit mismatch')
        observed = t not in head_edges
        while True:
            start_event = event('native_step_requested')
            if start is None:
                start = latest
            publication = event('native_step_published')
            count += 1
            rec = next(raw,None)
            check(rec and publication['sequence']==rec.pop('sequence')==count and
                  start_event['phase']==rec.pop('phase')=='advance' and
                  start_event['target_s']==publication['target_s']==rec.pop('target_s') and
                  start_event['from_time_s']==prior['time'] and publication['time_s']==rec['time'],
                  f'owner request or return {count}')
            if not observed and rec['consumedEpoch']==tx['epoch']:
                receipt = event('model_receipt_observed')
                check(receipt['transaction_id']==key and receipt['receipt']==tx['receipt'],'wrong observation')
                observed = True
            prior = rec
            if abs(rec['time']-(t+1)/10)<1e-7:
                break
        e = event('epoch_delivered')
        check(observed and e['target_s']==publication['target_s'] and e['snapshot']==prior,
              f'grid receipt {t}')
        if t>=JOIN:
            intervals.append((start,latest))
    closed = event('process_closed')
    check(count==result['native_requests'] and next(source,None) is None and next(raw,None) is None and
          closed['exit_code']==0 and closed['final_observed_time_s']==prior['time'] and
          closed['graceful_requested'] is True and closed['unresolved_step_request'] is False,
          'incomplete or extra owner work')
    check('The simulation finished successfully.' in (base/'native.log').read_text(encoding='utf8'),
          'native completion log')
    windows = dispatch(list(lines(folder/'rpc_timing.jsonl')),intervals)
    return dict(transaction_count=len(edges),delivered=STOP,
                returns=count,closed_at_wall_s=latest,windows=windows)


def pair_calls(folder,rows):
    calls=list(lines(folder/'wet_transactions.jsonl'))
    decisions=list(lines(folder/'receipts.jsonl'))
    check(len(calls)==COUNT+2 and len(decisions)==COUNT,'Message count')
    initial=old.stocks(rows[JOIN])[-1]
    previous=None
    for i,record in enumerate(calls):
        check(set(record)=={'request','response'},'Extra message fields')
        if i==0:
            op,body='initialize',dict(folder=linux(folder))
        elif i==COUNT+1:
            op,body='close',{}
        else:
            sample=decisions[i-1]
            check(sample['frame']==(i-1)*12 and sample['tick']==JOIN+i-1,'Receipt shift')
            op,body='step',dict(frame=sample['frame'],signals=sample['signals'])
        check(encode(record['request'])==encode(dict(operation=op,sequence=i+1,payload=body)),'Sensor substitution')
        ack=record['response']
        check(set(ack)=={'ok','sequence','snapshot','result'} and type(ack['sequence']) is int
              and ack['sequence']==i+1 and ack['ok'] is True,'Invalid or missing acknowledgement')
        snap=ack['snapshot']
        if i==0:
            check(encode(snap)==encode(ack['result']),'Join changed')
        elif i==COUNT+1:
            check(ack['result'] is None and encode(snap)==encode(previous),'Close snapshot drift')
        else:
            check(encode(ack['result'])==encode(dict(collector=sample['command'],grant=sample['grant'])),
                  'Altered PLC receipt')
            for h,q in zip(('outletMass','outletTracer','outletEnergy'),sample['delta'],strict=True):
                check(snap['B'][h]-previous['B'][h]==q,'Receipt does not match delivered increment')
        j=min(COUNT,i)
        # This S1 program includes W5's stop image. No stop is scheduled in
        # this 42 s window. Check it before applying the earlier fluid reader.
        check(encode(snap['planned_stop'])==encode(dict(on=1,held=[0,0],hold=0)),'Unexpected stop status')
        old.snapshot({k:x for k,x in snap.items() if k!='planned_stop'},rows[JOIN+j],j,initial)
        previous=snap
    return decisions


def total_stock(rows,decisions,waste,arm):
    check(len(waste)==COUNT-230,'Missing pump accounting')
    stock0=(0.,0.,0.) if arm=='matched' else (.43,0.,43000.)
    external=(0.,0.,0.)
    cup=[0.,0.,0.]
    peaks=[0.,0.,0.]
    peak_at=[0,0,0]
    free=[0.,0.,0.]
    active=[0.,0.,0.]
    received=[0.,0.,0.]
    for n,entry in enumerate(decisions):
        tick=JOIN+n
        if entry['command']['destination']==1:
            check(n<230 and entry['signals']['indexed'] and entry['signals']['up'],'Uncontained dose')
            cup=[a+b for a,b in zip(cup,entry['delta'],strict=True)]
        else:
            check(entry['command']['destination']==0,'Unplanned package grant')
            wet.near(entry['delta'],wet.EMPTY,wet.TINY,'Unassigned flow')
            free=[a+b for a,b in zip(free,entry['delta'],strict=True)]
        if n<230:
            line=wet.EMPTY
            receiver=stock0
        else:
            q=waste[n-230]
            check(q['tick']==tick and q['end_tick']==tick+1 and
                  q['drain'] is bool(entry['command']['drain']),'Pump clock or command')
            if entry['exchange']:
                check(n==295 and arm=='recovery' and external==wet.EMPTY and
                      entry['exchange']['stock']==receiver,'Exchange custody')
                external=tuple(receiver)
                receiver=wet.EMPTY
            active=[a+b for a,b in zip(active,q['delta'],strict=True)]
            received=[a+b for a,b in zip(received,q['received'],strict=True)]
            cup=[a-b for a,b in zip(cup,q['delta'],strict=True)]
            wet.near(cup,q['cup'],wet.METER_TOL,'Cup transfer')
            line=q['line']
            wet.near([a-b for a,b in zip(active,received)],line,wet.METER_TOL,'Line transfer')
            wet.near([a+b for a,b in zip(receiver,q['received'])],q['receiver'],wet.METER_TOL,'Tank transfer')
            receiver=q['receiver']
        # Compare the complete physical outflow to every recipient at every right endpoint.
        discharge=wet.accumulate([wet.change(wet.extract(rows[tick+1],h,wet.TOTAL),
                       wet.extract(rows[JOIN],h,wet.TOTAL)) for h in wet.HEADS+wet.INACTIVE])
        net=wet.change(wet.accumulate([cup,line,receiver,external,free]),wet.accumulate([discharge,stock0]))
        wet.near(net,wet.EMPTY,[1e-12,1e-12,1e-6],'Custody residual')
        for k,error in enumerate(map(abs,net)):
            if error>peaks[k]:
                peaks[k]=error
                peak_at[k]=tick+1
    wet.near(free,wet.EMPTY,wet.STOCK_TOL,'Unassigned accumulation')
    return dict(max_custody_residuals_kg_marker_J=peaks,at_ticks=peak_at,cup=cup,line=line,
                active_receiver=receiver,transferred_sealed=external,accounted_roundoff=free,
                pending_package_grants=0,opening_receiver=stock0)


def audit(folder):
    folder=folder.resolve()
    check(folder.parent==BASE and digest(CONFIG)==CONFIG_PIN and
          digest(Path(old.__file__))==MONITOR and digest(Path(wet.__file__))==ASSAY,'Scope changed')
    settings=read(CONFIG)
    proto=read(folder/'protocol.json')
    arm=proto['arm']
    check(arm in EXPECTED and proto['settings']==settings and proto['api']=='s1.collector.v1' and
          proto['whole_testbed_qualified'] is False and proto['clock']['resolution']<=1e-6
          and proto['clock']['monotonic'] is True,'Unapproved protocol')
    check(proto['sources']['setup/run_collector_join.py']==SOURCE
          and proto['sources']['sim/materialflow/collector_worker.py']==OWNER,'Wrong driver')
    for name,key in proto['sources'].items():
        p=(ROOT/name).resolve()
        check(p.is_relative_to(ROOT) and digest(p)==key,'Drift in '+name)
    result=read(folder/'result.json')
    check(result['status']=='complete' and result['arm']==arm and result['closed_loop'] is True and
          result['live_wet'] is True and result['frames']==5041 and result['package_grants']==0 and
          result['assay'] is result['customer_release'] is result['whole_testbed_qualified'] is False
          and not any('failure' in name for name in result),'Missing or unsuccessful trial')
    check(set(result['files'])==FILES and all(digest(folder/name)==key for name,key in result['files'].items()),
          'File mismatch')
    raw=folder.with_suffix('.log').read_bytes()
    output=raw.decode('utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
    check('Simulation App Shutting Down' in output and 'Wet join 2931.8' in output and
          [json.loads(x) for x in output.splitlines() if x.startswith('{"status":')]==[result],'Launch log')
    cfg=read(wet.CFG)
    check(digest(wet.CFG)==wet.CONFIG_DIGEST,'Wet limits')
    cfg.update(stop_tick=STOP)
    plan=read(wet.PLANT)['native_line']
    line=read(folder/'native_line/result.json')
    join=read(folder/'native_line/join.json')
    check(line['join_tick']==join['join_tick']==JOIN and line['last_tick']==STOP
          and line['native_process_exit_code']==0 and line['release_hold']['python_grant'] is False
          and line['wet_plc']['transactions']==STOP-1 and join['released']==[1,1]
          and 'restored_from' not in line,'Incomplete physical campaign')
    rows,edges,balances=wet.read_native(folder,cfg,line,join)
    decisions=pair_calls(folder,rows)
    waste=list(lines(folder/'waste.jsonl'))
    stock=total_stock(rows,decisions,waste,arm)
    prior=read(ROOT/'docs/evidence/plantarena-diagnostic-20261221/priming01/audit02.json')
    check(balances['startup_physics_sha256']==prior['prime']['balances']['startup_physics_sha256'],
          'Different physical initialization')
    solver=wet.owner_readback(folder,line)
    history=owner_history(folder,plan,line,edges)
    timers=history['windows']
    check(solver['native_returns']==history['returns'] and timers['total_span_s']<=result['wall_s']
          and timers['initialization_s']<=result['join_wall_s'],'Timing or raw count')
    first=next(i for i,x in enumerate(decisions) if x['command']['permit'])
    check(first==EXPECTED[arm]==result['permit_at'] and all(x['command']['permit'] for x in decisions[first:]),
          'Dry clearance missing or not maintained')
    refs={name:digest(folder/name) for name in ('result.json','native_line/owner/io_events.jsonl',
          'native_line/owner/native_frames.jsonl','wet_worker.stderr.log')}
    check(all(digest(folder/name)==key for name,key in result['files'].items()),'Files changed during readback')
    return dict(verified=True,strict_timing_passed=timers['strict_pass'],arm=arm,
                authority='Local OpenPLC wet channel and physical owner',balances=balances,solver=solver,
                owner=history,recipient_balance=stock,first_permit_s=first/10,
                relative_to_reference_request_s=(first-368)/10,wall_s=result['wall_s'],files=result['files']|refs,
                reader_sha256=digest(Path(__file__)),customer_release=False,whole_testbed_qualified=False,
                observed_package_delivery=None,formal_rank=None)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    check(args.output.resolve().parent==BASE/'clock_reader','Use dedicated review folder')
    with args.output.open('x',encoding='utf8',newline='\n') as out:
        try:
            report=audit(args.folder)
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc)),out)
            raise
        json.dump(report,out,indent=2,allow_nan=False)
        out.write('\n')
    print(report['verified'],report['first_permit_s'],report['owner']['windows'])
    raise SystemExit(0 if report['strict_timing_passed'] else 1)
