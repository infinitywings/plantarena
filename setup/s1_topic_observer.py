"""Passive ROS2 timing observer in the motion client's Pixi ABI, outside Kit."""
import json
from pathlib import Path
import sys
import time

import rclpy
from control_msgs.msg import JointTrajectoryControllerState
from rclpy.qos import qos_profile_sensor_data
from rosgraph_msgs.msg import Clock


def stamp(t):
    return t.sec*10**9+t.nanosec


def main(folder):
    rclpy.init()
    node=rclpy.create_node('s1_timing_observer')
    with (folder/'observer.jsonl').open('x',buffering=1) as file:
        def log(**event):
            event['received_ns']=time.time_ns()
            file.write(json.dumps(event,allow_nan=False)+'\n')
        def state(msg):
            log(state_ns=stamp(msg.header.stamp),joints=list(msg.joint_names),
                reference=list(msg.reference.positions),output=list(msg.output.positions))
        node.create_subscription(Clock,'/clock',lambda m:log(clock_ns=stamp(m.clock)),qos_profile_sensor_data)
        node.create_subscription(JointTrajectoryControllerState,'/arm_controller/controller_state',state,qos_profile_sensor_data)
        log(ready=True)
        rclpy.spin(node)


if __name__=='__main__':
    main(Path(sys.argv[1]))
