"""Exact grammar, provenance, and integration through the original checked planner. No acquisition."""
from decimal import localcontext
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import unittest

from sim.profile_demo import flow_brief as flow


ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'docs/evidence/plantarena-checked-20261222/check_user/plan01.json'
EXAMPLE='我想监测供水系统的水量是否异常。有一个水泵和储水罐。用户需求为每秒 4.137 升。水箱容积未知。'
ENGLISH='Monitor water delivery, customer demand of 3.77 liters per second.'
ORIGINAL='每秒 4.137 升'


class Grammar(unittest.TestCase):
    def confirmed(self,brief,lps):
        out=flow.resolve(brief)
        self.assertEqual(out['original'],brief)
        self.assertEqual(out['status'],'ready',out.get('question'))
        row,=out['rewrites']
        self.assertEqual(row['field'],'demand_lps')
        text=out['normalized']
        a,b=row['start'],row['end']
        c,d=row['normalized_start'],row['normalized_end']
        self.assertEqual(brief[a:b],row['original'])
        self.assertEqual(text[c:d],row['replacement'])
        self.assertEqual((brief[:a],brief[b:]),(text[:c],text[d:]))
        self.assertEqual(row['replacement'],lps+' L/s')
        p=row['proof']
        volume=Fraction(p['amount'])*p['litres_per_unit']
        customer=volume/p['seconds_per_unit']
        self.assertEqual(customer,Fraction(lps))
        for field,expected in [('lps',customer),('m3_s',customer/1000)]:
            self.assertEqual(p[field],dict(num=expected.numerator,den=expected.denominator))
            self.assertEqual(Fraction(p['decimal_'+field]),expected)
        self.assertEqual(json.loads(json.dumps(out,ensure_ascii=False)),out)
        repeat=flow.resolve(text)
        self.assertEqual(repeat['normalized'],text)
        self.assertEqual(repeat['rewrites'],[])
        return out

    def declined(self,brief):
        out=flow.resolve(brief)
        self.assertIn(out['status'],['needs_input','unsupported'])
        self.assertEqual(out['original'],brief)
        self.assertEqual(out['normalized'],brief)
        self.assertEqual(out['rewrites'],[])
        self.assertTrue(out['question'])

    def test_observed_exact_unicode_request(self):
        self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                         '95db7c5103beb927e2e68b4deff69af9dc520274a7a10f1764009ff807c0ab2c')
        old=json.loads(SOURCE.read_bytes())
        self.assertEqual(old['status'],'needs_input')
        self.assertEqual(old['brief'],EXAMPLE)
        out=self.confirmed(old['brief'],'4.137')
        self.assertEqual(out['normalized'],EXAMPLE.replace(ORIGINAL,'4.137 L/s'))
        change,=out['rewrites']
        self.assertEqual((change['start'],change['end'],change['normalized_start'],change['normalized_end']),
                         (31,41,31,40))
        self.assertEqual(change['proof']['lps'],{'num':4137,'den':1000})
        self.assertEqual(change['proof']['m3_s'],{'num':4137,'den':1000000})

    def test_time_and_volume_in_chinese(self):
        for item in (ORIGINAL,'每秒4.137升','每秒 ４．１３７ 升','每秒0.004137立方米',
                     '每分钟 248.22 升','每小时 14893.2 升','每小时14.8932立方米',
                     '每分钟0.24822立方米','每小时 14.8932 m³','每 分钟 248.220 L'):
            with self.subTest(item=item):
                out=self.confirmed('💧\r\n'+EXAMPLE.replace(ORIGINAL,item),'4.137')
                self.assertEqual(out['rewrites'][0]['grammar'],'zh_prefix')

    def test_english(self):
        for item in ('3.77 liters per second','3.770 litres per second','226.2 liters per minute',
                     '13572 L per hour','13.572 cubic meters per hour','0.2262 cubic metres per minute',
                     '0.00377 m³ per second','3.77 LITERS PER SECOND'):
            with self.subTest(item=item):
                out=self.confirmed(ENGLISH.replace('3.77 liters per second',item),'3.77')
                self.assertEqual(out['rewrites'][0]['grammar'],'en_per')
        self.confirmed('customer demand of 3.77 liters per second','3.77')
        self.confirmed(ENGLISH+' I have no tank size yet.','3.77')

    def test_unchanged_legacy_and_nonflow(self):
        for text in ('','Inspect a water treatment tank','Robot handoff of 3 packages',
                     'Water demand 4 L/s','Water delivery at 14.292 m³/h',
                     '请监测供水，每秒采样一次。','每分钟 10 个包裹','供水需求 4.137 升每秒',
                     '每秒监测水箱液位，容量 10000 升。','供水需求为4.137 升/秒。','每秒读取一个样本。'):
            with self.subTest(text=text):
                out=flow.resolve(text)
                self.assertEqual(out,dict(version='plantarena.flow_brief.v1',status='ready',original=text,
                                          normalized=text,rewrites=[]))

    def test_ambiguity_rating_and_conflicts(self):
        for text in ('泵的额定流量为每秒4.137升。','供水系统，水泵每秒4.137升。','泵需求为每秒4.137升。',
                     '供水需求每秒 4 至 5 升','供水需求每秒 4-5 升','供水需求每秒4e0升',
                     '供水需求每秒 4.137 升或5升','供水需求每秒 4.137 升/秒',
                     '供水用户需求为每秒约4.137升','用户需求为每秒 4.137 升左右','供水系统，需求为每秒-4.137升。',
                     '用户需求每秒 4.137 升，需求未知。','用户需求每秒 4.137 升，另需 2 L/s',
                     '用户需求每秒 4.137 升，或每小时 14.8932 立方米。','用户需求每秒 4.137 升。没有水泵。',
                     '供水无储水罐。用户需求每秒4.137升。','供水无需过滤器。用户需求每秒4.137升。',
                     'Water delivery: pump rated at 3.77 liters per second',
                     'Water delivery, pump design demand of 3.77 liters per second.',
                     'Water delivery via a 3.77 liters per second pump',
                     'Water delivery, not customer demand of 3.77 liters per second',
                     'Water delivery: customer demand of 3.77 liters per second or 4.11 L/s',
                     'Water delivery: customer demand of 3.77 liters per second per household.',
                     'Water delivery: customer demand of 3.77 liters per second. Customer demand unknown.',
                     'Water delivery: customer demand of 3.77 liters per second through 4 liters per second',
                     'Water delivery with no storage. Customer demand of 3.77 liters per second',
                     'No filtration. Customer demand of 3.77 litres per second',
                     'Customer demand of 3.77 liters per second. No pump.',
                     'Customer demand of 3,77 liters per second','Customer demand of 3.77e0 liters per second',
                     'Customer demand of .00377 cubic meters per second','Demand at most 3.77 liters per second',
                     'Customer demand of -3.77 liters per second','Customer demand of about 3.77 liters per second',
                     'Customer demand of 3.77 liters per second and another 3.77 liters per second'):
            with self.subTest(text=text):
                self.declined(text)

    def test_input_precision_and_limits(self):
        with localcontext() as ctx:
            ctx.prec=3
            for token,rate in [('每秒2升','2'),('每秒 6 升','6'),('每秒4.0000000001升','4.0000000001'),
                               ('每小时7.2立方米','2'),('每小时21.6立方米','6')]:
                self.confirmed(EXAMPLE.replace(ORIGINAL,token),rate)
        for token in ('每秒1.9999999999升','每秒6.0000000001升','每秒3.77000000001升',
                      '每小时14.293 立方米','每分钟 226.21 升','每秒0升','每秒'+('1'*1024)+'升'):
            with self.subTest(token=token):
                self.declined(EXAMPLE.replace(ORIGINAL,token))


