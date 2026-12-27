"""Adversarial checks for offline package continuity, contact forces and clocks."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'setup'))
import review_plant_handoff as robot
import review_plant_proof as proof


def data(owner, left=5., right=5., support=0.):
    forces={'ROBOT_JAW_MINUS':[0.,0.,left],'ROBOT_JAW_PLUS':[0.,0.,right]}
    if not left and not right:
        forces.clear()
    if support:
        forces['Q502']=[0.,0.,support]
    row=dict(body_path='/World/Bodies/A000',position_world_m=[0.,0.,0.],handling_contact_forces_N=forces,
             support_forces_N={'PICK_A':[0.,0.,10.]} if owner=='PICK_A' else {})
    return dict(robot=dict(jaws_closed=bool(left and right)),bodies={'A000':row},
                physical_owners={'A000':dict(owner=owner,body_path=row['body_path'])},
                body_masses_kg={'A000':1.1})


class Transfer(unittest.TestCase):
    def setUp(self):
        self.pick=robot.Pick('A000',.1,1.)
        self.pick.update(1,data('PICK_A'))
        self.leg=data('transit:physical_robot_pick_A000')

    def test_supported(self):
        rows=[self.leg,data('ROBOT'),data('ROBOT',support=9.),data('ROBOT',0.,0.,11.),
              data('Q502',0.,0.,10.)]
        for i,r in enumerate(rows,2):
            self.pick.update(i,r)
        result=self.pick.result()
        self.assertEqual((result['first_lift'],result['first_table_force'],result['table_owner']),(2,4,6))

    def test_gap_before_transit(self):
        row=data('PICK_A',left=0.)
        row['bodies']['A000']['support_forces_N']={}
        with self.assertRaises(ValueError):
            self.pick.update(2,row)

    def test_missing_second_contact(self):
        self.pick.update(2,self.leg)
        with self.assertRaises(ValueError):
            self.pick.update(3,data('ROBOT',right=0.))

    def test_release_before_table(self):
        self.pick.update(2,self.leg)
        self.pick.update(3,data('ROBOT'))
        with self.assertRaises(ValueError):
            self.pick.update(4,data('ROBOT',0.,0.))

    def test_precontact_relabel(self):
        self.pick.update(2,self.leg)
        changed=data('ROBOT')
        changed['bodies']['A000']['body_path']='/World/Bodies/B000'
        with self.assertRaises(ValueError):
            self.pick.update(3,changed)

    def test_missing_load(self):
        self.leg['body_masses_kg']['A000']=.1
        with self.assertRaises(ValueError):
            self.pick.update(2,self.leg)

    def test_raw_geometry(self):
        b=dict(p=[1.,1.,.84],q=[1.,0.,0.,0.])
        lid=dict(p=[1.,1.,.8791],q=[1.,0.,0.,0.])
        package=dict(body_size_m=[.16,.12,.08],lid_size_m=[.167,.127,.003],lid_membrane_m=.0006)
        z,gap=proof.geometry(b,lid,package)
        self.assertAlmostEqual(z,.0391)
        self.assertAlmostEqual(gap,0.)
        lid['p'][2]+=.00063
        z2,gap2=proof.geometry(b,lid,package)
        self.assertGreater(z2-z,.0005)
        self.assertAlmostEqual(gap2,.00063)

    def test_joint_command_requires_actual_output(self):
        zero=[0.]*6
        sample=dict(before=zero,after=zero,post=zero,q=zero,reference=zero,token='home')
        cmd=dict(target=zero,reference=zero,token='home')
        body=dict(robot=dict(joint_targets=zero,joints=zero,ros2_reference_targets=zero))
        guard=dict(error_rad={k:0. for k in ('render','target','interface','physics')})
        self.assertEqual(robot.joint(sample,cmd,guard,body,dict(output=zero),zero),0.)
        with self.assertRaises(ValueError):
            robot.joint(sample,cmd,guard,body,dict(output=[1e-4]+zero[1:]),zero)


if __name__=='__main__':
    unittest.main()
