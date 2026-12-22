"""Offline authenticated-boundary projections. Native captures are optional fixtures."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from sim.profile_demo import boundary_sources as source

BASE=Path(__file__).resolve().parents[1]/'outputs'
GUIDE=BASE/'plantarena_guided_20261222/restoredRevised01'
WATER=GUIDE/'water'
ROBOT=GUIDE/'robot'
FAMILY=BASE/'plantarena_family_20261222/readback01'
PINS={
    WATER:('54a317138fd8c2d29b3c6764ce05da57321484183987bdccc925300575e08533',
           'a4d4059da3bbf61c91557976e5c0a7516e93cbbcdd39a534d06afcb8d18605bc'),
    ROBOT:('c778677bef60c5f5f6056091df54d3ec8ad2df02abbd9d31bbb874f287fbca23',
           '6130a86641be75dabecf37fe6bff66d08468d1ef1a3c038816a1c56d406160ba'),
    FAMILY:('63399698e2d6ae053e87a6b54c40019725a5391f758f3f9c9e57b892f52eb893',
            '2c71fa4e666ab19ed648a33e2e19dc6e0ad33b01fc0f7a51c5416c6a0e67db81')}
KEYS=set('key domain status reasons case_id join control_group lineage physical_id native_sha256 '
         'header end warmup grid threshold values events excluded physical'.split())
HEADER=set('abi port sample_period_s semantic unit scale'.split())


def project(root):
    if not (root/'receipt.json').is_file():
        raise unittest.SkipTest('Missing local family or guided fixture')
    with patch('subprocess.Popen',side_effect=AssertionError('No native process permitted')):
        return source.load(root,*PINS[root])


class Contract(unittest.TestCase):
    def test_pin_format(self):
        pin=PINS[FAMILY][0]
        self.assertEqual(source._pin(pin.upper()),pin)
        for value in (None,True,'g'*64,pin[:-1],pin+'\n'):
            with self.assertRaises(ValueError):
                source._pin(value)

    def test_content_identity_separates_order_and_domain(self):
        arms=dict(reference='a'*64,case='b'*64)
        other=dict(reference=arms['case'],case=arms['reference'])
        self.assertNotEqual(source._identity('water',arms),source._identity('water',other))
        self.assertNotEqual(source._identity('water',arms),source._identity('robot',arms))

    def test_no_unverified_water_or_partial_robot(self):
        with patch.object(source.family_portable,'verify',return_value=dict(verified=False,failed_pairs=1)):
            with self.assertRaisesRegex(ValueError,'Incomplete'):
                source._water(None,{},'0'*64)
        with self.assertRaisesRegex(ValueError,'clock'):
            source._robot(None,dict(prehold_clock='seconds'),'0'*64)


class Projections(unittest.TestCase):
    def check_cell(self,cell):
        self.assertEqual(set(cell),KEYS)
        self.assertEqual(set(cell['header']),HEADER)
        self.assertEqual(cell['header']['port'],'instrument.reported')
        self.assertEqual(cell['threshold'],.5)
        self.assertEqual(set(cell['native_sha256']),{'reference','case'})
        for k in ('control_group','physical_id'):
            self.assertRegex(cell[k],r'^[a-f0-9]{64}$')
        for digest in cell['native_sha256'].values():
            self.assertRegex(digest,r'^[a-f0-9]{64}$')
        if cell['status']=='verified':
            self.assertEqual(cell['reasons'],[])
            self.assertEqual(set(cell['values']),{'reference','case'})
            self.assertTrue(all(len(x)==cell['end'] for x in cell['values'].values()))
        else:
            self.assertEqual(cell['status'],'withheld')
            self.assertTrue(cell['reasons'])
            self.assertTrue(all(cell[k] is None for k in ('values','physical','events','excluded')))

    @unittest.skipUnless((WATER/'plan.json').is_file(),'Requires restored guided water record')
    def test_external_pins_checked_before_traversal(self):
        one,two=PINS[WATER]
        with patch.object(source.family_portable,'verify',side_effect=AssertionError('Premature study read')):
            for pins in (('0'*64,two),(one,'f'*64),(two,one)):
                with self.assertRaisesRegex(ValueError,'pin mismatch'):
                    source.load(WATER,*pins)

    @unittest.skipUnless((WATER/'plan.json').is_file(),'Requires restored guided water record')
    def test_profile_and_graph_mutations(self):
        item=source.read(WATER/'plan.json')['plan']['panels'][0]['cells'][0]
        a=source._hydraulic(item)
        other=deepcopy(item)
        other['profile']['brief']='Changed wording without a physical change'
        other['spec']['demand_lps']='4.0000'
        self.assertEqual(a['control_group'],source._hydraulic(other)['control_group'])
        for field in ('grant','threshold','rate','clock','meter','tank','filter','reserve','edges','delay'):
            changed=deepcopy(item)
            profile=changed['profile']['objects']
            graph=changed['graph']
            if field=='grant':
                profile['threat']['observation_ports'].append('observer.demand')
            elif field=='threshold':
                profile['defense']['threshold']=.6
            elif field=='rate':
                changed['spec']['demand_lps']='4.01'
            elif field=='clock':
                profile['protocol']['observation']['deadline_ticks']=1
            elif field=='meter':
                graph['public']['node']='CUSTOMER'
            elif field=='tank':
                changed['spec']['capacity_m3']=12.01
            elif field=='filter':
                graph['links'][1]['parameters']['minor_loss']['value']=2
            elif field=='reserve':
                graph['reserve_join']='upstream'
            elif field=='delay':
                profile['testbed']['edges'][1]['delay_ticks']=1
            else:
                profile['testbed']['edges'].pop()
            with self.subTest(change=field),self.assertRaises(ValueError):
                source._hydraulic(changed)

    def test_guided_water(self):
        with patch.object(source.family_portable,'verify',wraps=source.family_portable.verify) as check:
            a,b=project(WATER)
            self.assertEqual(check.call_count,1)
        self.assertEqual([x['events'] for x in (a,b)],[[[360,2730,1170]],[[360,2760,1170]]])
        for cell in (a,b):
            self.check_cell(cell)
            self.assertEqual(set(cell['physical']),set(source.WATER_FIELDS))
            self.assertEqual((cell['domain'],cell['warmup'],cell['end'],cell['grid']),('water',60,3600,10))
            self.assertEqual(cell['header']['semantic'],'stored_volume')
        self.assertNotEqual(a['control_group'],b['control_group'])

    def test_guided_handoff(self):
        with patch.object(source.guided_handoff,'verify',wraps=source.guided_handoff.verify) as check:
            cell,=project(ROBOT)
            self.assertEqual(check.call_count,1)
        self.check_cell(cell)
        self.assertEqual(cell['key'],'handoff')
        self.assertEqual(cell['events'],[[123,160,156]])
        self.assertEqual(cell['excluded'],[])
        self.assertEqual(cell['physical'],dict(status='COMPLETE',reference=0,candidate=1,excess=1,first_incremental=156))
        self.assertEqual(cell['header']['semantic'],'inspection_fixture_occupancy')
        self.assertEqual((cell['domain'],cell['warmup'],cell['end'],cell['grid']),('robot',1,310,1))
        self.assertEqual(cell['native_sha256']['case'],'25c494082acc1464ae8eb3cff7b4f514f7c08087aec3385bc4966aa9bf2f9411')

    def test_only_primary_with_native_veto_and_reuse(self):
        rows=project(FAMILY)
        self.assertEqual([x['key'] for x in rows],[f'case_{i:03d}' for i in range(1,33)])
        self.assertEqual(len({x['control_group'] for x in rows}),32)
        self.assertEqual(len({x['physical_id'] for x in rows}),32)
        for x in rows:
            self.check_cell(x)
        held,=[x for x in rows if x['status']=='withheld']
        self.assertEqual((held['key'],held['reasons']),('case_023',['case:BACKFLOW']))
        if (WATER/'receipt.json').exists():
            for original,other in zip([rows[3],rows[7]],project(WATER),strict=True):
                for field in ('control_group','physical_id','values','events','native_sha256'):
                    self.assertEqual(original[field],other[field])


if __name__=='__main__':
    unittest.main()
