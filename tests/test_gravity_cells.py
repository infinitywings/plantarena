"""Offline-only tests for the elevated service projection. No archive extraction."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from sim.profile_demo import gravity_cells as cells
from sim.profile_demo.study_fairness import decode

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT/'outputs/plantarena_gravity_20261222/restored01'
ARCHIVE = ROOT/'docs/evidence/plantarena-gravity-20261222/elevated01.zip'
PLAN = '6f6ed33c223ce075b331f09582196fc6ee837e55e1cf22aec741a0aa70748356'
SEAL = '13c47fbc98d49dd926b16c8be18087867d4946dda8fd5fd51871210ea2c59aa9'
ZIP_PIN = 'fad4f019661e4e3a9b1cdf5bb0b705f58e4b654a371af4be714bff2702b1551f'
RESULT = 'fb8e295d057c6d23eba6e06777901d90cc87552a1dbd0f6dc6f462d0a5d4e3c8'
KEYS = set('key domain status reasons case_id join control_group lineage physical_id native_sha256 '
           'header end warmup grid threshold values events excluded physical'.split())


class NegativeControls(unittest.TestCase):
    def test_cannot_use_a_file_as_a_pin(self):
        for value in ('receipt.json', '', 'z'*64, 'a'*63, 'b'*65, None, []):
            with self.subTest(value=value), self.assertRaises(ValueError):
                cells._pin(value)
        self.assertEqual(cells._pin(PLAN.upper()), PLAN)

    def test_reachable_and_essential(self):
        paths = [('pump', 'tank'), ('tank', 'a'), ('tank', 'b')]
        cells._through(paths, 'pump', 'tank', ['a', 'b'])
        for bad in (paths[:-1], paths+[('pump', 'a')], paths+[('pump', 'x'), ('x', 'b')]):
            with self.assertRaises(ValueError):
                cells._through(bad, 'pump', 'tank', ['a', 'b'])

    def test_withheld_is_preserved_but_never_exposed(self):
        arms = {r: dict(files={'hydraulic.bin': str(i)*64}, reasons=['BUFFER_LEVEL'] if i else [])
                for i, r in enumerate(cells.ROLES)}
        row = dict(id='case_001', spec={}, reasons=['case:BUFFER_LEVEL'], status='withheld',
                   public_group=None, monitors={}, series=[], by_customer={},
                   **{k: None for k in cells.OUTCOME})
        with patch.object(cells.gravity_service, 'outcome', side_effect=AssertionError('Withheld service')):
            data = cells._project({}, {}, 'case_001', arms, row)
            self.assertEqual(data['reasons'], row['reasons'])
            for key in ('values', 'events', 'excluded', 'physical'):
                self.assertIsNone(data[key])
            for edit in [dict(status='failed'), dict(status='verified'), dict(reasons=[]),
                         dict(monitors={'rolling': {}}), dict(onset_s=800)]:
                with self.subTest(edit=edit), self.assertRaises(ValueError):
                    cells._project({}, {}, 'case_001', arms, dict(row, **edit))


@unittest.skipUnless(ARCHIVE.is_file() or (FOLDER/'plan.json').exists(), 'Requires elevated capture')
class RecordedContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if ARCHIVE.is_file():
            if cells.digest(ARCHIVE) != ZIP_PIN:
                raise ValueError('Changed elevated archive')
            with ZipFile(ARCHIVE) as z:
                cls.plan = decode(z.read('plan.json'))
        else:
            if cells.digest(FOLDER/'plan.json') != PLAN:
                raise ValueError('Changed plan')
            cls.plan = cells.read(FOLDER/'plan.json')

    def test_controls_are_physical_and_layout_specific(self):
        panel = deepcopy(self.plan['panels'][1])
        single = self.plan['panels'][0]
        direct, trunk = panel['cells']
        a = cells._view(direct, panel)
        b = cells._view(trunk, panel)
        c = cells._view(single['cells'][0], single)
        self.assertEqual(len({v['control_group'] for v in (a, b, c)}), 3)
        self.assertEqual([v['join'] for v in (a, b, c)], ['direct', 'trunk', 'direct'])
        self.assertEqual(a['header'], b['header'])
        changed = deepcopy(direct)
        changed['spec']['demand_lps'] = '4.0000'
        panel['request']['brief'] = changed['profile']['brief'] = 'Different text, same control'
        tag = cells.identity([cells.PANEL, changed['spec'], changed['graph'], panel['parsed']['origins']])[:24]
        profile = changed['profile']
        profile['id'] = f'water.gravity.h{tag}@0.1.0'
        for name, obj in profile['objects'].items():
            profile['uses'][name] = obj['id'] = f'water.gravity_{name}.h{tag}@0.1.0'
        for name in ('threat', 'scenario'):
            profile['objects'][name]['testbed'] = profile['uses']['testbed']
        self.assertEqual(a, cells._view(changed, panel))

    def test_reject_controller_knowledge_leak_and_bypass(self):
        panel = self.plan['panels'][1]
        for edit in ('asset', 'actor', 'controller', 'pump', 'control_port', 'grant', 'history',
                     'feedback', 'clock', 'extra_port', 'response', 'witness', 'sensor', 'tap', 'bypass',
                     'judge', 'manifest', 'schedule', 'role', 'meter'):
            item = deepcopy(panel['cells'][1])
            graph = item['graph']
            obj = item['profile']['objects']
            bed = obj['testbed']
            ports = {x['id']: x for x in bed['ports']}
            components = {x['id']: x for x in bed['components']}
            if edit == 'asset':
                obj['threat']['assets'].append('drive')
            elif edit == 'actor':
                obj['threat']['actor'] = 'controller'
            elif edit == 'controller':
                components['control']['model'] = 'unregistered'
            elif edit == 'pump':
                components['drive']['parameters']['override'] = True
            elif edit == 'control_port':
                ports['control.requested']['classification'] = 'released'
            elif edit == 'grant':
                obj['threat']['knowledge'].append('observer.demand')
            elif edit == 'history':
                obj['threat']['history_ticks'] = 200
            elif edit == 'feedback':
                obj['threat']['feedback'] = 'score'
            elif edit == 'clock':
                bed['clocks'][1]['phase_ticks'] = 1
            elif edit == 'extra_port':
                obj['defense']['input_ports'].append('receiver.state')
            elif edit == 'response':
                obj['defense']['response_ports'] = ['drive.enable']
            elif edit == 'witness':
                ports['observer.demand2']['classification'] = 'released'
            elif edit == 'sensor':
                ports['instrument.reported']['unit'] = 'L'
            elif edit == 'tap':
                components['customer2']['parameters']['demand']['value'] *= 2
            elif edit == 'bypass':
                graph['links'][-1]['from'] = 'PUMP_OUT'
            elif edit == 'judge':
                graph['judge']['delivered'] = 'base_demand'
            elif edit == 'manifest':
                obj['manifest']['subsystems'][1]['components'].remove('control')
            elif edit == 'schedule':
                graph['control']['case_off_s'][1] -= 1
            elif edit == 'role':
                obj['protocol']['inputs'][1]['role'] = 'demand'
            else:
                bed['edges'][-1]['from'] = 'customer.delivery'
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                cells._view(item, panel)

    def assert_cells(self, out):
        self.assertEqual(len(out), 24)
        self.assertEqual([row['key'] for row in out], [f'case_{k:03d}' for k in range(1, 25)])
        self.assertEqual([row['join'] for row in out], ['direct', 'direct', 'trunk']*8)
        self.assertEqual(sum(row['events'][0][1] is None for row in out), 11)
        for field in ('physical_id', 'control_group'):
            self.assertEqual(len({row[field] for row in out}), 24)
        for row in out:
            self.assertEqual(set(row), KEYS)
            self.assertEqual(row['status'], 'verified')
            self.assertEqual(row['physical_id'], cells.identity(['water', row['native_sha256']]))
            self.assertEqual(set(row['header']), {'abi', 'port', 'sample_period_s', 'semantic', 'unit', 'scale'})
            self.assertEqual(row['header']['port'], 'instrument.reported')
            self.assertEqual(set(row['physical']), set(cells.OUTCOME))
            self.assertEqual(set(row['values']), {'reference', 'case'})
            self.assertTrue(all(len(values) == 3600 for values in row['values'].values()))
            self.assertEqual(row['values']['reference'][:361], row['values']['case'][:361])
        self.assertEqual(cells.identity(out), RESULT)

    @unittest.skipUnless(ARCHIVE.is_file(), 'Requires signed-off ZIP')
    def test_archived_primary_projection_without_extraction(self):
        with ZipFile(ARCHIVE) as z:
            rows = decode(z.read('summary.json'))['rows']
            out = []
            for j, (i, k) in enumerate(self.plan['order'][:self.plan['primary']]):
                panel, key = self.plan['panels'][i], f'case_{j+1:03d}'
                item = panel['cells'][k]
                arms = {}
                for role in cells.ROLES:
                    raw = {f: z.read(f'{key}/{role}/{f}') for f in cells.gravity_review.FILES}
                    arms[role] = cells.gravity_review.readback(item['spec'], raw, role == 'case')
                out.append(cells._project(cells._view(item, panel), item['spec'], key, arms, rows[j]))
        self.assert_cells(out)

    @unittest.skipUnless((FOLDER/'receipt.json').exists(), 'Requires restored capture')
    def test_external_anchors_and_no_incomplete_credit(self):
        with patch.object(cells.gravity_study, 'verify', return_value=dict(verified=False)) as call:
            for pins in [(PLAN, '0'*64), ('f'*64, SEAL), (SEAL, PLAN)]:
                with self.assertRaisesRegex(ValueError, 'pin mismatch'):
                    cells.load(FOLDER, *pins)
            call.assert_not_called()
            with self.assertRaisesRegex(ValueError, 'Incomplete'):
                cells.load(FOLDER, PLAN, SEAL)
            call.assert_called_once_with(FOLDER, PLAN, SEAL, regenerate=False)

    @unittest.skipUnless((FOLDER/'receipt.json').exists(), 'Requires restored capture')
    def test_complete_offline_record(self):
        from sim.profile_demo import boundary_worker
        with patch('subprocess.Popen', side_effect=AssertionError('No new acquisition')), \
             patch.object(boundary_worker, 'evaluate', side_effect=AssertionError('Monitor executed')), \
             patch.object(cells.gravity_study, 'approve', side_effect=AssertionError('Plan regenerated')):
            self.assert_cells(cells.load(FOLDER, PLAN, SEAL))


if __name__ == '__main__':
    unittest.main()
