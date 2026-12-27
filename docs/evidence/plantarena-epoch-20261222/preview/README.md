# Startup gate liveness check before the eight-arm comparison

This is an offline control for the existing registration. Nothing in the native launcher, historical evidence, comparison criteria or registered campaign was changed. No ROS2, controller manager, renderer, simulator or detector was started.

## Finding

A late client can miss the last available joint update while simulation time is paused at tick 721. This is a possible timeout, not an observed failure of the registered run. The precheck found no deterministic missing path, mismatched registration or inevitable deadlock.

The original selection has 56 native source files and eight helper files. Their hashes matched the existing registration, as did all eight arm configurations. The configured Pixi executable and manifest, local router/session templates, controller manager executable and pilot Python were present. These path checks say nothing about process readiness.

## Control and callbacks

1. The launcher waits for the external controller's ready file before spawning the client. The external control process writes that file after activating the joint-state broadcaster and the arm controller. See setup/run_robotcell.py lines 131–147 and sim/robotcell/external_control.py lines 75–80.
2. The client requires a job, a ready action server and one complete vector across the six joints. Its JointState subscription uses sensor-data QoS. It does not establish a separate initial state snapshot. See sim/plantwide/ros_supervisor.py lines 24–26 and 93–104.
3. The simulator checks the gate after the physics update and physical cell step. During the wait it spins callbacks and can republish the measured cell state. It does not publish another joint sample from JointTopicBridge.step or advance simulation time. See sim/robotcell/isaac_server.py lines 194–208 and sim/robotcell/handoff_start.py lines 69–108.
4. With no joint update delivered to the client, the client cannot reach its wrong-job check, fixture check or initial HOME. Gate-side controller and hardware messages do not demonstrate delivery of client feedback. A message already queued for the client can still arrive during this pause.
5. Neither rejection requires physics integration. The invalid job ID is rejected synchronously by the subscription callback and JobProtocol, before physical completion. The machine trigger samples the current pose and rejects an empty fixture synchronously. Both can run through the existing spin loop. Discovery and response delivery still require functioning middleware. See sim/plantwide/robot_coupling.py lines 52–64 and 116–120, sim/plantwide/job_protocol.py, and sim/robotcell/tending.py lines 142–152.

An even later external controller activation could also depend on new /clock messages. This is a separate hypothetical path, with no example in the 66 historical arms. There is no evidence here that a controller manager will always be stranded at the gate.

## Deterministic controls

The [preview script](preview_gate.py) runs the registered gate and JobProtocol with a modeled client and virtual monotonic clock. No native receipt is produced. Its files are labeled and isolated under control01. The first test intentionally omits delivery of the client's joint message even though current server controller and command samples exist.

| Synthetic condition | Result | Modeled wall time | Physics steps while waiting |
| --- | --- | ---: | ---: |
| Missing client joint sample | Expected timeout | 120 s | 0 |
| Joint vector already received | HOME dispatch acknowledged | 0.13 s | 0 |
| Joint vector queued at pause | HOME dispatch acknowledged | 0.32 s | 0 |
| No activated controller | Expected timeout | 120 s | 0 |

The two successful controls acknowledge dispatch only. Controller acceptance, trajectory execution and physical transfer are not simulated. Wall values are deterministic test-clock readings. They are not native performance estimates.

## Historical feasibility

The script bound the 33-pair timing panel and readiness panel to the historical calendar index, then checked original controller, command, applied-target, job protocol, client and empty-interlock files against pinned manifest hashes. Across 66 archived arms, the latest first command arrived at tick 624, latest first applied target at 626 and latest first controller state at 657. Every arm had all three at least 64 ticks before the proposed gate. In 65 arms the margin was at least 240 ticks. This is server-side evidence only. It does not date the client's first successful subscription.

The empty-fixture rejection was recorded before the gate in 56 arms, at the gate in one and later in nine. HOME was reported before the gate in 56, at the gate in three and later in seven. In 53 arms the prior server rejection carried a timestamp one to three ticks *later* than the subsequent HOME event. The client logs the most recent cell observation, which can be older than server time. An ordinary HOME timestamp is not a synchronized dispatch. For the four matched seed-203, three-package, six-second-hold arms, the empty-fixture rejection was recorded by tick 712.

Two additional readback caveats are relevant. The command-age check uses receipt time for a joint command and source simulation stamp for the controller state. The hardware message timestamp can be on a different clock, so this is not an end-to-end command-age guarantee. The registered handoff reader also does not independently compare the two initial rejection flags or their raw request logs. The running supervisor rejects unexpected acceptance, and the saved files permit a separate later check. No default criteria were changed.

## Smallest prospective mitigation

For a future registration, require proof of client readiness while physics is still advancing. One option is a client receipt identifying the job and six actual joint observations, an available action server and both successful rejection checks. If this proof has not arrived by a predeclared cutoff, reject the attempt and preserve the timing evidence. This converts a long wait into an explicit readiness failure without changing the dispatch tick. A later gate should be chosen only with new registration and appropriate controls.

To allow a genuinely late client within the same pause, offer a narrowly scoped initial snapshot request from the simulator containing the six measured joints at that same tick and the job identity. A client can use it only before HOME. Validate clock, identity, names, finite positions and hardware freshness, and preserve it as distinct from the controller broadcaster stream. Repeating just the job state is insufficient. No snapshot, fallback or timing change was introduced into the queued run.

The [summary](control01/summary.json) and [historical table](control01/historical.json) are local verification records. Run the following from the checkout using a new child name to preserve the earlier controls.

~~~powershell
python -I -S -B outputs/plantarena_schedule_20261222/preview/preview_gate.py control02
~~~
