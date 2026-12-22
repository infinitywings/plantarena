"""Mutation controls and original commissioning readback. No hydraulic engine required."""
from __future__ import annotations

from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
import struct
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from sim.profile_demo import gravity_review as review

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT/'outputs/plantarena_gravity_20261222/commission01'
SPEC = dict(layout='trunk', outlets=2, demand_lps='4', capacity_m3=12., split='equal')


class ContractTests(unittest.TestCase):
    def test_equipment_and_contract(self):
        for variant, count in [('direct', 1), ('direct', 2), ('trunk', 2)]:
            graph = review.Layout(dict(SPEC, layout=variant, outlets=count))
            self.assertEqual(graph.n, 3+count+(variant == 'trunk'))
            self.assertEqual(graph.l, graph.n-1)
            self.assertEqual(graph.incidence[0], (graph.index['PUMP_OUT'], graph.index['BUFFER']))
            for link, customer in zip(graph.outlets, graph.customers, strict=True):
                self.assertEqual(graph.incidence[graph.edge[link]],
                                 (graph.index['HEADER' if variant == 'trunk' else 'BUFFER'],
                                  graph.index[customer]))
        self.assertEqual(review.Layout(dict(SPEC, demand_lps='3.750001')).request, Fraction(3750001, 2000000))
        for key, value in [('capacity_m3', 12), ('capacity_m3', 9.9), ('capacity_m3', 16.01),
                           ('capacity_m3', math.nan), ('demand_lps', '3.749999'),
                           ('demand_lps', '5.000001'), ('demand_lps', '4.1234567'),
                           ('demand_lps', 4.), ('demand_lps', '4e0'), ('split', 'weighted'),
                           ('outlets', True), ('outlets', 1), ('outlets', 3), ('layout', 'reserve'),
                           ('join', 'upstream')]:
            with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                review.Layout({**SPEC, key: value})

    def test_hazen_williams_and_tap_pressure(self):
        self.assertAlmostEqual(review.pipe_drop(4., 45, 90, 0), .304438, delta=2e-6)
        self.assertGreater(review.pipe_drop(4., 15, 120, 3), review.pipe_drop(4., 15, 120, 0))
        self.assertGreater(review.pipe_drop(4., 45, 90, 0), 2*review.pipe_drop(2., 45, 90, 0))
        row = ['359', 'CUSTOMER2', '4', str(math.sqrt(2)), str(math.sqrt(2)), '2']
        self.assertEqual(review._direct(row, 359, 'CUSTOMER2', 2., 4., math.sqrt(2))[0], 2)
        for col, error in [(0, '360'), (1, 'CUSTOMER'), (2, 'nan'), (3, '2'), (4, '2'), (5, '0')]:
            bad = row.copy()
            bad[col] = error
            with self.subTest(col=col), self.assertRaises(ValueError):
                review._direct(bad, 359, 'CUSTOMER2', 2., 4., math.sqrt(2))

    def test_fractional_split_inp_and_blocked_bypass(self):
        profile = review.Layout(dict(SPEC, demand_lps='3.750001'))
        template = review.base.TEMPLATE
        text = f"""[TITLE]
[JUNCTIONS]
PUMP_OUT 0 0
HEADER 0 0
CUSTOMER 0 1.8750005
CUSTOMER2 0 1.8750005
[RESERVOIRS]
SOURCE 0
[TANKS]
BUFFER 6 3 0 4 {math.sqrt(12/math.pi)} 0
[PIPES]
FILTER PUMP_OUT BUFFER 15 120 120 3 Open
TRUNK BUFFER HEADER 45 90 120 0 Open
OUTLET HEADER CUSTOMER 12 120 120 0 Open
OUTLET2 HEADER CUSTOMER2 12 120 120 0 Open
{template[template.index('[PUMPS]'):template.index('[CONTROLS]')]}[CONTROLS]
Pump PUMP Closed AT TIME 0.1
Pump PUMP Open AT TIME 0.5
{template[template.index('[RULES]'):template.index('[COORDINATES]')]}[COORDINATES]
SOURCE 0.000000000 0.000000000
PUMP_OUT 0.000000000 0.000000000
BUFFER 0.000000000 0.000000000
HEADER 0.000000000 0.000000000
CUSTOMER 0.000000000 0.000000000
CUSTOMER2 0.000000000 0.000000000
{template[template.index('[VERTICES]'):]}"""
        review.network(text.encode(), profile, True)
        for old, new in [('1.8750005', '1.875'), ('OUTLET2 HEADER', 'OUTLET2 BUFFER'),
                         ('TRUNK BUFFER', 'TRUNK PUMP_OUT'), ('3 Open', '3 CV'),
                         ('0.1\n', '0.2\n'), ('LPS', 'GPM'), ('PDA', 'DDA'),
                         ('[RULES]', 'Pump PUMP Open AT TIME 0.4\n[RULES]')]:
            with self.subTest(change=new), self.assertRaises(ValueError):
                review.network(text.replace(old, new).encode(), profile, True)


