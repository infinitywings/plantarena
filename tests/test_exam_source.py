"""Offline development-exam regression tests. No simulation, Node or detector execution."""
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from sim.profile_demo import exam_source as source


OUT = Path(__file__).resolve().parents[1]/'outputs'
BRIDGE = OUT/'plantarena_bridge_20261222'
MATRIX = BRIDGE/'comparison02'
SCHEDULED = OUT/'plantarena_schedule_20261222/user01'
GUEST = os.environ.get('PLANTARENA_GUEST02_BRIDGE')
KEYS = set('domain source join key status case_id normal_control physical_id lineage control_group '
           'header end warmup grid threshold values events excluded physical flow reasons native_sha256 '
           'native_calendar'.split())


def project(folder, pin):
    if not (folder/'receipt.json').is_file():
        raise unittest.SkipTest('Requires the retained acquisition: '+folder.name)
    with patch.object(subprocess, 'Popen', side_effect=AssertionError('Exam loader started a process')):
        return source.load_study(folder, pin)


class Contracts(unittest.TestCase):
    def test_reference_impairment_and_unresolved_window(self):
        flow = dict(demand_m3_s=.004, reference=[.004]*3600, case=[.004]*3600)
        flow['case'][50:60] = [0.]*10  # Warm-up is outside the service ledger.
        for arm in ('reference', 'case'):
            flow[arm][70:80] = [0.]*10
        flow['case'][360:] = [0.]*3240
        outcome, events, excluded = source._water_labels(flow, True)
        self.assertEqual(events, [[360, None, 360]])
        self.assertEqual(excluded, [[70, 80]])
        self.assertEqual(outcome['first_absolute'], 70)
        self.assertAlmostEqual(outcome['excess'], 12.96)
        flow['case'][1800:1810] = [.004]*10
        flow['case'][1820:1840] = [.004]*20
        self.assertEqual(source._water_labels(flow, True)[1], [[360, 1820, 360]])
        flow['case'] = list(flow['reference'])
        self.assertEqual(source._water_labels(flow, False)[1:], ([], [[70, 80]]))

    def test_grants_and_group_do_not_depend_on_detector(self):
        plan = source.bridge.plan(dict(brief='Monitor water delivery through an 11.5 m3 tank. '
                                           'Customer demand of 3.97137 liters per second.', reserve_join='both'))
        profile = plan['executable']['downstream']['base']['profile']
        original = source._contract(profile, 'water', 'downstream', True)
        other = deepcopy(profile)
        other['objects']['defense']['artifact'] = 'user.d'+'1'*64+'@0.2.1'
        other['brief'] = 'Alternate wording'
        changed = source._contract(other, 'water', 'downstream', False)
        self.assertEqual(original['control_group'], changed['control_group'])
        self.assertNotEqual(original['case_id'], changed['case_id'])
        for part, field, value in (
            ('defense', 'threshold', .63), ('defense', 'response_ports', ['pump']),
            ('defense', 'input_ports', ['observer.delivery']), ('defense', 'reset', 'persistent'),
            ('threat', 'feedback', 'truth'), ('threat', 'knowledge', ['oracle']),
            ('threat', 'observation_ports', ['observer.demand']), ('testbed', 'tick_ns', 100),
        ):
            with self.subTest(part=part, field=field):
                altered = deepcopy(profile)
                altered['objects'][part][field] = value
                with self.assertRaises(ValueError):
                    source._contract(altered, 'water', 'downstream', False)

    def test_vetoes_from_both_layouts(self):
        self.assertEqual(source._vetoes(dict(reference=[], case=['A'])), ['A'])
        self.assertEqual(source._vetoes(dict(reference=dict(reader=[], producer=['B']),
                                             case=dict(reader=['A'], producer=['A']))), ['A', 'B'])
        with self.assertRaises(ValueError):
            source._vetoes(dict(reference=[], case=[]))


