"""Structural admission and native graph construction. No hydraulic solve."""
from copy import deepcopy
import unittest

from sim.profile_demo import water_structure as graph
from sim.profile_demo import study_fairness as reader


class CheckedReserve(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.brief='Monitor water delivery from a 10,000 L tank with demand 3.97 L/s'
        cls.approved=graph.intake.resolve(cls.brief,layout='level-guard')
        cls.source=deepcopy(cls.approved)
        cls.a=graph.describe(cls.approved,'upstream')
        cls.b=graph.describe(cls.approved,'downstream')

    def test_direction_and_ancestry(self):
        left=graph.project(self.approved,self.a)
        right=graph.project(self.approved,self.b)
        self.assertEqual(self.approved,self.source)
        keys=[]
        for profile in (left,right):
            self.assertEqual(profile['brief'],self.brief)
            self.assertEqual(profile['objects']['testbed']['lineage_root'],'water.split_storage@0.3.0')
            keys.append(reader.design_ids(profile['objects'],True))
        self.assertNotEqual(keys[0]['family'],keys[1]['family'])
        self.assertNotEqual(keys[0]['physical'],keys[1]['physical'])
        self.assertEqual(keys[0]['observation'],keys[1]['observation'])
        self.assertEqual(keys[0]['defense'],keys[1]['defense'])
        original=reader.design_ids(self.source['candidates'][0]['profile']['objects'],True)
        self.assertEqual(keys[1]['family'],original['family'])
        self.assertEqual(left['objects']['defense'],right['objects']['defense'])

    def test_node_order(self):
        g=deepcopy(self.a)
        g['nodes'].reverse()
        g['links'].reverse()
        self.assertEqual(graph.validate(self.approved,g),self.a)
        self.assertEqual(graph.project(self.approved,g),graph.project(self.approved,self.a))

    def test_native_links(self):
        for g,last in [(self.a,'PUMP_OUT'),(self.b,'MANIFOLD')]:
            net=graph.network(self.approved,g,True)
            self.assertEqual(set(net.link_name_list),{link['id'] for link in g['links']})
            for link in g['links']:
                obj=net.get_link(link['id'])
                self.assertEqual((obj.start_node_name,obj.end_node_name),(link['from'],link['to']))
                if link['kind']!='pump':
                    self.assertEqual(bool(obj.check_valve),link['kind']=='check_pipe')
            self.assertEqual(net.get_link('RESERVE_PIPE').end_node_name,last)
            self.assertEqual(net.get_node('CUSTOMER').base_demand,.00397)
            self.assertEqual(set(net.control_name_list),{'open_level','close_level','pump_360','pump_1800'})
            self.assertEqual(set(graph.network(self.approved,g,False).control_name_list),{'open_level','close_level'})

    def test_bad_layout(self):
        for join in ('','before','unknown','either','UPSTREAM',None,True,['downstream']):
            with self.assertRaises(ValueError):
                graph.describe(self.approved,join)
        for record in [
                graph.intake.resolve(self.brief,layout='original'),
                graph.intake.resolve('Water delivery, pump and tank',layout='level-guard',alternatives=True),
                graph.intake.resolve('Water delivery from upstream reserve',layout='level-guard'),
                graph.intake.resolve('Water delivery with an additional filter',layout='level-guard')]:
            with self.assertRaises(ValueError):
                graph.describe(record,'upstream')

    def test_malformed_parameters_and_permits(self):
        for route,bad in [
            (('nodes',3,'parameters','demand','unit'),'L/s'),
            (('nodes',4,'parameters','capacity','value'),True),
            (('nodes',4,'parameters','initial_fraction','value'),1.2),
            (('nodes',3,'kind'),'reservoir'),
            (('links',2,'unit'),'kg/s'),
            (('links',1,'parameters','diameter','unit'),'cm'),
            (('links',0,'parameters','curve',0,'head','value'),-1.),
            (('control','case_off_s'),[359,1800]),
            (('control','open_level','value'),4.0),
            (('control','sensor'),'MANIFOLD'),
            (('solver','step_s'),True),
            (('solver','required_pressure','value'),0.),
            (('public','node'),'CUSTOMER'),
            (('public','period_s'),10),
            (('judge','unit'),'l/s'),
            (('lineage_root',),'unseen'),
        ]:
            with self.subTest(route=route):
                g=deepcopy(self.a)
                target=g
                for step in route[:-1]:
                    target=target[step]
                target[route[-1]]=bad
                with self.assertRaises(ValueError):
                    graph.validate(self.approved,g)
        with self.assertRaises(ValueError):
            graph.network(self.approved,self.a,1)

    def test_missing_paths_and_ambiguous_slots(self):
        for index,field,value in [
            (0,'to','SOURCE'),(0,'to','MANIFOLD'),(0,'to','CUSTOMER'),(0,'from','RESERVE'),
            (1,'from','ENTRY'),(1,'to','RESERVE'),(1,'from','UNKNOWN'),
            (2,'from','PUMP_OUT'),(3,'kind','pipe'),(3,'to','MANIFOLD'),(3,'from','ENTRY'),
            (4,'to','ENTRY'),(5,'to','BUFFER'),(6,'kind','pipe'),(6,'to','CUSTOMER')]:
            with self.subTest(index=index,field=field):
                g=deepcopy(self.a)
                g['links'][index][field]=value
                with self.assertRaises(ValueError):
                    graph.validate(self.approved,g)
        for group in ['nodes','links']:
            g=deepcopy(self.b)
            g[group].append(deepcopy(g[group][0]))
            with self.assertRaises(ValueError):
                graph.validate(self.approved,g)
            g[group].pop()
            g[group].pop()
            with self.assertRaises(ValueError):
                graph.validate(self.approved,g)
        g=deepcopy(self.b)
        g['links'][1]['new_pipe']='hidden'
        with self.assertRaises(ValueError):
            graph.validate(self.approved,g)

    def test_approved_record_cannot_change(self):
        bad=deepcopy(self.approved)
        bad['candidates'][0]['profile']['objects']['testbed']['ports'][0]['unit']='kg/s'
        with self.assertRaises(ValueError):
            graph.describe(bad,'upstream')
        with self.assertRaises(ValueError):
            graph.validate(graph.intake.resolve(self.brief.replace('3.97','3.99'),layout='level-guard'),self.a)


if __name__=='__main__':
    unittest.main(verbosity=2)
