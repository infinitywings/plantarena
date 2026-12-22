"""Offline inventory controls and optional real-record regressions for demo_report.

Use python -I -S -B tests/test_demo_report.py and set PLANTARENA_REPORT_WATER
or PLANTARENA_REPORT_FULL to the original 2026-12-22 comparison directories.
No study files are created or modified.
"""
import hashlib
from html.parser import HTMLParser
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT/'distribution/plantarena-local/exam/demo_report.py'
loader = importlib.util.spec_from_file_location('exam_html', SCRIPT)
view = importlib.util.module_from_spec(loader)
loader.loader.exec_module(view)
WATER = os.getenv('PLANTARENA_REPORT_WATER')
FULL = os.getenv('PLANTARENA_REPORT_FULL')
WATER_PIN = 'b8806e4cd334973b4b1fbbf1ca94cb0d26a8176c01fa941eaeb14dd849278821'
FULL_PIN = 'a58859888f3cad824d678c603c0f0a5b12ac648aa1591c7d1a17e97e498a44fa'


def digest(data):
    return hashlib.sha256(data).hexdigest()


class OfflineHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = []
        self.tags = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'link', 'img', 'embed', 'object', 'iframe', 'base', 'form', 'video', 'audio'}:
            raise ValueError(tag)
        props = dict(attrs)
        for key, value in attrs:
            if key.startswith('on') or key in ('src', 'srcset', 'action') or 'url(' in (value or '').lower():
                raise ValueError(key)
            if key == 'href':
                if not value.startswith('#'):
                    raise ValueError(value)
                self.links.append(value[1:])
            if key == 'id':
                if value in self.ids:
                    raise ValueError(value)
                self.ids.add(value)
        if tag == 'svg' and (not props.get('aria-label') or props.get('role') != 'img'):
            raise ValueError('Missing accessible chart name')
        self.tags.append(tag)
        if tag not in ('meta', 'br'):
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if self.stack.pop() != tag:
            raise ValueError('Unbalanced markup')


class Viewer(unittest.TestCase):
    def test_closed_inputs(self):
        for invalid in (None, True, '123', '😶'*64, '0'*64+'\n', '0'*63, '0'*65):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                view.render(ROOT, invalid)
        for invalid in (b'{"x":1,"x":2}', b'[NaN]', b'{"m":1e401}', b'[-Infinity]'):
            with self.assertRaises(ValueError):
                view.parse(invalid)

    def test_render_boundaries(self):
        self.assertIn('&lt;img', view.esc('<img src="remote">'))
        self.assertNotIn('<script', view.esc('<script>'))
        self.assertEqual(view.ratio(0, 0), 'No exposure')
        self.assertNotIn('%', view.bar(0, 0, 's', 'rust'))
        self.assertIn('0.0%', view.bar(0, 70, 's', 'teal'))
        self.assertIn('100.0%', view.bar(70, 70, 's', 'teal'))

    def inspect(self, html):
        result = OfflineHTML()
        result.feed(html)
        result.close()
        self.assertFalse(result.stack)
        self.assertTrue(set(result.links) <= result.ids)
        self.assertEqual(result.tags.count('caption'), result.tags.count('table'))
        self.assertGreater(result.tags.count('svg'), 0)
        self.assertNotIn('http:', html)
        self.assertNotIn('https:', html)
        self.assertNotIn('@import', html)
        self.assertNotIn('url(', html)
        self.assertIn("default-src 'none'", html)
        self.assertIn('exam verify', html)
        self.assertIn('Shortage time in alarm', html)

    @unittest.skipUnless(WATER, 'Supply the original water comparison')
    def test_water(self):
        report = view.render(Path(WATER), WATER_PIN.upper())
        self.inspect(report)
        self.assertIn('2 / 2', report)
        self.assertIn('2,177 s silent', report)
        self.assertIn('1,475 / 9,290 s', report)
        self.assertIn('Diagnostic 1 · coverage', report)
        self.assertNotIn('Robot handoff', report)
        self.assertEqual(report, view.render(WATER, WATER_PIN))
        self.assertEqual(digest(report.encode()), '81997b46fc19341cc0bc91db1819be4ba4e433cd2610332019adc9cf9055321f')

    @unittest.skipUnless(FULL, 'Supply the original cross-domain comparison')
    def test_cross_domain(self):
        report = view.render(FULL, FULL_PIN)
        self.inspect(report)
        for text in ('17 / 18', '16 of 17', '14,731 s silent', '7,259 / 21,990 s', 'withheld · BACKFLOW',
                     '12 / 12', '12 / 16', 'Diagnostic 4 · history', 'Diagnostic 3 · inventory',
                     'Robot handoff', 'Newly late packages <b>2, 3</b>', '+21.38 package-seconds',
                     '15 / 581 s', 'FALSE_STARTS, OCCUPANCY'):
            self.assertIn(text, report)
        self.assertEqual(digest(report.encode()), 'acf56e0bd0ce29e01034e5adffd1e5bded1cae492b4fb8dca4d7d8acf0254438')

    @unittest.skipUnless(WATER, 'Supply the original water comparison')
    def test_inventory_first(self):
        root = Path(WATER)
        with self.assertRaisesRegex(ValueError, 'Receipt digest mismatch'):
            view.render(root, '0'*64)
        actual = Path.read_bytes
        for leaf in ('plan.json', 'report.json', 'fixed/level/pair_001/reference.json',
                     'fixed/trend/pair_002/reservation.json', 'diagnostic_1/trend/cost.json'):
            target = (root/leaf).resolve()
            def mutate(path):
                return actual(path)+(b' ' if path == target else b'')
            with self.subTest(leaf=leaf), patch.object(Path, 'read_bytes', mutate), \
                    self.assertRaisesRegex(ValueError, 'Evidence digest mismatch'):
                view.render(root, WATER_PIN)

    @unittest.skipUnless(WATER, 'Supply the original water comparison')
    def test_rows_and_escaping_even_beyond_hash_checks(self):
        data, n = view.snapshot(WATER, WATER_PIN)
        saved = json.loads(data['report.json'])
        saved['tracks']['fixed']['participants'][0]['by_domain']['water']['eligible'] = 3
        with self.assertRaises(ValueError):
            view.document(dict(data, **{'report.json':json.dumps(saved).encode()}), n, WATER_PIN)
        plan = json.loads(data['plan.json'])
        plan['selectors'][0]['policy']['policy'] = '<img src="fake" onerror="danger()">'
        edited = json.dumps(plan).encode()
        saved = json.loads(data['report.json'])
        saved['protocol_sha256'] = digest(edited)
        data.update({'plan.json':edited, 'report.json':json.dumps(saved).encode()})
        escaped = view.document(data, n, WATER_PIN)
        self.inspect(escaped)
        self.assertIn('&lt;img', escaped)
        self.assertNotIn('src="fake"', escaped)


if __name__ == '__main__':
    unittest.main(verbosity=2)
