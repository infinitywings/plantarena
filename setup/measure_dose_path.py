"""Offline wet collection accounting for live05.

CLI prints the six-archive result. evaluate(stream, checkpoint_bytes, checkpoint_sha256)
also accepts longer *sealed* native CSV byte-line streams including the same header
and opening history. No controller, solver, current log or device is opened.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audit_charge_inventory as inv
from audit_charge_inventory import add, difference as sub, require, quantities, composition, ZERO
from review_wet_progress import decode
import audit_recovered_recipe as recipe

STOCK = 'c94ff9f8913d3944fba986eb46152c614cf3d70639c95db2abcd9ea077a745e8'
RECIPE = '59ec956f027002703b854f9a7f518f39425520b8fd807950d7664ef0a89b3f99'
MARKER = 2e-6
EPS = (1e-6, 1e-11, 1e-7, 1e-7)
TAGS = ('[1]', '[2]')


def closed(residual, name):
    require(all(abs(v) <= eps for v, eps in zip(residual, EPS, strict=True)), name)
    return quantities(residual)


def share(parcel):
    require(parcel[0] > 0, 'Need a positive physical mass')
    return parcel[1] / (MARKER * parcel[0])


def feed_balance(out, retained_change, received, tank_change, inactive_change, inactive_out):
    """Two independent observations of the liquid crossing the active hose inlet."""
    feed = add(out, retained_change)
    alternate = sub(received, add(tank_change, inactive_change, inactive_out))
    residual = closed(sub(feed, alternate), 'Unclosed inlet ledger')
    require(feed[0] > 0 and alternate[0] > 0, 'Nonpositive hose feed')
    return feed, alternate, residual


def signed(out, hose_change, receiver_before):
    """Split dose-minus-receiver into moving inlet and retained inventory effects."""
    feed = add(out, hose_change)
    require(min(out[0], feed[0], receiver_before[0]) > 0, 'Nonpositive dose, inlet or receiver')
    terms = {}
    for key, j, scale in (('marker_equivalent', 1, MARKER), ('origin_1', 2, 1.), ('origin_2', 3, 1.)):
        initial = receiver_before[j]/(receiver_before[0]*scale)
        average = feed[j]/(feed[0]*scale)
        final = out[j]/(out[0]*scale)
        effect = (average*hose_change[0]-hose_change[j]/scale)/out[0]
        require(abs(final-initial-(average-initial)-effect) < 1e-12, 'Signed dose decomposition')
        terms[key] = dict(receiver_at_grant=initial, average_feed=average, through_quiet=final,
                          feed_minus_receiver=average-initial, retention_effect=effect)
    return terms


def frame(row, lane):
    """Retain the complete downstream boundary at charge, release and dose edges."""
    def store(key):
        p = lane.p + key + '.'
        return tuple(row[p+field] for field in ('mass','tracerMass','originMass[1]','originMass[2]'))

    def meter(key):
        p = lane.p + key + '.transferred'
        return tuple(row[p+field] for field in ('Mass','Tracer','Origin[1]','Origin[2]'))

    active = 'fill'+lane.head
    off = 'fillB' if lane.head=='A' else 'fillA'
    return dict(bulk=add(store('buffer'),store('receiver')), receiver=store('receiver'),
                buffer=store('buffer'), line=store('toReceiver'), hose=store(active), off=store(off),
                input=meter('toBuffer'), inlet=meter('toReceiver'), output=meter(active), inactive=meter(off),
                delivered_J=row[lane.p+active+'.transferredEnthalpy'],
                receiver_reading=row[lane.p+'measuredReceiverMass'],
                buffer_reading=row[lane.p+'measuredBufferMass'])


def delta(first, last, key):
    return sub(last[key], first[key])


def both_feeds(first, last):
    return add(*(delta(first,last,k) for k in ('output','inactive','hose','off')))


def release_partition(release, grant):
    """Reconcile the receiver's target error in stock-equivalent kg at grant.

    B is the controller's planned delivered mass, D the planning allowance.
    B*(planned - target) + D*(previous - target) = 0. The measured
    charge-to-stop stream replaces B. The remaining mass and tracer terms
    close the *release-entry to grant* boundary, including later deliveries
    and any earlier pots already drawn.
    """
    cfg, start = release['plan'], release['entry']
    target = cfg['target']
    prior, planned = cfg['prior'], cfg['planned']
    B, D = cfg['batch_kg'], cfg['allowance_kg']
    bulk, line = start['bulk'], start['line']
    delivered = release['delivered']
    observed = delta(start,grant,'input')
    outside = sub(observed,delivered)
    earlier = both_feeds(start,grant)
    remain = add(grant['buffer'],grant['line'])
    predicted = sub(add(bulk,line,observed),add(earlier,remain))
    residual = closed(sub(grant['receiver'],predicted), 'Release to receiver boundary')
    require(abs(B*(planned-target) + D*(prior-target)) < 1e-12, 'Broken blend plan')

    def excess(v):
        return v[1]/MARKER - v[0]*target

    amounts = dict(
        bulk_mass=(bulk[0]-D)*(prior-target),
        bulk_marker=bulk[1]/MARKER-bulk[0]*prior,
        retained_connection=excess(line),
        batch_mass=(delivered[0]-B)*(planned-target),
        batch_marker=delivered[1]/MARKER-delivered[0]*planned,
        transfer_window=excess(outside),
        remaining_buffer_connection=-excess(remain),
        prior_hose_feeds=-excess(earlier))
    terms = {key:value/grant['receiver'][0] for key,value in amounts.items()}
    return dict(release_to_grant_input=composition(observed),
                input_minus_charge_to_stop=quantities(outside),
                earlier_inlets_to_both_hoses=quantities(earlier),
                remaining_buffer_connection=composition(remain),
                receiver_residual=residual, contributions=terms,
                signed_residual=share(grant['receiver'])-target-math.fsum(terms.values()))


def dose(first, last, close, release, prime):
    out = delta(first,last,'output')
    hose = delta(first,last,'hose')
    feed, alternate, residual = feed_balance(out,hose,delta(first,last,'inlet'),
                           delta(first,last,'receiver'),delta(first,last,'off'),delta(first,last,'inactive'))
    terms = signed(out,hose,first['receiver'])
    prior = release_partition(release,first)
    marker = terms['marker_equivalent']
    target = release['plan']['target']
    components = dict(**prior['contributions'], moving_feed=marker['feed_minus_receiver'],
                      hose_retention=marker['retention_effect'])
    gap = share(out)-target
    error = gap-math.fsum(components.values())
    require(abs(error-prior['signed_residual']) < 1e-12, 'Inconsistent composition accounting')
    grade = None if prime else dict(target=target, difference=gap,
              mass_in_historical_band=abs(out[0]-1.)<=.02, share_in_historical_band=abs(gap)<=.03)
    return dict(receiver_public_kg=first['receiver_reading'], receiver=composition(first['receiver']),
                opening_hose=composition(first['hose']), quiet_hose=composition(last['hose']),
                hose_inventory_change=quantities(hose), measured_inlet=composition(feed),
                inlet_from_receiver=composition(alternate), inlet_residual=residual,
                through_quiet=composition(out), through_quiet_enthalpy_J=last['delivered_J']-first['delivered_J'],
                included_tail=quantities(delta(close,last,'output')), partition=terms,
                before_grant=prior, signed_share_terms=components, share_residual=error,
                historical_comparison=grade)


def rows(stream, checkpoint, anchor):
    stream = iter(stream)
    header = next(stream,None)
    require(header and inv.digest(header)==inv.HEADER, 'Unexpected wet header')
    keys = header.decode('ascii').strip().split(',')
    h = hashlib.sha256(header)
    size = len(header)
    count = 0
    for raw in stream:
        require(count < checkpoint['samples'] and raw.endswith(b'\r\n'), 'Incomplete or extra row')
        size += len(raw)
        h.update(raw)
        if count == inv.END:
            require(anchor==dict(bytes=size,sha256=h.hexdigest()), 'Unmatched opening campaign')
        cells = raw.rstrip().split(b',')
        values = [True if v==b'True' else False if v==b'False' else float(v) for v in cells]
        count += 1
        yield dict(zip(keys,values,strict=True))
    require(count == checkpoint['samples'] and checkpoint['source_prefixes']['native.csv']==
            dict(bytes=size,sha256=h.hexdigest()), 'Changed or incomplete campaign')


def vector(obj):
    return tuple(obj[k] for k in inv.LABELS)


class PathWitness:
    def __init__(self, lane):
        self.lane = lane
        self.i = lane.index
        self.name = lane.head
        self.cmd = 25 if self.name=='A' else 28
        self.drain = 8 if self.i==1 else 14
        self.events_seen = self.pot_count = 0
        self.releases = []
        self.shots = []
        self.pending = None
        self.closed = self.moved = None
        self.before = None
        self.ready = 0
        self.peak = 0.
        self.current = None
        self.meter = lane.p+'fill'+self.name+'.transferredMass'

    def stages(self, k, left, right):
        line = self.lane
        for ev in line.expected[self.events_seen:]:
            if ev.get('event')=='charge_plan':
                self.charge = frame(left,line)
                recipe_name = line.names[ev['step']]
                self.plan = dict(batch_kg=ev['delivered_batch_kg'], allowance_kg=ev['downstream_heel_kg'],
                    prior=ev['assumed_downstream_share'], planned=ev['planned_batch_share'],
                    target=recipe.RECIPES[recipe_name][1], charge_s=k/10, recipe=recipe_name)
            if ev.get('to')=='release':
                require(self.pending is None and not self.current, 'Release overlaps a collection')
                self.current = dict(batch=len(self.releases)+1, plan=self.plan, entry=frame(left,line),
                                    start_tick=k, first_command_tick=None, stop_tick=None)
                if self.releases:
                    require(self.current['entry']['receiver_reading']<1.99775 and not left[f'applied[{self.drain}]'],
                            'Receiver guard failed at release')
            if ev.get('from')=='release':
                require(self.current and self.current['first_command_tick'] is not None, 'Uncommanded release')
                stop = frame(left,line)
                delivered = delta(self.charge,stop,'input')
                batch = line.batches[self.current['batch']-1]
                require(batch['complete'] and batch['buffer_received_kg']==delivered[0] and
                        batch['buffer_marker_kg']==delivered[1], 'Different release totals')
                self.current.update(stop_tick=k, delivered=delivered,
                                    entry_to_stop=delta(self.current['entry'],stop,'input'))
                self.releases.append(self.current)
                self.current = None
        self.events_seen = len(line.expected)
        if self.current and right[f'applied[{self.drain-1}]'] and self.current['first_command_tick'] is None:
            self.current['first_command_tick'] = k

    def finish_previous(self, k, meter, next_grant):
        if self.shots:
            shot = self.shots[-1]
            final = sub(meter,shot.pop('_quiet'))
            shot.update(post_quiet_excluded=quantities(final),
                        all_collected_to_edge=composition(add(vector(shot['through_quiet']),final)),
                        collection_edge_tick=k, collection_closed_by_next_grant=next_grant)
        else:
            self.before = meter

    def edge(self, k, left, right, join):
        self.stages(k,left,right)
        cmd = right[f'applied[{self.cmd}]']
        require(cmd in (0,1) and right[self.meter]>=left[self.meter]-1e-8, 'Invalid dose command or reverse total')
        require(abs(right[self.lane.p+'fill'+('B' if self.name=='A' else 'A')+'.transferredMass']) <= 1e-6,
                'Inactive metering')
        if not self.pending:
            if not cmd:
                return
            require(join is not None and k>=max(self.ready,join) and self.releases and not self.current
                    and not right[f'applied[{self.drain}]'], 'Out of turn or unreleased grant')
            grant = frame(left,self.lane)
            require(grant['receiver_reading']>=1.99775, 'Public receiver low at grant')
            self.finish_previous(k,grant['output'],True)
            prime = self.name=='B' and not self.shots
            self.pot_count += int(not prime)
            limit = .35 if prime else (40.-(.35 if self.name=='B' else 0.))/38
            require(grant['output'][0]+limit <= 40. and self.pot_count<=38, 'Reservation overflow')
            self.pending = dict(open_tick=k, batch=len(self.releases), kind='prime' if prime else 'pot',
                                initial=grant)
            self.ready = k+650
            return
        pending = self.pending
        prime = pending['kind']=='prime'
        meter = left[self.meter]
        if self.closed is None:
            require(bool(cmd)==(meter-pending['initial']['output'][0] < (.25 if prime else .997)),
                    'Different close threshold')
            if not cmd:
                self.closed = k,frame(left,self.lane)
                self.moved = k,meter
            return
        require(not cmd, 'Reopened while settling')
        if meter > self.moved[1]+1e-6:
            self.moved = k,meter
        if k*.1-self.moved[0]*.1<.5:
            return
        quiet = frame(left,self.lane)
        first = pending.pop('initial')
        details = dose(first,quiet,self.closed[1],self.releases[pending['batch']-1],prime)
        self.shots.append(dict(**pending,close_tick=self.closed[0],quiet_tick=k,_quiet=quiet['output'],**details))
        self.pending = self.moved = self.closed = None

    def compare_anchor(self, inventory):
        intervals = inventory['collections']['intervals']
        require(not self.pending and len(self.shots)==len(intervals), 'Unmatched archive slots')
        for got, old in zip(self.shots,intervals,strict=True):
            require([got[k]/10 for k in ('open_tick','close_tick','quiet_tick')] ==
                    [old[k] for k in ('grant_s','close_s','quiet_s')] and got['batch']==1
                    and (got['kind']=='prime')==(old['kind']=='prime') and
                    got['through_quiet']==old['through_quiet'] and got['receiver']==old['receiver_at_grant']
                    and got['opening_hose']==old['hose_at_grant'] and
                    got['included_tail']==old['included_settling'], 'Disagreement with original collection')

    def report(self, k, last, expected, head):
        end = frame(last,self.lane)
        pending = None
        if self.pending:
            pending = dict(open_tick=self.pending['open_tick'], batch=self.pending['batch'], kind=self.pending['kind'],
                           close_tick=self.closed[0] if self.closed else None,
                           uncredited=quantities(delta(self.pending['initial'],end,'output')))
        else:
            self.finish_previous(k,end['output'],False)
        require(self.before is not None and len(self.releases)==expected['releases_completed']
                and self.lane.phase==expected['phase'] and len(self.shots)+int(bool(pending))==head['openings']
                and end['output'][0]==head['kg'] and list(end['output'][2:])==head['source_kg'],
                'Owner observation differs')
        buckets = {'prime':ZERO,'batch1':ZERO,'batch2':ZERO,'post_quiet':ZERO,
                   'pregrant':self.before,'pending':vector(pending['uncredited']) if pending else ZERO}
        for shot in self.shots:
            key = 'prime' if shot['kind']=='prime' else 'batch'+str(shot['batch'])
            buckets[key] = add(buckets[key],vector(shot['through_quiet']))
            buckets['post_quiet'] = add(buckets['post_quiet'],vector(shot['post_quiet_excluded']))
        residual = closed(sub(end['output'],add(*buckets.values())), 'Missing head increment')
        releases = []
        for record in self.releases+([self.current] if self.current else []):
            entry = record['entry']
            delivered = record.get('delivered')
            releases.append(dict(batch=record['batch'], plan=record['plan'], start_tick=record['start_tick'],
                first_command_tick=record['first_command_tick'], stop_tick=record['stop_tick'],
                public_heel_kg=entry['receiver_reading']+entry['buffer_reading'],
                public_receiver_kg=entry['receiver_reading'], actual_bulk=composition(entry['bulk']),
                entry_line=composition(entry['line']), entry_hose=composition(entry['hose']),
                entry_inactive_hose=composition(entry['off']),
                charge_to_stop=composition(delivered) if delivered else None,
                entry_to_stop=composition(record['entry_to_stop']) if delivered else None,
                against_plan=share(delivered)-record['plan']['planned'] if delivered else None))
        second = [s for s in self.shots if s['kind']=='pot' and s['batch']==2]
        return dict(line=self.i, head=self.name, phase=self.lane.phase, releases=releases,
                    slots=self.shots, pending=pending, settled_second_pots=len(second),
                    settled_second_origins_over_1mg=bool(second) and min(buckets['batch2'][2:])>1e-6,
                    dispositions={key:quantities(v) for key,v in buckets.items()}, head_residual=residual)


def evaluate(stream, checkpoint_bytes, checkpoint_sha256):
    require(inv.digest(checkpoint_bytes)==checkpoint_sha256, 'Checkpoint digest mismatch')
    owner = decode(checkpoint_bytes)
    inventory = (inv.OBSERVED/'inventory10.json').read_bytes()
    require(inv.digest(inventory)==STOCK, 'Changed inventory anchor')
    inventory = decode(inventory)
    end = owner['through_tick']
    require(owner['registration_sha256']==inv.REG and owner['samples']==end+1 and inv.END<=end<=115000
            and owner['verified'] is False and owner['admitted'] is False
            and owner['balance']['failures'][:3]==inventory['prior_failures'], 'Wrong checkpoint or failure history')
    require(inv.digest(Path(recipe.__file__).read_bytes().replace(b'\r\n',b'\n'))==RECIPE,
            'Unexpected phase reader')
    policy = (HERE.parent/'configs/design/recovery_wet_control_v1.json').read_bytes().replace(b'\r\n',b'\n')
    require(inv.digest(policy)==inv.POLICY, 'Policy changed')
    planner = recipe.RecipeWitness(decode(policy))
    lanes = [PathWitness(line) for line in planner.lines]
    previous = None
    for t,row in enumerate(rows(stream,owner,inventory['native'])):
        planner.add(row)
        if t:
            for lane in lanes:
                lane.edge(t-1,previous,row,planner.join)
        if t==inv.END:
            for lane,prior in zip(lanes,inventory['lines'],strict=True):
                lane.compare_anchor(prior)
        previous = row
    require(not planner.errors and planner.join==owner['join_tick'] and all(not l.faults for l in planner.lines),
            'Unresolved recipe discrepancy')
    lines = [lane.report(end,previous,owner['lines'][j],owner['heads'][str(lane.i)+lane.name])
             for j,lane in enumerate(lanes)]
    return dict(version='wet.dose_path.v1', rows=end+1, through_s=end/10, native=owner['source_prefixes']['native.csv'],
                checkpoint_sha256=checkpoint_sha256, inventory_sha256=STOCK, recipe_reader_sha256_lf=RECIPE,
                reader_sha256_lf=inv.digest(Path(__file__).read_bytes().replace(b'\r\n',b'\n')),
                lines=lines, failures=owner['balance']['failures'], verified=False, admitted=False,
                whole_testbed_qualified=False, formal_rank=None, physical_body=False, customer_release=False,
                basis='One tick is 100 ms. Commands in row k+1 start at tick k. Doses include settling through quiet. '
                      'The previous pot retains subsequent flow until a new opening. Pending and post-quiet mass '
                      'carry no completed-dose credit. Release completion determines operational batch assignment.',
                scope='Charge-to-stop delivery is compared with the planned blend. Settled pots are compared '
                      'descriptively with the unadjusted recipe and historical bands of 1 kg ±0.02 kg and ±0.03 '
                      'share. Marker-equivalent share uses nominal stock at 2 ppm. The signed contributions '
                      'are inventory identities, with residuals retained. They cannot identify old material age '
                      'or assay grade. The terminal stand, energy and package audits remain separate.')


def audit():
    return evaluate(inv.parts(), (inv.OBSERVED/'live05-prefix10.json').read_bytes(), inv.CHECKPOINT)


if __name__ == '__main__':
    print(json.dumps(audit(), indent=2, allow_nan=False))
