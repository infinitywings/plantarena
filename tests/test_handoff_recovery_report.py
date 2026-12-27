"""Cover archived and newly acquired robot recovery reports without a browser."""
from copy import deepcopy
from html.parser import HTMLParser
import json
from pathlib import Path
import unittest

from sim.profile_demo.handoff_recovery_report import render, seconds, exact


ARCHIVE = Path(__file__).resolve().parents[1]/'docs/evidence/plantarena-handoff-recovery-20261222/summary.json'


class Scan(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.stack = []
        self.targets = []
        self.fragments = []

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        self.tags.append(tag)
        if tag not in ('br', 'meta'):
            self.stack.append(tag)
        if any(name.startswith('on') for name in props) or 'src' in props:
            raise ValueError('External or executable content')
        if 'href' in props:
            self.fragments.append(props['href'])
        if 'id' in props:
            self.targets.append(props['id'])

    def handle_endtag(self, tag):
        if self.stack.pop()!=tag:
            raise ValueError('Unbalanced tag')


class HandoffReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = json.loads(ARCHIVE.read_bytes())

    def check_page(self, html, count):
        scan = Scan()
        scan.feed(html)
        scan.close()
        self.assertFalse(scan.stack)
        self.assertTrue(set(scan.tags).isdisjoint({'script','link','iframe','object','img'}))
        self.assertTrue(all(k.startswith('#') and k[1:] in scan.targets for k in scan.fragments))
        self.assertEqual(len(scan.targets),len(set(scan.targets)))
        self.assertEqual(scan.tags.count('details'), count)
        self.assertEqual(scan.tags.count('table'),scan.tags.count('caption'))
        for part in ('@media print','@media(max-width','No formal ranking','Birth-relative','Fixed service'):
            self.assertIn(part,html)

    def guided(self):
        r = deepcopy(self.d['rows'][0])
        r['cohort'] = 'guided'
        r['monitors']['candidate'] = r['monitors'].pop('guest')
        del r['monitors']['prior']
        from sim.profile_demo.recovery_alarms import summarize
        return dict(rows=[r],overview=summarize([r],r['monitors']),selected_cadence_ticks=4347,
                    source='new_isaac_ros2', brief='<script>test</script>', assumptions='A & B')

    def test_archived_coverage(self):
        before = deepcopy(self.d)
        html = render(self.d)
        self.assertEqual(before,self.d)
        self.check_page(html,34)
        for token in ('39 new late deliveries','42 new late deliveries','15 of 21 pairs',
                      '18 right-censored','21 right-censored','12,213/60 s','21,465/60 s',
                      '14 / 15','Guest · 13 samples','Item mass changed in jobs 8, 9, 10, 11, 12',
                      'Repeated normal starts','Changing loads','Stable delivery','No hold',
                      'Recorded Isaac Sim and ROS 2 trials','301.783','Confirmed','Right-censored'):
            self.assertIn(token,html)
        self.assertNotIn(' · Selected',html)

    def test_exact_ticks(self):
        self.assertEqual(seconds(4511),'75.183')
        self.assertEqual(seconds(0),'0')
        self.assertEqual(seconds(None),'—')
        self.assertEqual(exact(4511),'4,511/60 s')
        self.assertEqual(exact(None),'Unavailable')

    def test_guided_escapes_brief_and_keeps_alarm_clock(self):
        html=render(self.guided())
        self.check_page(html,1)
        self.assertLess(html.index('Your rule'),html.index('10 samples'))
        for token in ('New Isaac Sim and ROS 2 acquisition','1 new late delivery',
                      '<details open>','Every 72.45 s · Selected','&lt;script&gt;test',
                      'A &amp; B','15.4 s','24/60 s','Hold ends','Pickup issued',
                      '44 s, before the hold','No new miss','Unresolved at cutoff'):
            self.assertIn(token,html)
        self.assertNotIn('Guest ·',html)
        self.assertNotIn('Every 75 s · Selected',html)

    def test_optional_fields(self):
        data=self.guided()
        for key in ('brief','assumptions','source'):
            data.pop(key)
        data['selected_cadence_ticks']=None
        html=render(data)
        self.check_page(html,1)
        self.assertNotIn(' · Selected',html)

    def test_failed_record_preserved(self):
        doc=dict(rows=[dict(cohort='guided',status='withheld',reason='Unmatched <mass>')],
                 overview=dict(guided=dict(attempts=1,verified=0)))
        html=render(doc)
        self.check_page(html,0)
        self.assertIn('Unmatched &lt;mass&gt;',html)
        self.assertNotIn('0/60 s',html)

    def test_mismatch_or_unregistered_cadence(self):
        d=self.guided()
        d['selected_cadence_ticks']=4488
        with self.assertRaises(ValueError):
            render(d)
        d=self.guided()
        del d['rows'][0]['monitors']['quiet']
        with self.assertRaises(ValueError):
            render(d)
        d=self.guided()
        d['overview']['guided']['attempts']=0
        with self.assertRaises(ValueError):
            render(d)
