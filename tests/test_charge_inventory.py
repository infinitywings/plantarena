"""Carry-over, meter and dose controls for the sealed 6,430 s prefix."""
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'setup'))
import audit_charge_inventory as a

LIMITS = (1e-6, 1e-11, 1e-7, 1e-7)
RECEIVER = (2., 2e-6, 0., 0.)
HOSE = (.035, 0., 0., 0.)


def packet(mass, share=0.):
    return mass, mass*share*2e-6, 0., 0.


class Archive(unittest.TestCase):
    def test_downstream_inventory_excludes_to_buffer_only(self):
        stores = dict(toBuffer=packet(.025,.6), buffer=packet(.5,.3), toReceiver=packet(.025,.3),
                      receiver=packet(1.5,.3), fillA=packet(.035,.3), fillB=packet(.035))
        s = a.snapshot(stores, 'A', 2., dict.fromkeys(a.METERS, a.ZERO))
        self.assertAlmostEqual(s['bulk']['mass_kg'], 2.)
        self.assertAlmostEqual(s['observed_minus_planning_kg'], .25)
        self.assertAlmostEqual(s['downstream_including_both_hoses']['mass_kg'], 2.095)
        self.assertAlmostEqual(s['downstream_excluding_inactive_hose']['mass_kg'], 2.060)
        self.assertAlmostEqual(s['downstream_excluding_inactive_hose']['marker_equivalent_share'], .3)
        self.assertEqual(s['upstream_of_toBuffer_meter']['mass_kg'], .025)
        self.assertEqual(s['inactive_hose'], 'fillB')

    def test_idle_tail_and_prime_stay_separate(self):
        d = a.Collections('B')
        d.edge(10, 1, a.ZERO, RECEIVER, HOSE)
        d.edge(11, 0, packet(.251,.5), RECEIVER, HOSE)
        for k in range(12, 17):
            d.edge(k, 0, packet(.253,.5), RECEIVER, HOSE)
        with self.assertRaisesRegex(ValueError, 'Missing quiet'):
            d.report(packet(.253,.5), LIMITS)
        d.edge(17, 0, packet(.253,.5), RECEIVER, HOSE)
        d.idle = packet(.0001,.5)
        r = d.report(packet(.2531,.5), LIMITS)
        self.assertAlmostEqual(r['intervals'][0]['included_settling']['mass_kg'], .002)
        self.assertAlmostEqual(r['prime']['mass_kg'], .253)
        self.assertEqual(r['prior_pots']['mass_kg'], 0.)
        self.assertIsNone(r['prior_pots']['marker_equivalent_share'])
        self.assertAlmostEqual(r['before_grant_and_after_quiet']['mass_kg'], .0001)
        with self.assertRaisesRegex(ValueError, 'Head attribution'):
            d.report(packet(.2531,.3), LIMITS)
        with self.assertRaisesRegex(ValueError, 'Overlapping'):
            d.edge(659, 1, packet(.2531,.5), RECEIVER, HOSE)

    def test_wrong_grants(self):
        d = a.Collections('A')
        with self.assertRaisesRegex(ValueError, 'Low receiver'):
            d.edge(2, 1, a.ZERO, packet(1.8), HOSE)
        d.edge(2, 1, a.ZERO, RECEIVER, HOSE)
        with self.assertRaisesRegex(ValueError, 'Wrong measured close'):
            d.edge(3, 0, packet(.25), RECEIVER, HOSE)
        with self.assertRaisesRegex(ValueError, 'Wrong measured close'):
            d.edge(3, 1, packet(.997), RECEIVER, HOSE)
        d.edge(3, 0, packet(.997), RECEIVER, HOSE)
        with self.assertRaisesRegex(ValueError, 'Reopened'):
            d.edge(4, 1, packet(1.), RECEIVER, HOSE)

    def test_unmetered_shift_between_stores(self):
        policy = json.loads((ROOT/'configs/design/recovery_wet_control_v1.json').read_bytes())
        for key, message in [('mass', 'Unclosed buffer'), ('tracerMass', 'Unclosed buffer'),
                             ('originMass[1]', 'Unexpected recovered')]:
            with self.subTest(key=key):
                ledger = a.Ledger(1, policy)
                row = dict.fromkeys(ledger.columns, 0.)
                for s in a.STORES:
                    row[ledger.prefix+s+'.mass'] = 1.
                    row[ledger.prefix+s+'.tracerMass'] = 1e-6
                ledger.update(0,row)
                amount = .01 if key == 'mass' else (1e-8 if key == 'tracerMass' else 1.01e-6)
                row[ledger.prefix+'buffer.'+key] += amount
                if key != 'originMass[1]':
                    row[ledger.prefix+'receiver.'+key] -= amount
                with self.assertRaisesRegex(ValueError, message):
                    ledger.update(1,row)

    def test_inactive_hose_keeps_mass_but_cannot_move(self):
        policy = json.loads((ROOT/'configs/design/recovery_wet_control_v1.json').read_bytes())
        ledger = a.Ledger(2, policy)
        row = dict.fromkeys(ledger.columns, 0.)
        for s in a.STORES:
            row[ledger.prefix+s+'.mass'] = 1.
        row[ledger.prefix+'fillA.mass'] = .035
        ledger.update(0, row)
        self.assertEqual(ledger.opening['inactive_hose'], 'fillA')
        row[ledger.prefix+'fillA.drive.position'] = .001
        with self.assertRaisesRegex(ValueError, 'Inactive head'):
            ledger.update(1, row)

    @unittest.skipUnless(os.getenv('PLANTARENA_WET_OBSERVE') == '1', 'Six live05 archives')
    def test_archived_openings_and_planning(self):
        report = a.audit()
        self.assertEqual(report['rows'], 64301)
        self.assertFalse(report['verified'])
        self.assertFalse(report['admitted'])
        self.assertFalse(report['whole_testbed_qualified'])
        self.assertEqual([q['sample'] for q in report['prior_failures']], [28787, 28791, 34199])
        first, second = report['lines']
        for obj, mass, count in [(first, 2.200252586, 18), (second, 1.971141299, 17)]:
            self.assertAlmostEqual(obj['at_second_charge']['public_buffer_and_receiver_kg'], mass)
            self.assertEqual(len(obj['collections']['intervals']), count)
            self.assertLess(obj['peak_abs_balance']['receiver']['mass_kg'], 1e-6)
            self.assertLess(obj['peak_abs_balance']['buffer']['marker_kg'], 1e-11)
            shot = obj['collections']['intervals'][0]
            self.assertEqual(shot['grant_s'], 3902.8)
            self.assertEqual(shot['hose_at_grant']['marker_equivalent_share'], 0.)
            self.assertLess(shot['through_quiet']['marker_equivalent_share'],
                            shot['receiver_at_grant']['marker_equivalent_share'])
        self.assertAlmostEqual(first['collections']['prime']['mass_kg'], 0.)
        self.assertAlmostEqual(second['collections']['prime']['mass_kg'], .258566983)
        self.assertGreater(first['collections']['before_grant_and_after_quiet']['mass_kg'], 1e-6)
        self.assertAlmostEqual(first['collections']['prior_pots']['mass_kg'], 18.072272193)
        self.assertAlmostEqual(second['collections']['prior_pots']['mass_kg'], 16.066348189)


if __name__ == '__main__':
    unittest.main()
