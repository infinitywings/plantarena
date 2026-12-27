"""Verify the seven immutable live05 archives through cooling of both second charges.

This offline reader never loads a model, solver, or controller. It does not
claim that any of the retained material has been released or packaged.
"""
import json
import math
from pathlib import Path
import sys
import hashlib
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audit_charge_inventory as inv
from review_wet_progress import require

OBS = inv.OBSERVED
SEAL = '9fcdff16c497aaefbad6618895d1cec7f992156f82f802bb165fe23dd57f8f64'
ARCHIVE = '0ab48c7a1ae279d8aeda8233e90fa691e6b7d494a24260ffb9548a3d74891feb'
STOCK = 'c94ff9f8913d3944fba986eb46152c614cf3d70639c95db2abcd9ea077a745e8'
RECIPES = '0f329a7c590e1558f02e5e5b4bfc1c1fce263c6eb2aa28db6e5e9054a23d0105'
END = 76000


def read(name, expected):
    path = OBS/name
    require(inv.upstream.file_digest(path) == expected, 'Digest mismatch '+name)
    return json.loads(path.read_bytes())


def frames():
    yield from inv.parts()
    path = OBS/'rows64301-76000.zip'
    require(inv.upstream.file_digest(path) == ARCHIVE, 'Unexpected cooling segment')
    with zipfile.ZipFile(path) as z:
        require(z.namelist() == ['rows64301-76000.csv'] and z.infolist()[0].file_size == 124311357,
                'Wrong cooling extent')
        with z.open(z.namelist()[0]) as f:
            yield from f


def band(values, setpoint, start, end):
    """Count observed 100 ms intervals in [start,end), including gaps explicitly."""
    require(0 <= start < end <= len(values), 'Missing thermal observations')
    good = [t for t in range(start,end) if abs(values[t]-setpoint) <= 1.]
    require(good, 'Temperature never entered hold band')
    return dict(first_s=good[0]/10, last_s=good[-1]/10, exposure_s=len(good)/10,
                interruptions=sum(b-a>1 for a,b in zip(good,good[1:])),
                longest_s=longest(good)/10)


def longest(ticks):
    result = count = 0
    previous = None
    for t in ticks:
        count = count+1 if previous is not None and t==previous+1 else 1
        previous = t
        result = max(result,count)
    return result


def forecast(target, prior, nominal, observed, delivered, previous_marker):
    """Static mixing thought experiment. Excludes pipe retention and dose order."""
    require(all(math.isfinite(v) for v in (target, prior, nominal, observed, delivered, previous_marker))
            and min(nominal,observed,delivered)>0, 'Missing or invalid mass')
    planned = target+(target-prior)*nominal/delivered
    return dict(planned_batch_share=planned,
                predicted_with_planned_mass=(delivered*planned + nominal*prior)/(delivered+nominal),
                predicted_with_charge_mass=(delivered*planned + observed*prior)/(delivered+observed),
                predicted_with_charge_marker=(delivered*planned+observed*previous_marker)/(delivered+observed))


