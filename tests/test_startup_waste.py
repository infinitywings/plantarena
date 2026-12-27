"""Portable component checks. No simulation runtime or external controller needed.

Run python -I -S -B tests/test_startup_waste.py
Append --report NEW.json to save the bounded offline experiment after a passing run.
"""
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
from sim.materialflow import startup_waste as plant

EVIDENCE = Path('docs/evidence/plantarena-diagnostic-20261221/live02')
PINS = {
    'frames.jsonl': 'a126eec6861158c78df1611f2025239eac8e99ba68831e0980434b7f6fdca866',
    'receipts.jsonl': '7b32c5fc9b228026df214083c60e1e2baeed62376fbd4fc1efaaac830fd7f39d',
}
PAYLOAD = (.2557421358990462, 2.600718896763944e-7, 35555.77379207185)
START = 29558
ZERO = (0., 0., 0.)
FULL = (.450, .0000045, 45000.)
EXCHANGE = dict(parked=True, drain=False, receiver_id='WASTE-B-002', recipient_id='sealed-storage')
LIMITS = (1e-12, 1e-17, 1e-7)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def predecessor():
    """Bind the final cup to measured wet packets and their right-edge mirror."""
    def read(name):
        raw = gzip.decompress((ROOT/EVIDENCE/(name+'.gz')).read_bytes())
        check(sha(raw) == PINS[name], 'Changed live trace')
        return [json.loads(x) for x in raw.splitlines()]
    frames, receipts = read('frames.jsonl'), read('receipts.jsonl')
    check((len(frames), len(receipts)) == (2881, 240), 'Missing endpoints')
    values = ZERO
    count = 0
    for i, row in enumerate(receipts):
        left, right = frames[i*12], frames[(i+1)*12]
        check(row['tick'] == 29318+i and row['frame'] == left['frame'] == i*12
              and right['frame'] == (i+1)*12, 'Off-grid predecessor')
        if row['phase'] in ('prime', 'settle'):
            check(row['present'] and row['nozzle_up'] and not row['high']
                  and right['transfer']['tick'] == row['tick']
                  and right['transfer']['delta'] == row['delta'], 'Unwitnessed wet packet')
            count += 1
            values = tuple(x+y for x, y in zip(values, row['delta'], strict=True))
        else:
            check(right['transfer'] is None, 'Unexpected wet packet')
        check(tuple(right['contents']) == values and 0 <= values[0] <= .350, 'Cup stock')
    last = frames[-1]
    check(values == PAYLOAD and count == 150 and abs(last['mass_kg']-(.120+values[0])) < 2e-6
          and last['time_s'] == 24 and plant.parked(last['p'], last['v'])
          and receipts[-1]['tick']+1 == START, 'Incorrect handoff')
    return values


def trial(case, content, subdivisions):
    """Use explicit fixtures, including requests held on against mechanical interlocks."""
    initial = {'full_then_exchange': FULL, 'partial_then_exchange': (.449, 1e-6, 40000.)}.get(case, ZERO)
    w = plant.WasteBoundary(content, START, receiver=initial, substeps=subdivisions)
    horizon = 180
    records, blocked = [], {}
    withdrawn, delivered = [], []
    external = ZERO
    for n in range(horizon):
        t = START+n
        dock = not (case == 'dock_loss' and 16 <= n < 31)
        failed = case == 'failed_then_repaired' and 20 <= n < 40
        if case in ('full_then_exchange', 'partial_then_exchange') and n == 60:
            event = w.exchange(t, **EXCHANGE)
            external = tuple(event['stock'])
            records.append(event)
        drain = not (case in ('full_then_exchange', 'partial_then_exchange') and 10 <= n < 60)
        row = w.step(t, drain, parked=dock, pump_failed=failed)
        records.append(row)
        check(row['tick'] == t and row['end_tick'] == t+1 and w.tick == t+1, 'Clock drift')
        if row['blocked']:
            blocked[row['blocked']] = blocked.get(row['blocked'], 0)+1
        if row['blocked'] or not drain:
            check(tuple(row['delta']) == tuple(row['received']) == ZERO, 'Blocked transfer')
        if row['delta'][0] > 0:
            withdrawn.append(t)
        if row['received'][0] > 0:
            delivered.append(t)
        for i, tol in enumerate(LIMITS):
            total = math.fsum((row['cup'][i], row['line'][i], row['receiver'][i], external[i]))
            check(abs(total-content[i]-initial[i]) < tol, 'Balance')
        check(0 <= row['flow_kg_s'] <= .025000000001 and
              0 <= row['outlet_flow_kg_s'] <= .025000000001 and
              0 <= row['receiver'][0] <= .45 and 0 <= row['line'][0] <= .01, 'Meter limits')
    check(len(withdrawn) == 95 and w.cup[0] == .02 and w.line[0] == .01, 'Terminal inventory')
    for stock in (w.cup, w.line):
        for i in (1, 2):
            check(abs(stock[i]-content[i]*stock[0]/content[0]) < LIMITS[i], 'Composition')
    return dict(first_draw_tick=withdrawn[0], last_draw_end_tick=withdrawn[-1]+1,
                first_outlet_end_tick=delivered[0]+1, blocked=blocked,
                receipts_sha256=sha(json.dumps(records, separators=(',', ':'), allow_nan=False).encode()),
                final=w.summary())


