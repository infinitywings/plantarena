"""No runner or model imports. Tests preserve every original clause and its offsets."""
from decimal import Decimal, localcontext
import json
from pathlib import Path
import sys
import unittest

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.profile_demo import calendar_brief as calendar

EN = 'Monitor robot handoff of 3 packages. First due at 75 seconds. One package every 72.45 seconds.'
ZH = '机器人上下料交接，3个包裹。首件交付期限为75秒。之后每72.45秒交付一件。'
BASE = 'Monitor robot handoff of 3 packages at the inspection station'
TICKS = ('first_due_tick', 'cadence_ticks', 'tolerance_ticks')


class Calendar(unittest.TestCase):
    def ready(self, brief, **options):
        item = calendar.resolve(brief, **options)
        self.assertEqual(item['status'], 'ready', item)
        self.assertEqual(item['original'], brief)
        self.assertEqual(json.loads(json.dumps(item, allow_nan=False)), item)
        rebuilt = brief
        cursor = len(brief)
        for span in sorted(item['rewrites'] + item['spacing'], key=lambda s: s['start'], reverse=True):
            a, b = span['start'], span['end']
            self.assertTrue(0 <= a <= b <= cursor)
            self.assertEqual(brief[a:b], span['original'])
            rebuilt = rebuilt[:a] + span['replacement'] + rebuilt[b:]
            cursor = a
        self.assertEqual(rebuilt, item['normalized'])
        return item

    def refused(self, brief, **options):
        item = calendar.resolve(brief, **options)
        self.assertIn(item['status'], ('needs_input', 'unsupported'), item)
        self.assertTrue(item['question'])
        self.assertEqual(item['normalized'], brief)
        self.assertFalse(item['spacing'] or item['rewrites'])
        self.assertTrue(all(k not in item for k in TICKS))

    def test_english_and_chinese_calendar(self):
        for text, normal in ((EN, 'Monitor robot handoff of 3 packages.'), (ZH, '机器人上下料交接， 3个包裹。')):
            with self.subTest(text=text):
                item = self.ready(text)
                self.assertEqual(item['normalized'], normal)
                self.assertEqual([item[x] for x in TICKS], [4500, 4347, 60])
                self.assertEqual([r['seconds'] for r in item['rewrites']], ['75', '72.45'])
                self.assertEqual(item['origins'], dict(first_due_s='brief', cadence_s='brief',
                                                       propagation_tolerance_s='default'))
        self.assertEqual(self.ready(ZH)['spacing'], [dict(start=9, end=9, original='', replacement=' ',
                                                         reason='separate_package_count')])

    def test_legacy_descriptions_pass_through(self):
        for text in (BASE, 'Robot handoff.', 'Robot handoff of three jobs', '机器人交接三个包裹',
                     'Check original robot part handoffs at a dock',
                     'UR10 robot handoff via ROS2 of three packages'):
            with self.subTest(text=text):
                item = self.ready(text)
                self.assertEqual(item['normalized'], text)
                self.assertEqual(set(item['origins'].values()), {'default'})
                self.assertEqual([item[k] for k in TICKS], [4500, 4347, 60])

    def test_partial_and_equivalent_explicit_options(self):
        a = self.ready(BASE + '. Cadence: 73.50 s.', cadence_s=Decimal('73.5'),
                       first_due_s=78, propagation_tolerance_s=.25)
        self.assertEqual(a['origins']['cadence_s'], 'brief_and_option')
        self.assertEqual([a[k] for k in TICKS], [4680, 4410, 15])
        self.assertEqual(a['rewrites'][0]['seconds'], '73.50')
        self.assertEqual(self.ready('机器人交接三个包裹。延迟传播容差为0.5秒。')['tolerance_ticks'], 30)
        b = self.ready('First package deadline: 76 s. Robot handoff of three jobs; Propagation tolerance 2 s.')
        self.assertEqual([b[k] for k in TICKS], [4560, 4347, 120])

    def test_fullwidth_digits_without_length_assumptions(self):
        val = self.ready('机器人交接，３个包裹。首件交付期限为７５秒。之后每７２．４５秒交付一件。')
        self.assertEqual(val['cadence_ticks'], 4347)
        self.assertEqual(val['rewrites'][1]['original'], '之后每７２．４５秒交付一件。')

    def test_exact_conversion_and_nonfinite_guards(self):
        for value in (False, True, '75', 0, -1, float('nan'), float('inf'), Decimal('NaN'),
                      Decimal('sNaN'), Decimal('1e-999999'), Decimal('1e999999'), 10**100,
                      .01666666666667, 72.451, Decimal('72.450000000000000001')):
            with self.subTest(value=value):
                self.refused(BASE, cadence_s=value)
        with localcontext() as ctx:
            ctx.prec = 3
            self.assertEqual(self.ready(BASE, cadence_s=Decimal('72.4500'))['cadence_ticks'], 4347)
            self.refused(BASE, cadence_s=Decimal('72.450000000000000001'))

    def test_unbound_rates_units_and_durations(self):
        for fragment in ('First due at 72.001 s', 'First due at 75 minutes', 'First due at 80',
                         'First package due at +2 seconds', 'One package every 1.2e2 seconds',
                         'One package every 72,45 seconds', 'First due at 1,500 s',
                         'One package every 72.45 seconds during startup',
                         'Two packages every 75 s', 'First due at 75 seconds from birth',
                         'The hold is 75 s', 'Wait 72.45 seconds', 'Set a 90 s service budget',
                         'Use a 60 Hz clock', 'Propagation tolerance is 0 s', 'First due at ⑦⑤ seconds',
                         '处理时限为75秒', '首件交付期限为七十五秒', '每75秒投料一件',
                         '两件共用72.45秒', '首件交付期限为75毫秒', '之后每72秒交付两件'):
            with self.subTest(fragment=fragment):
                self.refused(BASE + '. ' + fragment + '.')

    def test_no_partial_rewrite_on_conflict(self):
        for text in (EN + ' Cadence is 72.45 s.', EN + ' First due at 76 seconds.',
                     EN + ' Otherwise use a different schedule.', EN + ' First shift only.',
                     EN + ' Exclude the inspection station.', EN + ' Use an additional arm.',
                     EN + ' Monitor a water tank.', EN + ' One more package.',
                     EN.replace('75', 'approximately 75'), EN.replace('75', '75 to 80'),
                     ZH.replace('75', '约75'), ZH + '另需一个工位。', ZH + '不使用机械臂。',
                     'First due at 75 seconds.', 'No robot. First due at 75 s.',
                     'Monitor water delivery', 'Robot handoff, 1,003 packages.', '机器人交接，1，003个包裹。'):
            with self.subTest(text=text):
                self.refused(text)
        self.refused(EN, first_due_s=76)
        self.refused(ZH, cadence_s=72.4)


if __name__ == '__main__':
    unittest.main()
