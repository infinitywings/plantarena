"""Static report tests using synthetic, isolated two-job handoff summaries."""
from copy import deepcopy
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import runpy
import unittest


render = runpy.run_path(str(Path(__file__).resolve().parents[1]/'sim/profile_demo/guided_report.py'))['render']


def fixture(held=True, fresh=False):
    """Job 2 can be on time by birth but late on the fixed calendar."""
    hold = 15 if held else 0
    end = 220+hold
    clean = end-1
    source = 'new_isaac_ros2' if fresh else 'recorded_isaac_ros2'
    scope = dict(formal_rank=None, admitted=False)
    header = dict(abi='plantarena.passive.v1', port='instrument.reported', sample_period_s=1,
                  semantic='inspection_fixture_occupancy', unit='item', scale=1)
    detail = dict(version='plantarena.handoff.guided.v1', source=source, profile_sha256='0'*64,
                  record_sha256=None if fresh else '1'*64, arms=['reference', 'case'], rules={},
                  calendar=dict(first_due_tick=4500, cadence_ticks=4500, tolerance_ticks=0), header=header,
                  allowance=dict(episodes=2, sim_ticks=2*end, scored=2*clean, feedback='none',
                                 model_calls=0, wall_s=300), **scope)
    plan = dict(version='plantarena.guided.v1.1', source=source, domain='robot', detector_ids={},
                plan=detail, request=dict(brief='Monitor robot handoff.'),
                assumptions=dict(evidence=source, values=dict(jobs_per_arm=2, delayed_generation=1,
                    plant_seed=207, service_budget_s_from_birth=75, hold_s=hold, end_tick=end)), **scope)

    def cycle(i, born, exported):
        return dict(generation=i, body=f'job-{i}', items=[f'item-{2*i-1}', f'item-{2*i}'],
                    birth_tick=born, export_tick=exported, observed_due_s=(born+59)//60+75,
                    observed_export_s=(exported+59)//60, fixed_due_tick=4500*i,
                    lateness_ticks=exported-4500*i)

    ref = dict(jobs=[cycle(1, 7, 4500), cycle(2, 4870, 8700)], deficit=dict(area_package_ticks=0))
    case = (dict(jobs=[cycle(1, 7, 4788), cycle(2, 5100, 9300)], deficit=dict(area_package_ticks=588))
            if held else deepcopy(ref))
    summary = dict(source=source, physical_feedback=False, interactive=False, causal_effect_established=False,
                   prehold_identical=not held, public_group='2'*64, first_different_sample_s=20 if held else None,
                   hold_start_bin_s=42 if held else None,
                   primary=dict(status='COMPLETE', reference=0, candidate=int(held), excess=int(held),
                                first_incremental=76 if held else None),
                   calendar=dict(reference=ref, case=case, end_tick=end*60, delay_generation=1,
                                 new_misses=[1, 2] if held else []), monitors={}, **scope)
    for name, count in [('rolling', 10), ('inventory', 20)]:
        rule = dict(version='plantarena.passive_rules.v1', rules=dict(
            stored_volume=dict(op='constant', value=0),
            inspection_fixture_occupancy=dict(op='occupied_for', samples=count)))
        detail['rules'][name] = rule
        pin = sha256(json.dumps(rule, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        plan['detector_ids'][name] = pin
        noisy = name == 'rolling'
        lead = 30-count
        common = dict(required=clean, valid=clean, status='COMPLETE', duplicates=0, late_starts=0)
        reference = dict(arm='reference', clean=clean, starts=[10] if noisy else [],
                         false_starts=int(noisy), occupied=10 if noisy else 0,
                         leads=[], hits=0, timely=0, consequential=0, **common)
        trial = (dict(arm='case', clean=clean-39, occupied=0, starts=[76-lead], false_starts=0,
                      leads=[lead], hits=1, timely=1, consequential=1, **common)
                 if held else dict(reference, arm='case'))
        reasons = ['FALSE_STARTS', 'OCCUPANCY'] if noisy else []
        if not held:
            reasons.append('NO_EVENTS')
        summary['monitors'][name] = dict(detector_sha256=pin, score_sha256='3'*64, decisions=2*clean,
            identical_prefix_s=20 if held else end, prefix_score_mismatch_s=[], eligible=not reasons,
            reasons=reasons, arms=[reference, trial], **scope)
    return plan, summary


class Document(HTMLParser):
    def __init__(self, raw):
        super().__init__()
        self.tags, self.refs, self.ids = [], [], []
        self.feed(raw)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        for key, value in attrs:
            if key in ('src', 'href', 'action'):
                self.refs.append(value)
            if key == 'id':
                self.ids.append(value)
            if key.startswith('on'):
                raise AssertionError('Event handler in static report')


class TestHandoffReport(unittest.TestCase):
    def test_clocks_and_burden(self):
        html = render(*fixture())
        for phrase in ('Recorded pair', 'Job 2', 'item-3', 'item-4', '5,100 ticks', '9,300 ticks',
                       'Why job 2 differs', '155 / 160 s', '150 s', '9.8 package-seconds',
                       '20 s early', '10 s early', '10 / 429 s', 'False starts', 'Clean alarm time',
                       '1 Hz', '20 s, before the hold', '42 s bin', 'No hardware qualification'):
            self.assertIn(phrase, html)

    def test_live_acquisition(self):
        html = render(*fixture(fresh=True))
        self.assertIn('New simulation pair', html)
        self.assertIn('offline after acquisition', html)
        self.assertNotIn('Recording SHA-256', html)
        self.assertNotIn('Recorded pair', html)

    def test_no_hold_and_deadline_equality(self):
        plan, result = fixture(held=False)
        result['hold_start_tick'] = None
        html = render(plan, result)
        self.assertIn('Every public sample matched.', html)
        self.assertIn('No qualifying event', html)
        self.assertIn('no scheduled pickup hold', html)
        self.assertIn('No new miss', html)
        self.assertNotIn('Why job', html)

    def test_native_onset_in_the_first_different_second(self):
        plan, data = fixture()
        plan['plan']['prehold_clock'] = 'native_60_Hz'
        with self.assertRaises(ValueError):
            render(plan, data)
        data.update(hold_start_tick=2521, first_different_sample_s=42, prehold_identical=False)
        for m in data['monitors'].values():
            m['identical_prefix_s'] = 42
        self.assertIn('before the hold began at tick 2,521', render(plan, data))
        data['prehold_identical'] = True
        with self.assertRaises(ValueError):
            render(plan, data)
        data['hold_start_tick'] = 2520
        self.assertIn('tick 2,520 (42 s)', render(plan, data))
        for bad in (2519, 2580, None, 2520.0, True):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                render(plan, data | {'hold_start_tick': bad})
        del data['hold_start_tick']
        del plan['plan']['prehold_clock']
        plan['version'] = 'plantarena.guided.v1'
        self.assertIn('Matching earlier one-second readings', render(plan, data))

    def test_pure_deterministic_document(self):
        plan, summary = fixture()
        plan['version'] = 'plantarena.guided.v1'
        original = deepcopy((plan, summary))
        html = render(plan, summary)
        self.assertEqual((plan, summary), original)
        self.assertEqual(html, render(*original))
        doc = Document(html)
        self.assertTrue(all(key.startswith('#') and key[1:] in doc.ids for key in doc.refs))
        self.assertEqual(len(set(doc.ids)), len(doc.ids))
        self.assertNotIn('script', doc.tags)
        self.assertIn('svg', doc.tags)
        self.assertIn('desc', doc.tags)
        self.assertIn('aria-labelledby="plot-title plot-desc"', html)
        self.assertEqual(doc.tags.count('table'), doc.tags.count('caption'))
        self.assertIn("default-src 'none'", html)

    def test_escape_user_and_material_text(self):
        plan, summary = fixture()
        attack = '<img src="https://invalid/" onerror="alert(1)"> & 取件'
        plan['request']['brief'] = attack
        for arm in ('reference', 'case'):
            first = summary['calendar'][arm]['jobs'][0]
            first['body'] = attack
            first['items'][0] = '<script>bad()</script>'
        html = render(plan, summary)
        self.assertNotIn(attack, html)
        self.assertIn('&lt;script&gt;bad()&lt;/script&gt;', html)
        self.assertIn('&amp; 取件', html)
        self.assertNotIn('img', Document(html).tags)

    def test_malformed_or_mismatched_inputs(self):
        for path, bad in [
            ('source', 'new_isaac_ros2'), ('primary.excess', -1), ('calendar.end_tick', 1),
            ('calendar.new_misses', [1]), ('calendar.case.jobs.1.observed_due_s', 101),
            ('calendar.case.jobs.0.export_tick', True), ('calendar.case.jobs.0.items', ['a', 'a']),
            ('calendar.reference.jobs.0.body', 'wrong-job'), ('calendar.case.deficit.area_package_ticks', -1),
            ('monitors.inventory.eligible', False), ('monitors.inventory.arms.1.valid', 1),
            ('monitors.inventory.arms.1.leads', [11]), ('monitors.rolling.reasons', ['OTHER']),
            ('monitors.inventory.arms.1.occupied', float('nan')), ('prehold_identical', True),
            ('admitted', True), ('formal_rank', 1), ('physical_feedback', True)
        ]:
            with self.subTest(path=path):
                plan, summary = fixture()
                obj = summary
                *steps, field = path.split('.')
                for step in steps:
                    obj = obj[int(step) if step.isdecimal() else step]
                obj[field] = bad
                with self.assertRaises(ValueError):
                    render(plan, summary)

    def test_wrong_plan_or_rule(self):
        for key, value in [('sample_period_s', 2), ('unit', 'm3'), ('scale', True)]:
            plan, data = fixture()
            plan['plan']['header'][key] = value
            with self.assertRaises(ValueError):
                render(plan, data)
        plan, data = fixture()
        plan['plan']['rules']['rolling']['rules']['inspection_fixture_occupancy']['samples'] = 1
        with self.assertRaises(ValueError):
            render(plan, data)


if __name__ == '__main__':
    unittest.main()
