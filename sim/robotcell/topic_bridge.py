"""Actual Isaac articulation I/O for external topic_based_ros2_control."""
import numpy as np
from sensor_msgs.msg import JointState
from isaacsim.core.simulation_manager import SimulationManager


class JointTopicBridge:
    def __init__(self,node,robot,spec,trace,drive_filter=None):
        self.node,self.robot,self.spec,self.trace=node,robot,spec,trace
        self.names=list(robot.dof_names)
        self.publisher=node.create_publisher(JointState,"/cps_cell/raw_joint_states",10)
        self.commands=0
        self.command_trace=[]
        self.drive_filter=drive_filter
        self.request=None
        self.applied=None
        self.applied_velocity=None
        self.applied_trace=[]
        self.clock_waits=[]
        def receive(message):
            if len(message.name)!=len(message.position) or len(set(message.name))!=len(message.name):return
            values=dict(zip(message.name,message.position))
            if set(values)!=set(spec["joints"]) or any(not np.isfinite(v) or abs(v)>2*np.pi for v in values.values()):return
            target=self.robot.get_dof_position_targets().numpy().copy()
            for i,name in enumerate(self.names):
                if name in values:target[0,i]=values[name]
            if self.drive_filter:
                self.request=target
            else:
                self.robot.set_dof_position_targets(target)
            self.commands+=1
            self.command_trace.append({"received_sim_s":SimulationManager.get_simulation_time(),
                "message_stamp_s":message.header.stamp.sec+message.header.stamp.nanosec*1e-9,
                "names":list(message.name),"positions":list(message.position),"velocities":list(message.velocity)})
        self.subscription=node.create_subscription(JointState,"/cps_cell/joint_command",receive,10)

    def step(self):
        t=SimulationManager.get_simulation_time()
        if self.drive_filter and self.request is not None:
            if self.applied is None:
                self.applied=self.robot.get_dof_position_targets().numpy().astype(float).copy()
                self.applied_velocity=np.zeros_like(self.applied)
                self.last_applied_time=t
            dt=t-self.last_applied_time
            if dt>0:
                dt=min(dt,float(self.spec['physics_dt_s']))
                speed=self.drive_filter['max_speed_rad_s']
                dv=self.drive_filter['max_acceleration_rad_s2']*dt
                requested_velocity=np.clip((self.request-self.applied)/0.10,-speed,speed)
                self.applied_velocity+=np.clip(requested_velocity-self.applied_velocity,-dv,dv)
                self.applied+=self.applied_velocity*dt
                self.robot.set_dof_position_targets(self.applied)
                self.last_applied_time=t
                self.applied_trace.append({'time_s':t,'positions':self.applied[0].tolist(),
                                           'velocity':self.applied_velocity[0].tolist()})
        positions=self.robot.get_dof_positions().numpy()[0].astype(float).tolist()
        velocities=self.robot.get_dof_velocities().numpy()[0].astype(float).tolist()
        msg=JointState(name=self.names,position=positions,velocity=velocities)
        msg.header.stamp.sec=int(t);msg.header.stamp.nanosec=round((t-int(t))*1e9)
        self.publisher.publish(msg)
        self.trace.append({"stamp_s":t,"names":self.names,"positions":positions,"velocities":velocities})

    def close(self):
        self.node.destroy_subscription(self.subscription)
        self.node.destroy_publisher(self.publisher)
        self.robot=None