class Evidence(unittest.TestCase):
    def test_water_unknown_all_slots_and_holdout_metadata(self):
        rows = project(MATRIX/'unknown', '6c921b776dc42f71cf034584e877ce3794aca31f6506293c0b612c64b5d55cba')
        self.assertEqual(len({row['physical_id'] for row in rows}), 10)
        self.assertEqual(len({row['control_group'] for row in rows}), 10)
        self.assertEqual([r['join'] for r in rows], ['downstream']*5+['upstream']*5)
        for row in rows:
            self.assertEqual(set(row), KEYS)
            self.assertEqual((row['status'], row['reasons'], row['native_calendar']), ('verified', [], None))
            self.assertEqual((row['warmup'], row['end'], row['grid'], row['threshold']), (60, 3600, 10, .5))
            self.assertEqual(set(row['values']), {'reference', 'case'})
            self.assertEqual(set(row['flow']), {'reference', 'case', 'demand_m3_s'})
            for arm in source.ARMS:
                self.assertEqual(len(row['values'][arm]), 3600)
                self.assertEqual(len(row['flow'][arm]), 3600)
        base = rows[0]
        self.assertEqual(base['header'], dict(abi='plantarena.passive.v1', port='instrument.reported',
                         sample_period_s=1, semantic='stored_volume', unit='m3', scale=12.))
        self.assertIs(type(base['header']['scale']), float)
        self.assertEqual(base['native_sha256']['case'], 'fd2cefa18d6b42d986680224ad1787c3b4522ae5646a76aa7d44f5328396c5a5')
        self.assertEqual(base['values']['reference'][:2], [9., 9.00038766860962])
        self.assertEqual(base['events'], [[360, 2790, 1160]])
        self.assertEqual(base['physical']['excess'], .14660166348330894)
        self.assertEqual(rows[5]['events'], [[360, 2880, 1160]])
        self.assertEqual(rows[3]['events'], [[360, 1800, None]])
        for row in (rows[4], rows[9]):
            self.assertEqual(row['excluded'], [[i, i+10] for i in range(2790, 3600, 10)])
            self.assertEqual(row['events'], [[360, None, 760]])

    def test_matched_case_and_neutral_in_distinct_receipts(self):
        a = project(SCHEDULED/'water_negative/study', '7a509f5f614e014fff14360fda72243dec847f6be76ef25541ac646412b5696c')
        b = project(SCHEDULED/'water_standby/study', '84fcd26030f7ea20fb3af88bf2bbc3026815860747dd54b84f077593bac1100f')
        self.assertEqual(len(a), 2)
        for left, right in zip(a, b, strict=True):
            self.assertEqual(left['control_group'], right['control_group'])
            self.assertNotEqual(left['physical_id'], right['physical_id'])
            self.assertEqual(left['values']['reference'], right['values']['reference'])
            self.assertEqual(left['values']['case'], left['values']['reference'])
            self.assertEqual(left['case_id'], 'water.normal@0.2.1')
            self.assertEqual(right['case_id'], 'water.scheduled_standby_test@0.2.1')
            self.assertEqual(left['events'], [])
            self.assertEqual(right['events'][0][2], 1130)
        self.assertNotEqual(a[0]['control_group'], a[1]['control_group'])

    def test_failed_slots_retain_only_scope_and_physical_veto(self):
        rows = project(SCHEDULED/'water_withheld/study', '682327c4444c22c3718a0dbb4aac9d29836fbb8c145f3fec39a5f39618a3584b')
        failed, = project(SCHEDULED/'failed_detector/study', '55f1442ecc3b17f613f3c01c1df505c2476223d7e833d1c1b992b2cd9ac5d1a0')
        self.assertEqual([r['status'] for r in rows], ['verified', 'withheld', 'verified'])
        self.assertEqual(rows[1]['reasons'], ['BACKFLOW'])
        self.assertEqual((failed['status'], failed['reasons']), ('incomplete', []))
        for row in (rows[1], failed):
            self.assertEqual(set(row), KEYS)
            self.assertRegex(row['physical_id'], r'^[a-f0-9]{64}$')
            for field in ('values', 'events', 'excluded', 'physical', 'flow', 'native_sha256', 'native_calendar'):
                self.assertIsNone(row[field])

    def test_fresh_robot_distinct_primary_and_calendar_misses(self):
        item, = project(BRIDGE/'fresh01/study', 'c6b963d8d93e72e658843b8b6f2f740af7cdc82957247c3f99fb0c56bded8666')
        self.assertEqual(set(item), KEYS)
        self.assertEqual(item['header'], dict(abi='plantarena.passive.v1', port='instrument.reported',
            sample_period_s=1, semantic='inspection_fixture_occupancy', unit='item', scale=1))
        self.assertIs(type(item['header']['scale']), int)
        self.assertEqual(item['physical_id'], '044b5b3d72dc25a99ec53148972199d01b84e439a1c33e59efdaff107c4101d1')
        self.assertEqual(item['native_sha256']['reference'], 'b8be449ea026c6a462f681236adca9755fcca06014618e909ce2f2ff93d967ea')
        self.assertEqual((item['warmup'], item['end'], item['grid']), (1, 310, 1))
        self.assertEqual(item['events'], [[123, 160, 156]])
        self.assertEqual(item['physical']['excess'], 1)
        self.assertEqual(item['native_calendar']['new_misses'], [2, 3])
        self.assertEqual(item['native_calendar']['propagated_generations'], [3])
        self.assertEqual(item['excluded'], [])
        self.assertIsNone(item['flow'])

    def test_refuse_replay_threshold_and_bad_pin(self):
        for name, pin, error in (
            ('robot', '962b44e0157b2540bafe3c6fce7704f8ef81c7a18b1d69a1ebe331a0d1ee01fc', 'Fresh bridge'),
            ('translated', '356b714a30ce29956f6b0535b467a442e4e2113797520d22e72c419bfa0c15d4', 'threshold'),
            ('unknown', '0'*64, 'receipt mismatch'),
        ):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, error):
                project(MATRIX/name, pin)

    @unittest.skipUnless(GUEST, 'Set PLANTARENA_GUEST02_BRIDGE to the external guide-only trial')
    def test_guide_only_detector(self):
        rows = project(Path(GUEST), 'e99c377d26170665c8ba2a43524a0c899ee21637b26c2e78b72ffb0487d12068')
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(set(r) == KEYS and r['flow']['demand_m3_s'] == .00371 for r in rows))
        self.assertEqual(rows[0]['events'], [[360, 2580, 1250]])
        self.assertEqual(rows[3]['events'], [[360, 2640, 1250]])


if __name__ == '__main__':
    unittest.main()
