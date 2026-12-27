"""No native acquisitions. Render controlled summaries and optional original hydraulic files."""
from copy import deepcopy
from html.parser import HTMLParser
import hashlib
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo import family_report as view


def fixture():
    monitors = {
        'normal':dict(eligible=True,timely=True,false_starts=0,occupied_clean_s=0,clean_s=4000,
                      silent_s=10,lead_s=105,reasons=[]),
        'standby':dict(eligible=False,timely=False,false_starts=2,occupied_clean_s=160,clean_s=4000,
                       silent_s=30,lead_s=None,reasons=['OCCUPANCY'])}
    row = dict(id='case_001',spec=dict(filters=2,outlets=2,join='downstream',capacity_m3=12.,
               demand_lps='4',split='equal'),status='verified',reference_l=5.,case_l=7.,excess_l=2.,
               onset_s=600,recovery_s=1860,qualifying_s=30,public_group='case_001',monitors=monitors,
               reasons=[],series=[[t,9.,8. if t>=600 else 9.,2. if t==600 else 0.] for t in range(0,3600,30)],
               electric_kwh={'reference':.23,'case':.17},by_customer={
                   'CUSTOMER':dict(reference_l=2.5,case_l=3.5,excess_l=1.),
                   'CUSTOMER2':dict(reference_l=2.5,case_l=3.5,excess_l=1.)})
    match = deepcopy(row)
    match.update(id='case_002',label='Reserve before filters',case_l=6.,excess_l=1.,recovery_s=None)
    match['spec']['join'] = 'upstream'
    match['series'][20][-1] = 1.
    match['monitors']['normal'].update(eligible=False,reasons=['FALSE_STARTS'],false_starts=4)
    veto = dict(id='case_003',spec=dict(row['spec'],outlets=1),status='withheld',reasons=['BACKFLOW'],series=[])
    failed = dict(id='case_004',spec=dict(row['spec'],filters=1),status='failed',reasons=['incomplete'])
    return dict(version=view.VERSION,plan_sha256='f'*64,formal_rank=None,admitted=False,coverage={},
                brief='供水评测 · Water supply',assumptions=['A pump.',dict(field='demand_lps',origin='request',
                meaning='Total demand',values=['4'])],roster=list(monitors),rows=[row,match,veto,failed])