def lane(columns, i, owner, inventory):
    p = f'wet.line[{i}].'
    name, target, previous, batch, temperature, required = (
        ('R2', .6, .3, 18., 333.15, 240.) if i==1 else ('R1', .3, .6, 20., 328.15, 180.))
    raw = columns[f'wet.reactorTemperature[{i}]']
    sensor = columns[f'wet.measuredReactorTemperature[{i}]']
    at = int(inventory['second_charge_s']*10)
    observed = inventory['at_second_charge']['bulk']
    carry = observed['mass_kg']
    require(abs(columns[p+'measuredBufferMass'][at]+columns[p+'measuredReceiverMass'][at]-carry)<1e-6,
            'Different initial inventory')
    estimate = batch + columns[p+'measuredReactorMass'][at] - 1.8 - 1.
    model = forecast(target, previous, 1.75, carry, estimate, observed['marker_equivalent_share'])
    trigger = next(t for t in range(at,END) if sensor[t] >= temperature-1.5)
    acquired = 0.
    cool = None
    for t in range(trigger,END):
        if abs(sensor[t]-temperature) <= 1:
            acquired += .1
        if acquired >= required:
            cool = t
            break
    require(cool is not None and owner['phase']=='cool' and owner['last_transition']['from']=='hold'
            and owner['last_transition']['program_step']==name and owner['last_transition']['time_s']==cool/10
            and owner['releases_completed']==1, 'Unconfirmed cooling transition')
    actual = band(raw,temperature,trigger,cool)
    sensed = band(sensor,temperature,trigger,cool)
    require(actual['exposure_s'] >= required and raw[-1]==owner['reactor_K']
            and min(sensor[cool:])>309.15, 'Hold short or release reached')
    require(all(v == 0 for cmd in ([7,8,25,27] if i==1 else [13,14,26,28])
                for v in columns[f'applied[{cmd}]'][at+1:]), 'Unexpected transfer or fill')
    mass = columns[p+'reactor.mass'][-1]
    marker = columns[p+'reactor.tracerMass'][-1]
    origins = [columns[p+f'reactor.originMass[{j}]'][-1] for j in (1,2)]
    require(min(origins)>1e-6 and sum(origins)<=mass and mass==owner['reactor_kg'], 'Missing reactor tag')
    cold = columns[f'wet.cold.deliveredHeat[{i}]']
    require(cold[-1]<cold[cool] and raw[-1]<raw[cool], 'No cooling duty')
    bulk = [a+b for a,b in zip(columns[p+'measuredBufferMass'][at:],
                                columns[p+'measuredReceiverMass'][at:],strict=True)]
    return dict(line=i, recipe=name, charge_s=at/10, target_share=target, estimated_delivery_kg=estimate,
                static_blend=model, measured_bulk_range_kg=[min(bulk),max(bulk)],
                hold_entry_s=trigger/10, cool_entry_s=cool/10, setpoint_K=temperature,
                required_s=required, sensor=sensed, physical=actual,
                first_in_band_lag_s=round(sensed['first_s']-actual['first_s'], 1),
                cooling_J=cold[-1]-cold[cool], reactor_K=raw[-1], sensor_K=sensor[-1],
                mass_kg=mass, reactor_marker_equivalent=marker/(2e-6*mass),
                reactor_origins_kg=origins, second_release_s=None, second_dose=None)


def evaluate():
    require(inv.digest((HERE.parent/'sim/materialflow/recipe_plc.py').read_bytes().replace(b'\r\n',b'\n'))
            == RECIPES, 'Unexpected recipe declaration')
    owner = read('live05-prefix11.json', SEAL)
    inventory = read('inventory10.json', STOCK)
    require(owner['samples']==END+1 and owner['issues']==['balance'] and owner['admitted'] is False
            and owner['balance']['failures']==inventory['prior_failures'], 'Missing original failures')
    requested = {'time', *(f'applied[{i}]' for i in (7,8,13,14,25,26,27,28))}
    for i in (1,2):
        requested.update(f'wet.{k}[{i}]' for k in ('reactorTemperature','measuredReactorTemperature','cold.deliveredHeat'))
        requested.update(f'wet.line[{i}].{k}' for k in ('measuredBufferMass','measuredReceiverMass',
            'measuredReactorMass','reactor.mass','reactor.tracerMass','reactor.originMass[1]','reactor.originMass[2]'))
    stream = frames()
    header = next(stream)
    require(inv.digest(header)==inv.HEADER,'Wrong wet channels')
    keys = header.decode('ascii').strip().split(',')
    columns = {k:[] for k in sorted(requested)}
    positions = {keys.index(k):values for k,values in columns.items()}
    h = hashlib.sha256(header)
    size = len(header)
    for t,line in enumerate(stream):
        h.update(line)
        size += len(line)
        cells = line.rstrip().split(b',')
        require(len(cells)==618 and line.endswith(b'\r\n'), 'Missing columns')
        for ix,values in positions.items():
            val = float(cells[ix])
            require(math.isfinite(val), 'Invalid measurement')
            values.append(val)
        require(abs(columns['time'][-1]-t/10)<1e-7, 'Wrong time')
        if t==64300:
            require(inventory['native']==dict(bytes=size,sha256=h.hexdigest()), 'First segment changed')
    require(len(columns['time'])==END+1 and owner['source_prefixes']['native.csv']==dict(bytes=size,sha256=h.hexdigest()),
            'Incomplete or changed native input')
    return dict(version='wet.changeover.hold.v1', rows=END+1, checkpoint_sha256=SEAL,
                inventory_sha256=STOCK, native_sha256=h.hexdigest(), recipe_sha256_lf=RECIPES,
                lines=[lane(columns,i,owner['lines'][i-1],inventory['lines'][i-1]) for i in (1,2)],
                failures=owner['balance']['failures'], verified=False, admitted=False, formal_rank=None,
                physical_body=False, customer_release=False, whole_testbed_qualified=False,
                scope='The thermal dwell is reconstructed before release. The static blend assumes an ideal '
                      'mixture with the planning estimate of delivered mass and inventory at charge. '
                      'It confers no physical release, dose, product purity, cleaning or shipment credit.')


if __name__ == '__main__':
    print(json.dumps(evaluate(), allow_nan=False, indent=2))
