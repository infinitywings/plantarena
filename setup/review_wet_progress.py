"""Read a bounded, closed checkpoint of the registered live05 wet study.

Use python -I -S -B setup/review_wet_progress.py. Results are observations
only. No horizon or grade is inferred from an open, stale or closed source.
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT/'outputs/plantarena_recovery_20261222'
REGISTRATION = '562c88441021ff0f04546acd77a5f1f9235751502e199104fe6a7c99106551c1'
STARTUP = '3839bf993ea75dd62011f19724956de059ab6c2e26422f4450dc8222dfa479d5'
SHARED = '97410a136cb2a99ce86e4b8ce29185ec451997c3e6f3e48e025f63dc6f5e8b3a'
READERS = {
    'recovered_balance':'40d8a479b20ed81a0bb9cd8f65011f215f2d9f0fbb0de73e3e1c806635209033',
    'audit_recovered_recipe':'59ec956f027002703b854f9a7f518f39425520b8fd807950d7664ef0a89b3f99',
    'audit_recovery_bench':'86017c0869aa3bb90bb6e1cb33d432f8f6d7a5ae5c966ba47ddcafc31d133ee7',
    'review_recovery_heat':'25ebd1c7db11eeb261767d961b2cbe577b1317dea57eadd3f28b1655cb2b9bc2',
    'recovered_lots':'4347087518ffba48b80a215fd06a2d145ded287b08f06a7484ff4f44796f4bb6'}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def decode(data):
    def unique(items):
        record = dict(items)
        require(len(record)==len(items),'Duplicate key')
        return record

    def numeric(x):
        n = float(x)
        require(math.isfinite(n),'Nonfinite JSON')
        return n
    return json.loads(data,object_pairs_hook=unique,parse_constant=numeric,parse_float=numeric)


def pin(path, expected=None):
    require(path.is_file() and not path.is_symlink(),'Missing or indirect '+path.name)
    with path.open('rb') as f:
        h = hashlib.file_digest(f,'sha256').hexdigest()
    require(expected is None or h==expected,'Digest mismatch '+path.name)
    return h


def frozen(path,expected):
    pin(path,expected)
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==expected,'Changed '+path.name)
    return decode(raw)


def helpers():
    """Only reviewed local arithmetic. The trial cannot supply a module path."""
    require(sys.dont_write_bytecode,'Use python -B to leave reader sources untouched')
    loaded = {}
    for key,expected in READERS.items():
        path = HERE/(key+'.py')
        pin(path,expected)
        spec = importlib.util.spec_from_file_location(key,path)
        module = importlib.util.module_from_spec(spec)
        if key=='review_recovery_heat':
            prior = sys.modules.get('audit_recovery_bench')
            saved = list(sys.path)
            sys.modules['audit_recovery_bench'] = loaded['audit_recovery_bench']
            try:
                spec.loader.exec_module(module)
            finally:
                sys.path[:] = saved
                if prior is None:
                    sys.modules.pop('audit_recovery_bench')
                else:
                    sys.modules['audit_recovery_bench'] = prior
        else:
            spec.loader.exec_module(module)
        loaded[key] = module
    return loaded


def startup():
    source = BASE/'live05'
    info = frozen(source/'registration.json', REGISTRATION)
    policy = frozen(ROOT/'configs/design/recovery_wet_control_v1.json',info['control'])
    stands = frozen(ROOT/'configs/design/recovery_stand_protocol_v1.json',info['stands'])
    require(info['stage']=='production' and info['finite_rack'] is True and
            stands['fixed_inputs']['stand']==info['inputs']['setup/recovered_stands.py'],'Wrong study')
    for key,expected in info['inputs'].items():
        pin(ROOT/key,expected)
    pin(HERE/'run_recovered_plant.py', info['runner'])
    pin(HERE/'launch_recovered_plant.ps1',info['launcher'])
    pin(ROOT/'docs/scenarios/RECOVERY_TERMINAL_EVENT_20261222_EN.md',info['terminal_policy'])
    build = BASE/'coupledBuild01'
    bundle = frozen(build/'bundle.json', info['build'])
    require(info['build']==policy['build'],'Unregistered build')
    contract = frozen(build/'contract.json',bundle['artifacts']['contract.json'])
    first = frozen(source/'initialization.json', STARTUP)
    reference = BASE/'live04'
    previous = frozen(BASE/'joint_review'/(info['prior']+'.json'),info['prior'])
    require(previous['original']=='live04' and previous['receipt']==SHARED and previous['verified'] is True and
            previous['stage']=='shared' and previous['coverage']['credited']==12001, 'Shared gate')
    baseline = frozen(reference/'receipt.json',SHARED)
    require(baseline['initialization.json']==STARTUP,'Different reference initialization')
    pin(reference/'initialization.json', STARTUP)
    pin(reference/'native.csv', baseline['native.csv'])
    return policy,contract,first


def checkpoints(raw):
    """A producer publishes progress after writing the corresponding CSV row."""
    cut = raw.rfind(b'\n')+1
    require(cut>0,'No closed checkpoint')
    points = {}
    for n,line in enumerate(raw[:cut].splitlines()):
        obj = decode(line)
        require(type(obj['tick']) is int and obj['tick']==n*100 <= 115000,'Checkpoint sequence')
        points[obj['tick']] = obj
    return points,cut,len(raw)-cut


class Prefix:
    """Bound the reader to a byte count captured before parsing.

    Ignore all later appends. On exit, rehash the exact bytes consumed to
    detect clipping, replacement or edits, including concurrent ones.
    """
    def __init__(self,path):
        require(path.is_file() and not path.is_symlink(),'Missing prefix source')
        self.path = path
        self.size = path.stat().st_size
        self.stream = path.open('rb')
        self.h = hashlib.sha256()
        self.used = 0

    def line(self):
        body = self.stream.readline(max(0,self.size-self.used))
        require(body.endswith(b'\n'),'Unclosed or missing committed row in '+self.path.name)
        self.h.update(body)
        self.used += len(body)
        return body

    def recheck(self):
        check = hashlib.sha256()
        with self.path.open('rb') as current:
            left = self.used
            while left:
                block = current.read(min(left,1024*1024))
                require(block,'Prefix truncated during review')
                left -= len(block)
                check.update(block)
        require(check.digest()==self.h.digest(),'Prefix changed during review')
        return dict(sha256=self.h.hexdigest(),bytes=self.used)


def numeric(text):
    if text in ('True','False'):
        return text=='True'
    value = float(text)
    require(math.isfinite(value),'Nonfinite native reading')
    return value


def deliveries(stream, startup_frame, init, payload, end):
    """Match public delivery to the owner log and stage/commit receipts in order."""
    tick = 0
    epoch = 0
    write = commit = receipt = provisional = None
    current = [0.]*28
    while tick < end:
        x = decode(stream.line())
        kind = x['event']
        if kind=='initialized':
            require(provisional is None and tick==0,'Duplicate commissioning')
            provisional = x['snapshot']
            changes = {k:[v,startup_frame[k]] for k,v in provisional.items() if startup_frame[k]!=v}
            require(changes==init['observations'] and not init['public_changes'] and
                    startup_frame['time']==provisional['time']==0 and
                    startup_frame['phase']=='commissioning_zero' and startup_frame['sequence']==1,
                    'Wrong opening event')
            yield startup_frame
        elif kind=='prepare_write':
            require(write is None and x['transaction_id']=='wet-'+str(tick) and
                    x['epoch']==epoch+1 and len(x['values'])==29 and x['values'][-1]==epoch+1 and
                    x['tags']==[f'requested[{j}]' for j in range(1,29)]+['requestedEpoch'],'Invalid preparation')
            write = x
        elif kind=='commit_write':
            require(write is not None and commit is None and write['transaction_id']==x['transaction_id'] and
                    x['bit'] is bool((epoch+1)%2) and abs(x['time_s']-tick/10)<1e-7,'Unmatched commit')
            commit = x
        elif kind=='model_receipt_observed':
            require(commit and receipt is None and x['transaction_id']==commit['transaction_id'],'Unmatched receipt')
            receipt = x['receipt']
        elif kind=='epoch_delivered':
            require(provisional is not None and abs(x['target_s']-(tick+1)/10)<1e-7,'Wrong delivery time')
            z = x['snapshot']
            if write is not None:
                epoch += 1
                current = write['values'][:28]
                require(commit and receipt and receipt['epoch']==epoch and receipt['consumed_at_s']==z['consumedAt']
                        and abs(z['consumedAt']-tick/10)<1e-7 and
                        receipt['payload']==dict(zip(payload,current,strict=True)), 'False delivery')
                write = commit = receipt = None
            require(z['consumedEpoch']==epoch and z['rejectedCommits']==0 and
                    [z[f'applied[{j}]'] for j in range(1,29)]==current, 'Unconfirmed actuator state')
            tick += 1
            yield z
        elif kind=='process_closed':
            raise ValueError('Premature close')


def heads():
    return {n+h:dict(first_open_tick=None,first_measured_tick=None,first_source_tick=[None,None],
                     openings=0,peak_flow_kg_s=0.,on=False,kg=0.,source_kg=[0.,0.])
            for n in ('1','2') for h in ('A','B')}


def record_heads(data,z,tick,gate):
    for name,record in data.items():
        i,h = name
        base = f'wet.line[{i}].fill{h}.'
        index = (24 if h=='A' else 26)+int(i)
        on = z[f'applied[{index}]']==1.
        if on and not record['on']:
            record['openings'] += 1
            if record['first_open_tick'] is None:
                record['first_open_tick'] = tick-1
        record['on'] = on
        record['kg'] = z[base+'transferredMass']
        record['peak_flow_kg_s'] = max(record['peak_flow_kg_s'],z[base+'massFlow'])
        if record['kg']>gate and record['first_measured_tick'] is None:
            record['first_measured_tick'] = tick
        for j in (0,1):
            value = z[base+f'transferredOrigin[{j+1}]']
            record['source_kg'][j] = value
            if value>gate and record['first_source_tick'][j] is None:
                record['first_source_tick'][j] = tick


def status(*, failed, closed, partial, issues, age, stale):
    if failed:
        return 'failed_record'
    if issues:
        return 'observed_discrepancy'
    if partial:
        return 'partial_checkpoint'
    if closed:
        return 'closed_requires_final_audit'
    if age<0 or age>stale:
        return 'stale_checkpoint'
    return 'observed_prefix'


def monitor(stale=120., stop=None):
    require(math.isfinite(stale) and stale>0,'Expected a positive staleness window')
    policy,contract,init = startup()
    source = BASE/'live05'
    progress = source/'progress.jsonl'
    captured = progress.read_bytes()
    samples,committed,tail = checkpoints(captured)
    current = max(samples)
    end = current if stop is None else stop
    require(type(end) is int and end in samples and 0<end<=current,'Choose a closed 100-tick checkpoint')
    readers = helpers()
    balance = readers['recovered_balance'].Balance(policy)
    heat = readers['review_recovery_heat'].ThermalOverlap()
    recipe = readers['audit_recovered_recipe'].RecipeWitness(policy)
    lots = readers['recovered_lots'].LotWitness(policy)
    head = heads()
    data = {}
    phase_conflicts = []
    issues = []
    source_gate = policy['gates']['origin_witness_kg']
    columns = contract['spec']['read_channels']
    shared = BASE/'live04/native.csv'
    same = 0
    first_different = None
    first_trip = None
    try:
        for member in ('native.csv','owner/io_events.jsonl','owner/native_frames.jsonl','progress.jsonl'):
            data[member] = Prefix(source/member)
        wet = data['native.csv']
        log = data['owner/io_events.jsonl']
        opening = decode(data['owner/native_frames.jsonl'].line())
        owner = deliveries(log,opening,init,contract['spec']['payload'],end)
        with shared.open('rb') as baseline:
            header = wet.line()
            require(header==baseline.readline() and next(csv.reader([header.decode()]))==columns,'Changed wet header')
            for t in range(end+1):
                raw = wet.line()
                if t<=12000:
                    if raw==baseline.readline():
                        same += 1
                    elif first_different is None:
                        first_different = t
                row = dict(zip(columns,map(numeric,raw.decode('ascii').rstrip().split(',')),strict=True))
                at = next(owner,None)
                require(at is not None and all(row[k]==at[k] and type(row[k]) is type(at[k]) for k in columns),
                        f'Owner observation mismatch at {t}')
                require(abs(t*.1-row['time'])<1e-7,'Missing wet interval')
                balance.add(row)
                heat.add(row)
                recipe.add(row)
                lots.add(row)
                record_heads(head,row,t,source_gate)
                if row['rec.trip'] and first_trip is None:
                    first_trip=t
                if t in samples:
                    entry = decode(data['progress.jsonl'].line())
                    require(entry==samples[t] and all(entry[k]==row[src] for k,src in
                            [('epoch','consumedEpoch'),('pressure','rec.evapP'),('rework_kg','rec.rawKg'),
                             ('admitted_kg','wet.admittedMass'),('stock_kg','wet.stock.raw.mass')]),
                            'Checkpoint and CSV differ')
                    reconstructed = [line.phase for line in recipe.lines]
                    if entry['phase']!=reconstructed and len(phase_conflicts)<5:
                        phase_conflicts.append(dict(tick=t,logged=entry['phase'],reconstructed=reconstructed))
        require(next(owner,None) is None,'Extra credited sample')
        custody = {member:stream.recheck() for member,stream in data.items()}
        if end==current:
            require(custody['progress.jsonl']['bytes']==committed and
                    custody['progress.jsonl']['sha256']==hashlib.sha256(captured[:committed]).hexdigest(),
                    'Published checkpoint changed')
    finally:
        for value in data.values():
            value.stream.close()
    # No fabrication of terminal history, pot receipts or phase transitions.
    # Read only current observer state, after the intervals through 'end'.
    lines = []
    for line in recipe.lines:
        p = line.p
        lines.append(dict(line=line.index,phase=line.phase,program_index=line.step,
                          measured_receiver_kg=row[p+'measuredReceiverMass'],
                          reactor_K=row[line.true],reactor_kg=row[p+'reactor.mass'],
                          water_kg=row[p+'waterFeed.transferredMass'],stock_kg=row[p+'stockFeed.transferredMass'],
                          stock_source_kg=[row[p+f'stockFeed.transferredOrigin[{j}]'] for j in (1,2)],
                          waste_crossing_kg=row[p+'toWaste.transferredMass'],waste_inventory_kg=row[p+'waste.mass'],
                          charges_started=len(line.batches),
                          releases_completed=sum(x.get('from')=='release' for x in line.expected),
                          cleaning=line.cip or None,
                          last_transition=next((x for x in reversed(line.expected) if 'to' in x),None),
                          faults=line.faults))
    b = balance.report()
    overlap = heat.report()
    overlap['observed_thresholds_met'] = overlap.pop('passed')
    for reason,present in [('balance',b['failures']),('recipe',recipe.errors or any(line.faults for line in recipe.lines)),
                           ('phase_checkpoint',phase_conflicts),('recovery',lots.failures),
                           ('trip',first_trip is not None),('baseline_mismatch',first_different is not None)]:
        if present:
            issues.append(reason)
    age = time.time()-progress.stat().st_mtime
    failed = (source/'failure.json').exists()
    closed = (source/'receipt.json').exists()
    state = status(failed=failed,closed=closed,partial=tail,issues=issues,age=age,stale=stale)
    pin(source/'registration.json',REGISTRATION)
    pin(source/'initialization.json',STARTUP)
    return dict(status=state,issues=issues,samples=end+1,through_tick=end,through_s=end/10,
                planned_horizon_s=policy['stages']['production'],latest_initial_checkpoint=current,
                checkpoint_age_s=round(age,3),stale_after_s=stale,partial_progress_bytes=tail,
                failure_record_present=failed,final_receipt_present=closed,
                source_prefixes=custody,registration_sha256=REGISTRATION,startup_sha256=STARTUP,
                readers=READERS,monitor_sha256=pin(Path(__file__)),shared_receipt_sha256=SHARED,
                shared_rows_compared=min(12001,end+1),identical_shared_rows=same,
                first_different_tick=first_different,full_startup_match=same==12001,
                balance=dict(failures=b['failures'],peaks=b['peaks'],end=b['end']),
                thermal_overlap=overlap,lines=lines,join_tick=recipe.join,
                recipe_errors=recipe.errors,checkpoint_conflicts=phase_conflicts,
                first_accepted_source_s=recipe.receipts,first_stock_source_s=recipe.crossed,
                first_stock_meter_source_s=lots.first_draw,heads=head,
                first_trip_tick=first_trip,raw_kg=row['rec.rawKg'],phase_liquid_kg=row['rec.evapKg'],
                vapor_kg=row['rec.vaporKg'],condensate_kg=row['rec.condensateKg'],
                pumped_source_kg=[row[f'rec.pumped[{j}]'] for j in (1,2)],
                rejected_source_kg=[row[f'rec.rejectOrigin[{j}]'] for j in (1,2)],
                recovery_faults=lots.failures,observed_inlet_intervals=lots.windows,
                source_threshold_kg=source_gate,verified=False,eligible=False,formal_rank=None,admitted=False,
                scope='Prefix only, including the commissioning frame and owner deliveries. Head crossings '
                      'are gross measurements including prime, pending liquid and idle tails. No dosing, '
                      'batch, CIP, phase-state, terminal, solver replay, package or release credit.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tick',type=int,help='Existing closed checkpoint, multiple of 100')
    parser.add_argument('--stale-s',type=float,default=120.)
    parser.add_argument('--output',type=Path,help='New file under outputs/plantarena_recovery_20261222/monitor')
    args = parser.parse_args()
    try:
        data = monitor(args.stale_s,args.tick)
    except (ValueError,KeyError,IndexError,TypeError,OverflowError,OSError,StopIteration,csv.Error) as exc:
        data = dict(status='unavailable',reason=str(exc),verified=False,eligible=False,admitted=False,formal_rank=None)
    body = (json.dumps(data,allow_nan=False,indent=2)+'\n').encode()
    if args.output:
        directory = BASE/'monitor'
        require(args.output.resolve().parent==directory.resolve() and not directory.is_symlink()
                and not directory.is_junction(),'Choose a new monitor file outside the acquisition')
        directory.mkdir(exist_ok=True)
        with args.output.open('xb') as f:
            f.write(body)
        print(json.dumps(dict(status=data['status'],through_tick=data.get('through_tick'),
                              reason=data.get('reason'),issues=data.get('issues'),sha256=hashlib.sha256(body).hexdigest())))
    else:
        print(body.decode(),end='')
    return 0 if data['status']=='observed_prefix' else 2


if __name__=='__main__':
    raise SystemExit(main())
