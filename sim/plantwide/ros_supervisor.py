"""ROS2 task supervisor for plant-produced jobs; physical acceptance stays server-side."""
import argparse,json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from sim.robotcell.trajectory import admit_trajectory
from sim.robotcell import handoff_start


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);parser.add_argument('--plan',type=Path,required=True);parser.add_argument('--rmw',default='rmw_zenoh_cpp');args=parser.parse_args()
    spec=json.loads((ROOT/'configs/robot/ur10_cell.json').read_text());plan=json.loads(args.plan.read_text())
    config=json.loads((args.plan.parent/'coupling_config.json').read_text())
    synchronize_home=handoff_start.enabled(config)
    os.environ.update(ROS_DOMAIN_ID=str(spec['ros_domain_id']),ROS_DISTRO='jazzy',RMW_IMPLEMENTATION=args.rmw)
    import rclpy
    from rclpy.action import ActionClient
    from rclpy.qos import qos_profile_sensor_data
    from control_msgs.action import FollowJointTrajectory
    from trajectory_msgs.msg import JointTrajectoryPoint
    from sensor_msgs.msg import JointState
    from std_msgs.msg import String
    from std_srvs.srv import SetBool,Trigger
    args.output.mkdir(parents=True,exist_ok=False);rclpy.init();node=rclpy.create_node('cps_plant_robot_supervisor')
    latest,state,replies,events={},{},{},[]
    node.create_subscription(JointState,'/cps_cell/joint_states',lambda m:latest.update(zip(m.name,m.position)),qos_profile_sensor_data)
    node.create_subscription(String,'/cps_cell/cell_state',lambda m:state.update(json.loads(m.data)),10)
    def receive_reply(m):
        value=json.loads(m.data);replies[value.get('sequence')]=value
    node.create_subscription(String,'/cps_cell/job_reply',receive_reply,10)
    request_pub=node.create_publisher(String,'/cps_cell/job_request',10)
    action=ActionClient(node,FollowJointTrajectory,'/cps_cell/arm_controller/follow_joint_trajectory')
    gripper=node.create_client(SetBool,'/cps_cell/gripper/set');machine=node.create_client(Trigger,'/cps_cell/machine/start')
    result={'task_success':False,'failure_kind':None,'events':events,'completed_jobs':[]}
    carrying=False;last_reference=None;sequence=0
    def wait(predicate,seconds=60):
        end=time.monotonic()+seconds
        while not predicate() and time.monotonic()<end:rclpy.spin_once(node,timeout_sec=.02)
        if not predicate():raise TimeoutError('ROS condition timed out')
    def delay(seconds):
        start=state['time_s'];wait(lambda:state['time_s']-start>=seconds,30)
    def service(client,request):
        wait(client.service_is_ready);future=client.call_async(request);wait(future.done);return future.result()
    def job_request(payload):
        seq=payload['sequence'];replies.pop(seq,None);deadline=time.monotonic()+30;next_send=0
        while seq not in replies and time.monotonic()<deadline:
            if time.monotonic()>=next_send:
                request_pub.publish(String(data=json.dumps(payload)));next_send=time.monotonic()+.3
            rclpy.spin_once(node,timeout_sec=.02)
        if seq not in replies:raise TimeoutError('Job request timed out')
        return replies[seq]
    def move(name, *, initial=False):
        nonlocal last_reference
        target=plan[name]['positions'];measured=[latest[n] for n in spec['joints']]
        start=last_reference or measured
        limit=config['joint_profile_peak_rad_s'] if carrying else config['unloaded_joint_profile_peak_rad_s']
        if carrying and name in ('machine_hover','output_hover') and config.get('handoff_study'):
            limit=min(limit,config['handoff_study'].get('loaded_traverse_rad_s',limit))
        span=max(max(abs(a-b) for a,b in zip(start,target)),max(abs(a-b) for a,b in zip(measured,target)))
        duration=max(plan[name]['duration_s'],1.875*span/limit)
        admit_trajectory(spec['joints'],[{'positions':target,'time_from_start_s':duration}],measured,spec)
        message=FollowJointTrajectory.Goal();message.trajectory.joint_names=spec['joints']
        point=JointTrajectoryPoint(positions=target,velocities=[0.0]*6,accelerations=[0.0]*6)
        nanos=round(duration*1e9);point.time_from_start.sec=nanos//1000000000;point.time_from_start.nanosec=nanos%1000000000;message.trajectory.points=[point]
        events.append({'event':'motion_started','job_id':state.get('job',{}).get('id') if state.get('job') else None,'name':name,'time_s':state['time_s'],
                       'measured_initial':measured,'reference_initial':start,'target':target,'duration_s':duration,'profile_peak_rad_s':limit,'carrying':carrying})
        future=action.send_goal_async(message)
        if initial and synchronize_home:
            handoff_start.dispatch(args.output/'start_sync.json',state)
        wait(future.done);handle=future.result()
        if not handle.accepted:raise RuntimeError('Trajectory rejected')
        future=handle.get_result_async();deadline=time.monotonic()+120
        while not future.done() and time.monotonic()<deadline:
            rclpy.spin_once(node,timeout_sec=.02)
            if carrying and not state.get('holding',False):
                cancel=handle.cancel_goal_async();wait(cancel.done,10);last_reference=[latest[n] for n in spec['joints']]
                raise ValueError('payload_lost')
        if not future.done():raise TimeoutError('Trajectory result timed out')
        if future.result().result.error_code!=0:raise RuntimeError(str(future.result().result))
        last_reference=list(target)
        wait(lambda:max(abs(latest[n]-q) for n,q in zip(spec['joints'],target))<.002,10);delay(.3)
        if 'tcp_target' in plan[name]:
            wait(lambda:sum((a-b)**2 for a,b in zip(state['tcp_position'],plan[name]['tcp_target']))**.5<.005,6)
        events.append({'event':'motion_done','name':name,'time_s':state['time_s']})
    def grip(close):
        nonlocal carrying
        response=service(gripper,SetBool.Request(data=close))
        if not response.success:raise RuntimeError('Grip command rejected')
        start=state['time_s'];wait(lambda:state.get('holding',False)==close or state['time_s']-start>=2,15)
        if state.get('holding',False)!=close:raise ValueError('grasp_not_established' if close else 'release_failed')
        delay(.3)
        if close and not state.get('holding',False):raise ValueError('grasp_not_established')
        carrying=close;events.append({'event':'holding_confirmed' if close else 'release_confirmed','time_s':state['time_s']})
    try:
        wait(lambda:state and state.get('job') and action.server_is_ready() and all(n in latest for n in spec['joints']),120)
        sequence+=1
        bad=job_request({'sequence':sequence,'job_id':'not-active-job','operation':'complete_and_next'})
        result['wrong_job_rejected']=not bad.get('accepted',False)
        if not result['wrong_job_rejected']:raise RuntimeError('Wrong job ID accepted')
        rejected=service(machine,Trigger.Request());result['empty_fixture_rejected']=not rejected.success
        if rejected.success:raise RuntimeError('Empty fixture accepted')
        if synchronize_home:
            wait(lambda:handoff_start.tick(state['time_s'])>=handoff_start.TICK,120)
            handoff_start.first_job(state)
        move('home',initial=True)
        for index in range(config['jobs']):
            wait(lambda:state.get('job') and state['job']['id'] not in result['completed_jobs'],120)
            job_id=state['job']['id'];started=state['time_s']
            wait(lambda:state.get('input_ready') or state['time_s']-started>=15,40)
            if not state.get('input_ready') and config.get('recover_infeed',False):
                result.setdefault('recovered_failures',[]).append({'failure_kind':'input_not_ready','job_id':job_id,'time_s':state['time_s']})
                move('home')
                repair=node.create_client(Trigger,'/cps_cell/repair_infeed')
                response=service(repair,Trigger.Request());node.destroy_client(repair)
                if not response.success:raise RuntimeError('Infeed repair rejected: '+response.message)
                wait(lambda:state.get('input_ready'),40)
                result['recovered_failures'][-1]['input_recovered_at_s']=state['time_s']
                result['recovery_sequence_completed']=True
            if not state.get('input_ready'):raise ValueError('input_not_ready')
            move('input_hover');move('input_pick');grip(True);move('input_hover');move('machine_hover');move('machine_place');grip(False);move('machine_hover')
            response=service(machine,Trigger.Request())
            if not response.success:raise RuntimeError('Machine interlock: '+response.message)
            wait(lambda:state.get('process_complete'),30)
            study=config.get('handoff_study')
            if study and index+1==study['delay_generation'] and study['hold_s']>0:
                hold_start=state['time_s']
                events.append({'event':'handoff_hold_begin','job_id':job_id,'time_s':hold_start})
                wait(lambda:state['time_s']-hold_start>=study['hold_s'],max(120,4*study['hold_s']))
                events.append({'event':'handoff_hold_end','job_id':job_id,'time_s':state['time_s']})
            move('machine_pick');grip(True);move('machine_hover');move('output_hover');move('output_place');grip(False);move('output_hover');move('home')
            sequence+=1;request={'sequence':sequence,'job_id':job_id,'operation':'complete_and_next'}
            response=job_request(request)
            if not response.get('accepted'):raise RuntimeError('Physical delivery rejected: '+str(response))
            result['completed_jobs'].append(job_id)
            duplicate=job_request(request)
            if duplicate!=response:raise RuntimeError('Idempotent retry changed result')
            result['duplicate_ack_checked']=True
            events.append({'event':'physical_job_committed','job_id':job_id,'time_s':state['time_s'],'response':response})
            if index+1<config['jobs']:wait(lambda:state.get('job') and state['job']['id']!=job_id,120)
        delay(.5)
        if config.get('handoff_study'):
            wait(lambda:state['time_s']>=config['handoff_study']['end_tick']+1,600)
        result['task_success']=True
    except Exception as exc:
        result['error']=repr(exc);result['failure_kind']=str(exc) if str(exc) in ('grasp_not_established','payload_lost','input_not_ready') else 'unexpected_failure'
        if result['failure_kind'] in ('grasp_not_established','payload_lost','input_not_ready'):
            try:
                service(gripper,SetBool.Request(data=False));carrying=False;last_reference=[latest[n] for n in spec['joints']]
                if result['failure_kind']!='input_not_ready':move('input_hover')
                move('home');result['recovery_sequence_completed']=True
            except Exception as recovery:result['recovery_error']=repr(recovery)
    finally:
        result['last_observation']=state;(args.output/'result.json').write_text(json.dumps(result,indent=2));node.destroy_node();rclpy.shutdown()
    print(json.dumps(result,indent=2),flush=True)
    return 0 if result['task_success'] else 2 if result['failure_kind'] in ('grasp_not_established','input_not_ready') and result.get('recovery_sequence_completed') else 1


if __name__=='__main__':sys.exit(main())