ARCHIVE = ROOT/'docs/evidence/plantarena-gravity-20261222/commission01.zip'
ARCHIVE_SHA256 = '8eecdf683bcf809a5010f845860c95b9e2512f57297f297be38532fd9e068954'
HAS_RUN = (PILOT/'trunk2/case/observed.csv').is_file()


def evidence(name):
    if ARCHIVE.is_file():
        with ZipFile(ARCHIVE) as z:
            return z.read(name)
    return (PILOT/name).read_bytes()


def files(layout, arm):
    return {k: evidence(f'{layout}/{arm}/{k}') for k in review.FILES}


@unittest.skipUnless(ARCHIVE.is_file() or HAS_RUN, 'Requires original gravity commissioning records')
class OriginalEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if ARCHIVE.is_file() and sha256(ARCHIVE.read_bytes()).hexdigest() != ARCHIVE_SHA256:
            raise ValueError('Unexpected gravity commissioning archive')
        cls.graph = review.Layout(SPEC)
        cls.native = files('trunk2', 'case')

    def test_six_native_arms_and_physical_prefix(self):
        with patch('subprocess.Popen', side_effect=AssertionError('Offline review only')):
            for key in ('direct1', 'direct2', 'trunk2'):
                spec = json.loads(evidence(key+'/spec.json'))
                prefixes = []
                for arm in ('reference', 'case'):
                    standby = arm == 'case'
                    result = review.readback(spec, files(key, arm), standby)
                    if HAS_RUN:
                        self.assertEqual(result, review.audit_arm(spec, PILOT/key/arm, standby))
                    meta = json.loads(evidence(f'{key}/{arm}.json'))
                    self.assertTrue(result['valid'], result['reasons'])
                    self.assertFalse(result['admitted'])
                    self.assertEqual(result['files'], meta['files'])
                    self.assertEqual(result['backend'], meta['backend'])
                    for name in ('engine_sha256', 'api_version', 'wntr_version'):
                        self.assertEqual(result['expected_'+name], meta[name])
                    m = result['metrics']
                    self.assertEqual(m['direct_peak_lps'], meta['direct_peak_lps'])
                    self.assertEqual(m['endpoints'], 3601)
                    self.assertEqual(m['pumped_seconds'], 2160 if standby else 3600)
                    changes = [[0, True]] + ([[360, False], [1800, True]] if standby else [])
                    self.assertEqual(m['pump_transitions'], changes)
                    self.assertLess(abs(m['global_residual_m3']), 1e-4)
                    self.assertLess(abs(m['tank_residual_m3']), 1e-4)
                    self.assertLess(abs(m['electric_kWh']-m['reconstructed_electric_kWh']), 1e-6)
                    self.assertEqual(m['level_outside'], 0)
                    self.assertEqual(len(result['observations_m3']), 3600)
                    self.assertEqual(result['observations_m3'][0], .75*spec['capacity_m3'])
                    delivered = result['delivery_m3_s']
                    self.assertEqual(list(delivered), meta['customers'])
                    self.assertTrue(all(len(x) == 3600 for x in delivered.values()))
                    if spec['outlets'] == 2:
                        self.assertEqual(delivered['CUSTOMER'], delivered['CUSTOMER2'])
                    if key == 'trunk2':
                        self.assertGreater(m['common_drop_m'][0], .26)
                    else:
                        self.assertEqual(m['common_drop_m'], [0., 0.])
                    prefixes.append(m['pre_standby_sha256'])
                self.assertEqual(prefixes[0], prefixes[1])

    def altered(self, tick, field, value):
        data = bytearray(self.native['hydraulic.bin'])
        struct.pack_into('<f', data, self.graph.offset+tick*self.graph.width.size+4*field, value)
        return {**self.native, 'hydraulic.bin': bytes(data)}

    def test_geometry_and_solver_provenance(self):
        g = self.graph
        pos = 884+32*(g.n+g.l)
        for offset in (8, 52, 884, pos, pos+4*g.l, pos+8*g.l, g.offset-32):
            raw = bytearray(self.native['hydraulic.bin'])
            raw[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                review.decode(bytes(raw), g, True)
        for old, new in [(b'Version 2.3', b'Version 2.2'), (b'PDA', b'DDA'), (b'60.00 min', b'30.00 min')]:
            with self.subTest(setting=old), self.assertRaises(ValueError):
                review.report(self.native['hydraulic.rpt'].replace(old, new), g)
        with self.assertRaises(ValueError):
            review.readback(SPEC, self.native, False)

    def test_direct_csv_clock_and_pressure_binding(self):
        lines = self.native['observed.csv'].splitlines(keepends=True)
        for value in (b'', lines[1], lines[2].rsplit(b',', 1)[0]+b',1\n', lines[2].replace(b',2.0,', b',4.0,')):
            raw = b''.join([*lines[:2], value, *lines[3:]])
            with self.subTest(value=value), self.assertRaises(ValueError):
                review.readback(SPEC, {**self.native, 'observed.csv': raw}, True)
        with self.assertRaises(ValueError):
            review.readback(SPEC, self.altered(3600, 3, 0.), True)

    def test_physical_vetoes_including_terminal_guard(self):
        n, l = self.graph.n, self.graph.l
        q = 4*n
        for t, field, value, reason in [
                (3600, 3*n-1, 3.91, 'BUFFER_LEVEL'), (1800, 3*n-1, .14, 'BUFFER_LEVEL'),
                (360, q, -.0002, 'BACKFLOW'), (550, q+1, 1., 'HEADER_BALANCE'),
                (550, q+2, 1., 'CUSTOMER_SYMMETRY'), (550, q+l, 1., 'VELOCITY'),
                (550, q+2*l+1, 20., 'HEAD_BALANCE'), (360, q+5*l-1, 3., 'PUMP_SCHEDULE'),
                (1800, n, 9., 'PUMP_HEAD_CURVE'), (1800, n+1, 6., 'PIPE_LOSS_LAW')]:
            with self.subTest(tick=t, reason=reason):
                result = review.readback(SPEC, self.altered(t, field, value), True)
                self.assertEqual(result['status'], 'withheld')
                self.assertIn(reason, result['reasons'])
                if reason == 'BUFFER_LEVEL':
                    self.assertEqual(result['metrics']['first_level_outside_s'], t)

    def test_aligned_but_numerically_inconsistent_delivery_is_retained(self):
        lines = self.native['observed.csv'].splitlines(keepends=True)
        row = lines[1].split(b',')
        row[3] = b'1.9995'
        lines[1] = b','.join(row)
        altered = self.altered(0, 2, 1.9995)
        altered['observed.csv'] = b''.join(lines)
        result = review.readback(SPEC, altered, True)
        self.assertFalse(result['valid'])
        self.assertIn('DIRECT_DEMAND_RESIDUAL', result['reasons'])
        check = result['metrics']['customers']['CUSTOMER']['direct_check']
        self.assertEqual(check['first_outside'], 0)
        self.assertEqual(check['scored_outside'], 0)
        self.assertEqual(len(result['observations_m3']), 3600)


if __name__ == '__main__':
    unittest.main()