class HTMLCheck(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.targets = set()
        self.refs = set()
        self.charts = 0

    def handle_starttag(self, tag, attrs):
        if tag in {'img','link','script','iframe','video','audio','form','base','object','embed'}:
            raise ValueError(tag)
        props = dict(attrs)
        for name,value in attrs:
            if name.startswith('on') or name in ('src','srcset'):
                raise ValueError(name)
            if name=='id':
                if value in self.targets:
                    raise ValueError('Duplicate ID')
                self.targets.add(value)
            if name=='href':
                if not value.startswith('#'):
                    raise ValueError(value)
                self.refs.add(value[1:])
        if tag=='svg':
            self.charts += 1
            if props.get('role')!='img' or 'aria-labelledby' not in props:
                raise ValueError('Missing chart description')
            self.refs.update(props['aria-labelledby'].split())
        if tag not in ('meta','br'):
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if self.stack.pop()!=tag:
            raise ValueError('Unbalanced '+tag)


class Viewer(unittest.TestCase):
    def inspect(self, report, charts):
        check = HTMLCheck()
        check.feed(report)
        check.close()
        self.assertEqual(check.charts,charts)
        self.assertFalse(check.stack)
        self.assertTrue(check.refs<=check.targets)
        self.assertIn("default-src 'none'", report)
        self.assertNotIn('https://',report)
        self.assertNotIn('http://',report)

    def test_mixed_summary(self):
        data = fixture()
        original = deepcopy(data)
        report = view.render(data)
        self.inspect(report,3)
        self.assertEqual(data,original)
        self.assertEqual(report,view.render(original))
        for part in ('2 / 4','BACKFLOW','Failed','Withheld','2 of 2 verified pairs',
                     '2 parallel filters','2 equal outlets','Before filters','After filters',
                     'Unconfirmed by horizon','1 of 1 matched settings','-1','0.17 kWh',
                     'CUSTOMER2','600–630 s','2 / 2','1 / 2','20 / 60','供水评测'):
            self.assertIn(part,report)

    def test_data_only_labels(self):
        x = fixture()
        payload = '<img onerror="bad()"><script>boom()</script>'
        x['brief'] += payload
        x['assumptions'].append(dict(x=payload))
        x['roster'][0] = payload
        for row in x['rows'][:2]:
            row['monitors'][payload] = row['monitors'].pop('normal')
            row.update(id=payload+row['id'],public_group=payload,label=payload)
            row['by_customer'][payload] = row['by_customer'].pop('CUSTOMER')
        x['rows'][2]['reasons'] = [payload]
        html = view.render(x)
        self.inspect(html,3)
        self.assertNotIn(payload,html)
        self.assertIn('&lt;img',html)

    def test_no_effect(self):
        x = fixture()
        r = x['rows'][0]
        x['rows']=[r]
        r.update(qualifying_s=0,onset_s=None,recovery_s=None,reference_l=0.,case_l=0.,excess_l=0.,
                 series=[[t,10.,10.,0.] for t in range(0,3600,30)],by_customer={})
        for m in r['monitors'].values():
            m.update(eligible=False,timely=None,lead_s=None,silent_s=0,reasons=['NO_EVENTS'])
        report = view.render(x)
        self.inspect(report,2)
        self.assertIn('No qualifying shortage',report)
        self.assertIn('NO_EVENTS',report)
        self.assertNotIn('Unconfirmed by horizon',report)
        self.assertNotIn('0 / 0',report)
        self.assertIn('Zero incremental shortage',report)

    def test_only_vetoes_and_empty(self):
        x = fixture()
        x['rows'] = x['rows'][2:]
        self.inspect(view.render(x),1)
        x['rows'] = []
        html = view.render(x)
        self.inspect(html,0)
        self.assertIn('Alarm comparisons are unavailable',html)

    def test_malformed_inputs(self):
        for i in range(7):
            x = fixture()
            row = x['rows'][0]
            if i==0:
                x['admitted'] = True
            elif i==1:
                row['series'][1][0]=0
            elif i==2:
                row['series'][0][-1]=float('nan')
            elif i==3:
                row['monitors']['normal']['silent_s']=200
            elif i==4:
                x['rows'][2]['series'] = row['series']
            elif i==5:
                row['id']='case_003'
            elif i==6:
                row['spec']['outlets']=True
            with self.subTest(test=i), self.assertRaises(ValueError):
                view.render(x)

    @unittest.skipUnless(os.environ.get('PLANTARENA_FAMILY_COMMISSION'),'Optional original water evidence')
    def test_original_commission(self):
        from sim.profile_demo import family_review, family_service_review
        directory = Path(os.environ['PLANTARENA_FAMILY_COMMISSION'])
        # These are two separate commissioning layouts without a common
        # frozen alarm study. Render one at a time using the local spec digest.
        for tag in ('single','dual'):
            folder = directory/tag
            raw = (folder/'spec.json').read_bytes()
            spec = json.loads(raw)
            arms = {k:family_review.audit_arm(spec,folder/k,k=='case') for k in ('reference','case')}
            self.assertTrue(all(a['valid'] for a in arms.values()))
            data = dict(spec=spec,id=tag,status='verified',monitors={},reasons=[],public_group=None,
                        **family_service_review.outcome(spec,arms))
            report = view.render(dict(version=view.VERSION,plan_sha256=hashlib.sha256(raw).hexdigest(),rows=[data],
                 brief='Commissioning readback only',assumptions=['Test digest identifies spec.json.'],
                 roster=[],coverage={},admitted=False,formal_rank=None))
            self.inspect(report,2)
            self.assertIn('No monitor observations',report)
            self.assertIn('146.6' if tag=='single' else '141.24', report)


if __name__ == '__main__':
    unittest.main(verbosity=2)
