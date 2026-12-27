"""Exercise offline rendering from historical and newly generated duration rows."""
from copy import deepcopy
from html.parser import HTMLParser
import json
from pathlib import Path
import unittest

from sim.profile_demo.recovery_report import HOURS, render


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / 'docs/evidence/plantarena-duration-20261222/summary.json'


class Structure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.tags, self.links, self.ids = [], [], [], []

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        self.tags.append(tag)
        if tag != 'meta' and tag != 'br':
            self.stack.append(tag)
        if 'href' in props:
            self.links.append(props['href'])
        if 'id' in props:
            self.ids.append(props['id'])
        if 'src' in props or any(k.startswith('on') for k in props):
            raise AssertionError('Unexpected external or scripted element')

    def handle_endtag(self, tag):
        if self.stack.pop() != tag:
            raise AssertionError('Malformed document')


class RecoveryReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = json.loads(STUDY.read_bytes())

    def check_structure(self, html, count):
        parser = Structure()
        parser.feed(html)
        parser.close()
        self.assertFalse(parser.stack)
        self.assertFalse({'script', 'iframe', 'link', 'object'} & set(parser.tags))
        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        self.assertTrue(all(h.startswith('#') and h[1:] in parser.ids for h in parser.links))
        self.assertEqual(parser.tags.count('details'), count)
        self.assertEqual(parser.tags.count('caption'), parser.tags.count('table'))
        self.assertIn('@media print', html)
        self.assertIn('No formal ranking', html)

    def test_archived_records_and_denominator_reversal(self):
        before = deepcopy(self.original)
        html = render(self.original)
        self.assertEqual(before, self.original)
        self.check_structure(html, 24)
        for text in ('Case 009', '6.05%', '1.03%', '267 of 300 s', 'Case 015', '6,530 s',
                     '10,670 s', '0.210 L', '0.194 L', '9 / 24', '23 / 24', '52,427',
                     '70,180 s', '22 / 23', '5,665 / 6,900', 'Impaired'):
            self.assertIn(text, html)
        self.assertNotIn('>Your rule<', html)
        self.assertTrue(all(row['id'] in html for row in self.original['rows']))

    def test_submission_comes_first(self):
        data = deepcopy(self.original)
        for t in HOURS:
            data['totals'][t]['submission'] = data['totals'][t]['guest']
        for row in data['rows']:
            row['rules']['submission'] = row['rules']['guest']
        html = render(data)
        self.assertLess(html.index('Your rule'), html.index('Rolling drop'))
        self.assertEqual(html.count('>Your rule<'), 25)
        self.check_structure(html, 24)

    def generated(self, n):
        data = dict(scope='generated', attempts=n, verified=n, rows=deepcopy(self.original['rows'][:n]),
                    brief='Monitor <script>bad()</script> & compare.', totals={},
                    assumptions=[dict(field='taps', values=[['A','B'], 'C'], origin='test',
                                      meaning='outlets <2>', uncertain=True)])
        for row in data['rows']:
            del row['rules']['guest']
        for t in HOURS:
            data['totals'][t] = {}
            for name in data['rows'][0]['rules']:
                entries = [r['rules'][name][t] for r in data['rows']]
                matched = [e['followup']['alarm_s'] for e in entries if e['followup']['alarm_s'] is not None]
                eligible = [e['original_formula'] for e in entries if e['original_formula']['eligible']]
                data['totals'][t][name] = dict(eligible=len(eligible), follow_count=len(matched),
                    timely_eligible=sum(int(e['timely']) for e in eligible), alarm_in_followup_s=sum(matched),
                    above_six_s=sum(a>6 for a in matched))
        return data

    def test_generated_one_or_two_pairs_and_escaping(self):
        for n in (1, 2):
            html = render(self.generated(n))
            self.check_structure(html, n)
            self.assertIn('&lt;script&gt;', html)
            self.assertIn('outlets &lt;2&gt;', html)
            self.assertLess(html.index('Your rule'), html.index('Rolling drop'))
            self.assertNotIn('Earlier candidate', html)
            self.assertNotIn('Case 009', html)
            self.assertNotIn('Case 015', html)

    def test_withheld_case_and_total_absence(self):
        data = self.generated(1)
        data['rows'].append(dict(id='case_002', status='withheld', reasons=['Case <limit>'], rules={}))
        data['attempts'] = 2
        html = render(data)
        self.check_structure(html, 1)
        self.assertIn('1 of 2 pairs verified', html)
        self.assertIn('Case &lt;limit&gt;', html)
        data.update(attempts=1, verified=0, rows=data['rows'][1:], totals={t:{} for t in HOURS})
        html = render(data)
        self.check_structure(html, 0)
        self.assertIn('No verified pair', html)
        self.assertNotIn('0 / 0', html)

    def test_insights_depend_on_observed_records(self):
        data = deepcopy(self.original)
        data['rows'][8]['rules']['guest']['3600']['original_formula']['eligible'] = True
        data['rows'][14]['service']['14400']['absolute_clear_s'] = 12000
        self.assertNotIn('Case 009', render(data))
        self.assertNotIn('Case 015', render(data))

    def test_partial_records_cannot_appear_complete(self):
        data = self.generated(2)
        data['verified'] -= 1
        with self.assertRaises(ValueError):
            render(data)
        data['verified'] += 1
        del data['rows'][0]['rules']['candidate']
        with self.assertRaises(ValueError):
            render(data)