def experiment():
    content = predecessor()
    cases = {}
    for name in ('normal', 'dock_loss', 'failed_then_repaired', 'full_then_exchange', 'partial_then_exchange'):
        a, b = (trial(name, content, steps) for steps in (1, 10))
        check(a['receipts_sha256'] == b['receipts_sha256'], 'Substep mismatch')
        cases[name] = dict(a, ten_substeps_receipts_sha256=b['receipts_sha256'])
    return dict(scope='Offline continuation of one recorded parked endpoint. Later poses and faults are fixtures. '
                      'No new PhysX, OpenModelica, hardware, PLC, CIP, assay or customer-release validation.',
                source=EVIDENCE.as_posix(), decompressed_sha256=PINS,
                source_sha256={str(p.relative_to(ROOT).as_posix()): sha(p.read_bytes()) for p in
                               [Path(__file__).resolve(), Path(plant.__file__).resolve()]},
                start_tick=START, tick_s=.1, intervals=180, substeps=[1, 10], incoming=list(content),
                design=plant.__doc__, absolute_balance_limits=LIMITS, whole_testbed_qualified=False,
                scenarios='Drain held on even when blocked. Dock absent [16,31), failed pump [20,40), '
                          'or separate 450 g and 449 g initial receivers. In both exchange cases '
                          'the pump command is off [10,60) and custody changes at offset 60. '
                          'Offsets count local 100 ms scans. Receipts include the exchange event.',
                cases=cases)