class Integration(unittest.TestCase):
    def test_checked_study_approves_only_a_known_measurement(self):
        from sim.profile_demo import checked_study as checked
        self.assertEqual(checked.plan(dict(brief=EXAMPLE))['status'],'needs_input')
        for original,rate in [(EXAMPLE,'4.137'),(EXAMPLE.replace(ORIGINAL,'每分钟 248.22 升'),'4.137'),
                              (EXAMPLE.replace(ORIGINAL,'每小时 14.8932 立方米'),'4.137'),(ENGLISH,'3.77')]:
            with self.subTest(brief=original):
                normalized=flow.resolve(original)['normalized']
                plan=checked.plan(dict(brief=normalized,alternatives=True))
                self.assertEqual(plan['status'],'ready')
                self.assertEqual(checked.approved(plan),plan)
                self.assertEqual(plan['intake']['origins']['demand_lps'],'brief')
                self.assertEqual(plan['intake']['sensitivity'],{'capacity_m3':[8.,12.,16.]})
                self.assertEqual(len(plan['profiles']),3)
                for c in plan['intake']['candidates']:
                    self.assertEqual(c['flow']['lps'],rate)
                    self.assertEqual(checked.water.build_profile(c),plan['profiles'][c['key']])
                    self.assertEqual(c['profile']['brief'],normalized)
        a=flow.resolve(EXAMPLE)
        for change in [dict(capacity_m3=10.),dict(demand_lps=4.12),dict(service='handoff')]:
            self.assertNotEqual(checked.plan(dict(brief=a['normalized'],**change))['status'],'ready')
        b=flow.resolve('customer demand of 3.77 liters per second')
        self.assertEqual(checked.plan(dict(brief=b['normalized']))['status'],'needs_input')
        self.assertEqual(checked.plan(dict(brief=b['normalized'],service='delivery'))['status'],'ready')

    def test_legacy_equipment_and_service_controls_still_apply(self):
        from sim.profile_demo import checked_study as checked
        for brief in (ENGLISH+' The system has two pumps.',EXAMPLE+'两台泵并联。',EXAMPLE+'还要检测水质。',
                      ENGLISH+' Monitor chlorine.',ENGLISH+' Robot handoff.'):
            converted=flow.resolve(brief)
            if converted['status']=='ready':
                self.assertNotEqual(checked.plan(dict(brief=converted['normalized']))['status'],'ready')


if __name__=='__main__':
    unittest.main(verbosity=2)
