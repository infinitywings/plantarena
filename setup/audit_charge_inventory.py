"""Inspect the archived live05 changeover, without a solver or a controller.

From the checkout, run python -I -S -B setup/audit_charge_inventory.py
The report goes only to stdout. Use the terminal stand audit for production.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from verify_charge_archive import OBSERVED, SUFFIX, upstream, require
from review_second_charge import HEADER, POLICY, REG

CHECKPOINT = 'ec6253544ea6b8fe143fca3d613f414fa64c9743d5ae4801412d691cdd09ec16'
DECLARATION = 'fff6c341ad0c9a4c7d02a89a3b4a13a8299d98dc13691c0490101b8107fcee77'
END = 64300
STORES = ('toBuffer', 'buffer', 'toReceiver', 'receiver', 'fillA', 'fillB')
METERS = ('toBuffer', 'toReceiver', 'fillA', 'fillB')
LABELS = ('mass_kg', 'marker_kg', 'origin_1_kg', 'origin_2_kg')
ZERO = (0.,)*4
PLANNED = 1.75
MIN_RECEIVER = .74775 + 1.0 + .25
MARKER = 2e-6


def digest(data):
    return hashlib.sha256(data).hexdigest()


def parts():
    """Read ONLY the six archives, even if local runtime files exist."""
    yield from upstream.stream()
    for member, size, pin in SUFFIX:
        path = OBSERVED/Path(member).with_suffix('.zip')
        require(upstream.file_digest(path) == pin, 'Different ending archive')
        with zipfile.ZipFile(path) as archive:
            require(archive.namelist() == [member] and archive.getinfo(member).file_size == size,
                    'Unexpected archive contents')
            with archive.open(member) as stream:
                yield from stream


def raw_rows(stream, columns, expected):
    header = next(stream)
    require(digest(header) == HEADER, 'Different wet columns')
    keys = header.decode('ascii').strip().split(',')
    indices = {k: keys.index(k) for k in sorted(columns | {'time'})}
    h = hashlib.sha256(header)
    size = len(header)
    count = 0
    for raw in stream:
        h.update(raw)
        size += len(raw)
        fields = raw.rstrip().split(b',')
        require(raw.endswith(b'\r\n') and len(fields) == 618, 'Incomplete native frame')
        row = {k: float(fields[ix]) for k, ix in indices.items()}
        require(all(math.isfinite(v) for v in row.values()) and abs(row['time']-count/10) < 1e-7,
                'Nonfinite measurement or grid discontinuity')
        yield row
        count += 1
    require(count == END+1 and expected == dict(sha256=h.hexdigest(), bytes=size), 'Different native prefix')


def add(*vectors):
    return tuple(math.fsum(v) for v in zip(*vectors, strict=True))


def difference(a, b):
    return tuple(x-y for x, y in zip(a, b, strict=True))


def quantities(v):
    return dict(zip(LABELS, v, strict=True))


def composition(v):
    # A concentration relative to nominal stock. It cannot resolve product identity.
    return dict(**quantities(v), marker_equivalent_share=v[1]/(v[0]*MARKER) if v[0] > 0 else None)


def balance(stored, received, sent):
    return difference(add(stored, sent), received)


class Collections:
    """Read grant, threshold, quiet and idle separately on the 100 ms measurement grid."""

    def __init__(self, head):
        self.head = head
        self.active = self.closed = self.moved = None
        self.last = None
        self.idle = ZERO
        self.slots = []

    def edge(self, k, command, meter, receiver, hose):
        # k is the left observation. The grant for this interval is in row k+1.
        require(command in (0., 1.), 'Invalid mapped command')
        if self.active is None:
            if not command:
                return
            require(receiver[0] >= MIN_RECEIVER, 'Low receiver at grant')
            if self.last is not None:
                require(k-self.last >= 650, 'Overlapping collection cycle')
            self.last = k
            self.active = (k, meter, receiver, hose)
            return
        start, initial, source, line = self.active
        prime = self.head == 'B' and not self.slots
        amount = difference(meter, initial)
        if self.closed is None:
            require(bool(command) == (amount[0] < (.25 if prime else .997)), 'Wrong measured close')
            if not command:
                self.closed = self.moved = (k, meter)
            return
        require(not command, 'Reopened during settling')
        if meter[0] > self.moved[1][0]+1e-6:
            self.moved = (k, meter)
        if k*.1 - self.moved[0]*.1 < .5:
            return
        self.slots.append(dict(kind='prime' if prime else 'prior_pot', grant_s=start/10,
                               close_s=self.closed[0]/10, quiet_s=k/10,
                               hose_at_grant=composition(line), receiver_at_grant=composition(source),
                               included_settling=quantities(difference(meter, self.closed[1])),
                               through_quiet=composition(amount)))
        self.active = self.closed = self.moved = None

    def report(self, meter, limits):
        require(self.active is None, 'Missing quiet interval')
        totals = {}
        for kind in ('prime', 'prior_pot'):
            vectors = [tuple(s['through_quiet'][n] for n in LABELS) for s in self.slots if s['kind'] == kind]
            totals[kind] = add(ZERO, *vectors)
        residual = difference(meter, add(self.idle, *totals.values()))
        require(all(abs(x) <= lim for x, lim in zip(residual, limits, strict=True)), 'Head attribution')
        return dict(gross=quantities(meter), prior_pots=composition(totals['prior_pot']),
                    prime=composition(totals['prime']), before_grant_and_after_quiet=quantities(self.idle),
                    partition_residual=quantities(residual), intervals=self.slots)


def snapshot(stores, head, public, meters):
    inactive = 'fillB' if head == 'A' else 'fillA'
    selected = add(stores['buffer'], stores['toReceiver'], stores['receiver'], stores['fill'+head])
    bulk = add(stores['buffer'], stores['receiver'])
    return dict(public_buffer_and_receiver_kg=public,
                observed_minus_planning_kg=public-PLANNED,
                bulk=composition(bulk),
                downstream_including_both_hoses=composition(add(selected, stores[inactive])),
                downstream_excluding_inactive_hose=composition(selected),
                upstream_of_toBuffer_meter=composition(stores['toBuffer']),
                active_hose='fill'+head, inactive_hose=inactive,
                cumulative_meters={k: quantities(v) for k, v in meters.items()},
                individual_downstream_stores={k: composition(v) for k, v in stores.items() if k != 'toBuffer'})


class Ledger:
    def __init__(self, i, policy):
        self.i = i
        self.head, self.other = ('A', 'B') if i == 1 else ('B', 'A')
        self.plan = policy['program'][i-1]
        self.charge = 10*self.plan['second_charge_not_before_s']
        self.prefix = f'wet.line[{i}].'
        self.cmd = f'applied[{25 if i == 1 else 28}]'
        self.off = f'applied[{27 if i == 1 else 26}]'
        self.water = f'applied[{3 if i == 1 else 9}]'
        self.gates = policy['gates']
        self.limits = tuple(self.gates[k] for k in ('mass_kg', 'marker_kg', 'origin_kg', 'origin_kg'))
        self.inventory_keys = {s: tuple(self.prefix+s+'.'+k for k in
                                      ('mass', 'tracerMass', 'originMass[1]', 'originMass[2]')) for s in STORES}
        self.meter_keys = {s: tuple(self.prefix+s+'.transferred'+k for k in
                                  ('Mass', 'Tracer', 'Origin[1]', 'Origin[2]')) for s in METERS}
        self.columns = set().union(*self.inventory_keys.values(), *self.meter_keys.values())
        self.columns.update((self.cmd, self.off, self.water, self.prefix+'measuredReceiverMass',
                             self.prefix+'measuredBufferMass', self.prefix+'effectiveFill'+self.other,
                             self.prefix+'fill'+self.other+'.drive.position', self.prefix+'fill'+self.other+'.massFlow'))
        self.doses = Collections(self.head)
        self.peaks = {'buffer': ZERO, 'receiver': ZERO}
        self.previous = None
        self.opening = self.at_charge = self.charge_meter = None

    def update(self, k, row):
        stocks = {n: tuple(row[key] for key in cols) for n, cols in self.inventory_keys.items()}
        meters = {n: tuple(row[key] for key in cols) for n, cols in self.meter_keys.items()}
        active, off = meters['fill'+self.head], meters['fill'+self.other]
        p = self.prefix
        require(row[self.off] == row[p+'effectiveFill'+self.other] == 0.
                and abs(row[p+'fill'+self.other+'.drive.position']) <= 1e-6
                and abs(row[p+'fill'+self.other+'.massFlow']) <= 1e-6
                and all(abs(x) <= lim for x, lim in zip(off, self.limits, strict=True)),
                'Inactive head moved')
        require(all(v[0] > 0 and v[1] >= -self.limits[1] and min(v[2:]) >= -self.limits[2]
                    and sum(v[2:]) <= v[0]+self.limits[2] for v in stocks.values()), 'Invalid inventory')
        require(all(max(map(abs, v[2:])) < self.gates['origin_witness_kg']
                    for v in (*stocks.values(), *meters.values())), 'Unexpected recovered feed downstream')
        current = {
            'buffer': balance(add(stocks['buffer'], stocks['toReceiver']), meters['toBuffer'], meters['toReceiver']),
            'receiver': balance(add(stocks['receiver'], stocks['fillA'], stocks['fillB']),
                                meters['toReceiver'], add(active, off))}
        public = row[p+'measuredBufferMass']+row[p+'measuredReceiverMass']
        if not k:
            require(all(abs(x) <= lim for packet in meters.values()
                        for x, lim in zip(packet, self.limits, strict=True)), 'Nonzero initial meter')
            self.doses.idle = active
            self.zero = current
            self.opening = snapshot(stocks, self.head, public, meters)
        else:
            previous, receiver, hose = self.previous
            require(active[0]-previous[0] >= -self.gates['reverse_kg'], 'Reversed head totalizer')
            self.doses.edge(k-1, row[self.cmd], previous, receiver, hose)
            if self.doses.active is None:
                self.doses.idle = add(self.doses.idle, difference(active, previous))
        for zone, total in current.items():
            errors = difference(total, self.zero[zone])
            self.peaks[zone] = tuple(max(old, abs(x)) for old, x in zip(self.peaks[zone], errors, strict=True))
            require(all(abs(x) <= lim for x, lim in zip(errors, self.limits, strict=True)), 'Unclosed '+zone)
        if k == self.charge:
            self.at_charge = snapshot(stocks, self.head, public, meters)
            self.charge_meter = active
            require(abs(self.at_charge['bulk']['mass_kg']-public) <= self.limits[0], 'Charge sensor discrepancy')
        if k == self.charge+1:
            require(row[self.water] == 1, 'Missing second water charge')
        if k > self.charge:
            require(not row[self.cmd] and all(abs(x) <= lim for x, lim in zip(
                difference(active, self.charge_meter), self.limits, strict=True)), 'Unresolved earlier collection')
        self.previous = active, stocks['receiver'], stocks['fill'+self.head]
        self.latest = stocks, public, meters

    def report(self, owner):
        active = self.previous[0]
        prior = self.doses.report(active, self.limits)
        head = owner['heads'][str(self.i)+self.head]
        require(head['openings'] == len(self.doses.slots) and head['kg'] == active[0] and
                head['source_kg'] == list(active[2:]) and not head['on'] and
                owner['lines'][self.i-1]['releases_completed'] == 1 and
                owner['lines'][self.i-1]['charges_started'] == 2, 'Unexpected collection period')
        end, public, meters = self.latest
        return dict(line=self.i, head=self.head, sequence=self.plan['sequence'], second_charge_s=self.charge/10,
                    opening=self.opening, at_second_charge=self.at_charge,
                    through_checkpoint=snapshot(end, self.head, public, meters),
                    peak_abs_balance={n: quantities(v) for n, v in self.peaks.items()}, collections=prior)


def audit():
    owner = OBSERVED/'live05-prefix10.json'
    require(upstream.file_digest(owner) == CHECKPOINT, 'Unknown checkpoint')
    record = json.loads(owner.read_bytes())
    raw = (HERE.parent/'configs/design/recovery_wet_control_v1.json').read_bytes().replace(b'\r\n', b'\n')
    release = (HERE.parent/'sim/materialflow/release_hold.py').read_bytes().replace(b'\r\n', b'\n')
    require(digest(raw) == POLICY and digest(release) == DECLARATION and
            record['registration_sha256'] == REG and record['through_tick'] == END and
            record['verified'] is False and record['admitted'] is False, 'Unknown planning or run basis')
    failures = record['balance']['failures']
    require([f['sample'] for f in failures] == [28787, 28791, 34199], 'Energy history changed')
    ledgers = [Ledger(i, json.loads(raw)) for i in (1, 2)]
    native = record['source_prefixes']['native.csv']
    for k, row in enumerate(raw_rows(parts(), ledgers[0].columns | ledgers[1].columns, native)):
        for obj in ledgers:
            obj.update(k, row)
    return dict(version='wet.changeover_inventory.v1', rows=END+1, through_s=END/10, native=native,
                checkpoint_sha256=CHECKPOINT, policy_sha256=POLICY, release_hold_sha256_lf=DECLARATION,
                reader_sha256_lf=digest(Path(__file__).read_bytes().replace(b'\r\n', b'\n')),
                planning_buffer_plus_receiver_kg=PLANNED, nominal_marker_fraction=MARKER,
                lines=[obj.report(record) for obj in ledgers], prior_failures=failures,
                basis='The two zones start downstream of the toBuffer meter. The buffer zone retains '
                      'the toReceiver line. The receiver zone retains both hoses. The inactive hose '
                      'remains in the balance. The toBuffer line belongs upstream. Settling through '
                      'quiet is included, later idle liquid and B prime are reported separately.',
                scope='Archived prefix before the second release. The 1.75 kg planning allowance concerns '
                      'the later release. Differences at charge are descriptive. Marker-equivalent share '
                      'uses nominal 2 ppm and cannot establish recipe purity or material age. Both origin '
                      'tags identify recovered feed only. No second collection, product, controller, '
                      'energy, dry custody or terminal credit.',
                verified=False, admitted=False, physical_body=False, customer_release=False,
                whole_testbed_qualified=False, formal_rank=None)


if __name__ == '__main__':
    print(json.dumps(audit(), indent=2, allow_nan=False))