class WasteTests(unittest.TestCase):
    def test_recorded_parked_handoff(self):
        self.assertEqual(predecessor(), PAYLOAD)

    def test_physical_bounds(self):
        for x in [(-1., 0., 0.), (.350001, 0., 0.), (.2, .3, 1.), (0., 0., 1.),
                  (.2, 0., -1.), (.2, True, 1.), (math.nan, 0., 0.), (0., 0.), (.2, 0., math.inf)]:
            with self.subTest(stock=x), self.assertRaises(ValueError):
                plant.WasteBoundary(x, 0)
        with self.assertRaises(ValueError):
            plant.WasteBoundary(PAYLOAD, START, receiver=(.501, 0., 0.))
        for x in (0, True, 1.5, 121):
            with self.subTest(substeps=x), self.assertRaises(ValueError):
                plant.WasteBoundary(PAYLOAD, START, substeps=x)

    def test_subdivision_and_heel_boundaries(self):
        for kg, n in [(0., 0), (.015, 0), (.02, 0), (.0225, 1), (.03, 4), (.25, 92), (.35, 132)]:
            for count in (1, 10, 120):
                with self.subTest(kg=kg, count=count):
                    w = plant.WasteBoundary((kg, kg, kg*1e5), 0, substeps=count)
                    for i in range(n+2):
                        w.step(i, True, parked=True)
                    self.assertEqual(w.summary()['flow_ticks'], n)
                    self.assertEqual(w.cup[0], min(kg, .020))
                    self.assertEqual(w.switches(parked=True)['low'], True)
                    self.assertAlmostEqual(w.receiver[0], max(0., kg-.03))

    def test_pose_switch(self):
        self.assertTrue(plant.parked([3.15, -1.02, .92], [.005, 0, 0]))
        self.assertFalse(plant.parked([3.15, -.75, .92], ZERO))
        self.assertFalse(plant.parked([3.15, -1.02, .92], [.005, .001, 0]))
        self.assertFalse(plant.parked([3.15, -1.023, .92], ZERO))
        with self.assertRaises(ValueError):
            plant.parked(plant.PARK_M, [math.nan, 0., 0.])

    def test_image_is_boolean_only_and_blind_to_content(self):
        x = plant.WasteBoundary(PAYLOAD, START)
        y = plant.WasteBoundary((.12, .0009, 1.), START)
        expected = dict(parked=True, high=False, low=False, available=True, fault=False)
        self.assertEqual(x.switches(parked=True), expected)
        self.assertEqual(x.switches(parked=True), y.switches(parked=True))
        self.assertTrue(all(type(v) is bool for v in x.switches(parked=True).values()))

    def test_no_advance_on_invalid_edges(self):
        w = plant.WasteBoundary(PAYLOAD, 1)
        for step in [(True, True, True, False), (1, 1, True, False), (1, True, 1, False),
                     (1, True, True, 0), (2, True, True, False), (0, True, True, False)]:
            with self.subTest(step=step), self.assertRaises(ValueError):
                w.step(step[0], step[1], parked=step[2], pump_failed=step[3])
            self.assertEqual((w.tick, w.cup), (1, PAYLOAD))
        w.step(1, True, parked=True)
        with self.assertRaises(ValueError):
            w.step(1, True, parked=True)

    def test_dry_line_then_fractional_stroke(self):
        w = plant.WasteBoundary(PAYLOAD, START)
        rows = [w.step(START+i, True, parked=True) for i in range(96)]
        self.assertEqual([r['outlet_flow_kg_s'] for r in rows[:4]], [0.]*4)
        self.assertAlmostEqual(rows[4]['outlet_flow_kg_s'], .025)
        self.assertAlmostEqual(rows[94]['delta'][0], .0007421358990462)
        self.assertEqual(rows[95]['blocked'], 'cup_low')
        self.assertEqual(rows[95]['end_tick'], START+96)
        self.assertAlmostEqual(w.receiver[0], .2257421358990462)
        self.assertAlmostEqual(sum(r['delta'][0] for r in rows), PAYLOAD[0]-.02)
        self.assertAlmostEqual(sum(r['received'][0] for r in rows), PAYLOAD[0]-.03)

    def test_stuck_command_and_explicit_repair(self):
        w = plant.WasteBoundary(PAYLOAD, 0)
        w.step(0, True, parked=True)
        before = w.cup, w.line, w.receiver
        for dock, failed, reason in [(False, False, 'unparked'), (True, True, 'pump_failed')]:
            row = w.step(w.tick, True, parked=dock, pump_failed=failed)
            self.assertEqual(row['blocked'], reason)
            self.assertEqual(row['flow_kg_s'], 0.)
            self.assertEqual(before, (w.cup, w.line, w.receiver))
        self.assertGreater(w.step(w.tick, True, parked=True)['flow_kg_s'], 0.)

    def test_receiver_mid_stroke_and_isolated_exchange(self):
        w = plant.WasteBoundary(PAYLOAD, 0, receiver=(.449, .0000001, 1000.))
        for i in range(5):
            row = w.step(i, True, parked=True)
        self.assertAlmostEqual(row['delta'][0], .001)
        self.assertEqual(w.receiver[0], .45)
        self.assertEqual(w.step(5, True, parked=True)['blocked'], 'receiver_high')
        for i in range(49):
            w.step(w.tick, False, parked=True)
        with self.assertRaises(ValueError):
            w.exchange(w.tick, **EXCHANGE)
        w.step(w.tick, False, parked=False)
        w.step(w.tick, False, parked=True)
        with self.assertRaises(ValueError):
            w.exchange(w.tick, **EXCHANGE)
        for i in range(49):
            w.step(w.tick, False, parked=True)
        for opts in [dict(drain=True), dict(parked=False), dict(receiver_id=w.receiver_id),
                     dict(recipient_id=''), dict(recipient_id=EXCHANGE['receiver_id'])]:
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                w.exchange(w.tick, **(EXCHANGE | opts))
        old, vessel, line, cup = w.receiver, w.receiver_id, w.line, w.cup
        receipt = w.exchange(w.tick, **EXCHANGE)
        self.assertEqual(receipt['sealed_receiver_id'], vessel)
        self.assertEqual(receipt['recipient_id'], 'sealed-storage')
        self.assertEqual((w.receiver, w.line, w.cup), (ZERO, line, cup))
        receipt['stock'][0] = 0.
        self.assertEqual(w.summary()['exchanges'][0]['stock'], list(old))
        self.assertEqual(w.summary()['exported'], list(old))
        with self.assertRaises(ValueError):
            w.exchange(w.tick, **EXCHANGE)
        self.assertGreater(w.step(w.tick, True, parked=True)['received'][0], 0.)

    def test_full_receiver_blocks_priming(self):
        for mass in (.45, .50):
            w = plant.WasteBoundary(PAYLOAD, 0, receiver=(mass, .1, 1000.))
            for t in range(80):
                row = w.step(t, True, parked=True)
                self.assertFalse(row['switches']['available'])
                self.assertEqual(row['blocked'], 'receiver_high')
            self.assertEqual((w.cup, w.line, w.receiver), (PAYLOAD, ZERO, (mass, .1, 1000.)))

    def test_matched_offline_fixtures(self):
        data = experiment()['cases']
        for key, offset in [('normal', 95), ('dock_loss', 110), ('failed_then_repaired', 115),
                            ('full_then_exchange', 155), ('partial_then_exchange', 150)]:
            self.assertEqual(data[key]['last_draw_end_tick'], START+offset)
        self.assertEqual(data['full_then_exchange']['final']['exported'], list(FULL))
        self.assertEqual(data['full_then_exchange']['blocked']['receiver_high'], 10)
        self.assertEqual(data['partial_then_exchange']['blocked']['receiver_high'], 5)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--report'] and len(sys.argv) == 3:
        target = Path(sys.argv[2]).resolve()
        check(not target.exists() and not target.is_relative_to((ROOT/EVIDENCE).resolve()), 'Fresh report required')
        result = unittest.main(argv=[sys.argv[0]], exit=False).result
        if not result.wasSuccessful():
            raise SystemExit(1)
        report = dict(experiment(), tests_passed=result.testsRun)
        with target.open('x', encoding='utf8', newline='\n') as f:
            json.dump(report, f, indent=2, allow_nan=False)
            f.write('\n')
    else:
        unittest.main()
