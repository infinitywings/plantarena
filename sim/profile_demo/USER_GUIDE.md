# Evaluate your own detector on water delivery or robot handoff

For a single command that builds the plan, runs both arms and checks the results, see the [study guide](STUDY_GUIDE.md). It also compares alternative completions of an incomplete water brief. The original pilot commands below retain their own backend defaults.

Start in the PlantArena checkout. The walkthrough uses Python 3.12, Node 22+ and a local detector module you own or trust. You do not need a cloud account, Isaac Sim, Qwen, or a paid process simulator for this pilot. Water runs use the WNTR-distributed EPANET 2.2 engine. The detector runs as its own subprocess. This workflow is designed for a scientist running their own code on their own computer. An internet-facing submission service would need OS isolation and separate evaluator storage.

For a fresh robot loading simulation, pass `--backend isaac-ros2` to `prepare` and check that its ready response names Isaac Sim and ROS2. Omitting the backend selects the archived Q502 fixture even if the brief mentions Isaac. See [the live robot walkthrough](#run-a-fresh-isaac-sim-and-ros2-machine-tending-campaign). For a pump and buffer, start with the water walkthrough below. Both use the same passive detector contract.

## First water run on this Windows machine

Open PowerShell in `D:\CPS`. These variables select the already tested environment:

```powershell
$py = 'D:/CPS/outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$env:PLANTARENA_NODE = (Get-Command node.exe -ErrorAction Stop).Source  # Select Node 22+ on PATH
$demo = 'outputs/profile_demo/my_water_study'
New-Item -ItemType Directory -Path $demo
Copy-Item sim/profile_demo/example_user_detector.py "$demo/my_detector.py"

& $py -m sim.profile_demo.pilot prepare --brief '一台泵和一个清水池，想做异常检测' --ask --output "$demo/water.json"
```

At the prompt enter **delivery** for a quantity study. For unattended use, replace `--ask` with `--service delivery`. Both water walkthroughs use the default alarm threshold of 0.5. The ready response prints its value and origin. Choose a different threshold with `--threshold` before running the detector. Inspect the printed assumptions and the generated JSON before continuing.

```powershell
& $py -m sim.profile_demo.pilot run --profile "$demo/water.json" --detector "$demo/my_detector.py" --output "$demo/pair"
& $py -m sim.profile_demo.pilot verify "$demo/pair"
```

A completed run prints the paired service deficit, clean alarm fraction, and case detection count. `evaluation.json` includes alarm starts, event matches, leads, eligibility reasons and scope. Lead is in seconds in this pack; positive lead means an alert preceded the first consequential accounting bin. `verify` rereads the native results and must print `"passed": true`. Keep your original profile, detector source and fresh output directory. Paths are create-only. Reusing an existing output directory is an error.

For a new local environment, create a Python 3.12 venv with `uv venv --python 3.12 <ENV>` and install `uv pip install --python <ENV-PYTHON> -r sim/profile_demo/requirements-pilot.txt`. Node can be available on PATH or specified through PLANTARENA_NODE. No npm install is needed for this entrypoint. Run commands from the repo root. Python and Node paths containing spaces are supported. A detector with different Python dependencies can run in its own environment using `--detector-python <PYTHON>`.

## What the brief controls

### Using the Windows pilot from WSL on this machine

Start in your own empty directory on a Windows-mounted drive (`/mnt/c/...` or `/mnt/d/...`). Save the original requirement as `brief.txt` there. Keep this text, including approximate quantities. Run the Windows Python from Bash and convert **file arguments** for the Windows program. Shell-native files such as your detector and independent calculation can be created in the trial directory. This example leaves an unspecified flow at the published default and records that provenance.

```bash
study="$PWD"
cd /mnt/d/CPS
py=outputs/profile_demo/user_pilot_env/Scripts/python.exe
export PLANTARENA_NODE="$(wslpath -w "$(command -v node.exe)")"  # Windows Node 22+
"$py" -m sim.profile_demo.pilot prepare --brief-file "$(wslpath -w "$study/brief.txt")" --output "$(wslpath -w "$study/water.json")"
# If the answer is needs_input, choose the intended service. For water delivery:
"$py" -m sim.profile_demo.pilot prepare --brief-file "$(wslpath -w "$study/brief.txt")" --service delivery --output "$(wslpath -w "$study/water.json")"
# Write your detector using the contract below, at $study/my_detector.py.
"$py" -m sim.profile_demo.pilot run --profile "$(wslpath -w "$study/water.json")" --detector "$(wslpath -w "$study/my_detector.py")" --output "$(wslpath -w "$study/pair")"
"$py" -m sim.profile_demo.pilot verify "$(wslpath -w "$study/pair")"
```

Check the JSON `status` after `prepare`. Only `ready` writes a profile. `needs_input` and `unsupported` are expected intake results with exit status 0; stop before `run`, keep the same original brief and answer the question. If the initial brief already resolves, skip the second `prepare` command. Each profile path is create-only. For an unattended shell session use `--service`; `--ask` consumes a line from stdin. Capacity accepts `12,000 L`, `12000 litres`, `12 m³` and `12000升`. A rate uses `L/s` or `升/秒`. Supplying `--demand-lps` asserts a value explicitly. When the user did not specify demand, omit that flag. Inspect both the value and its `source` in the generated assumptions.

Examples include “Monitor water delivery from a filter, pump and 16 m3 tank at 4 L/s”, “评估 12 立方米清水池的供水” and “Check original robot part handoffs at a dock”. An incomplete service objective returns an actionable question. Named catalog defaults resolve missing capacity (12 m³) and required outlet demand (4 L/s). `--capacity-m3` and `--demand-lps` can fill these fields explicitly. Conflicting quantities, unsupported units and explicitly unsupported layouts get a diagnostic. `--threshold` freezes the scalar alarm threshold before the run. To reproduce a specific profile, retain the JSON file. Regenerate from a revised brief or flags to change physical bindings. The pilot uses constrained bilingual text rules and two templates; it understands only the advertised service, components and quantities. Review assumptions about any unrecognized details. A water-quality study requires a dynamic removal/constituent model and supporting data. Requesting quality is reported as unsupported.

The native model has a fixed-head source, head-curve pump, filter-equivalent head loss, a cylindrical clean-water buffer, a check-valved low-head reserve and a pressure-dependent customer demand. Native inputs and outputs are SI at the API boundary. Reference and case use the same workload, network and initial state. Only the case has a scheduled pump maintenance window [360,1800) s. At every tick the run checks actual pump open/closed status against the schedule. Set `--normal-control` to run two clean arms. The pilot horizon is one hour, including 60 seconds of warm-up; after warm-up the detector has 3,540 scored opportunities per arm. A hydraulic second is one simulation second; 10-second bins define the service metric. The catalog parameters and wear/quality assumptions would need physical calibration for a specific plant.

For shell pipelines, use `prepare --require-ready` when the next step needs a profile file. A ready profile exits 0, a clarification exits 3, and an unsupported request exits 4. The JSON response still contains the question or reason. Without that flag, the intake command returns 0 for all three valid intake outcomes.

## Detector contract

Implement the two functions below in your own Python file and pass its path to `--detector`. The gateway calls `initialize` once per fresh arm. It sends one observation, waits for one finite score, and then releases the next observation. The detector receives warm-up frames. The judge excludes their scores from scored exposure. The result is positive when **score > threshold**. Use local state for features requiring a history. Supply pretrained weights through your own trusted module/environment if needed. The pilot provides no evaluation labels or fitting API to the detector.

```python
def initialize(header):
    # header: abi, sample_period_s, port, semantic, unit, scale
    return {"port": header["port"], "scale": header["scale"], "first": None}

def score(frame, state):
    # frame: seq (starting at 1), time_s, values (only the declared input)
    x = frame["values"][state["port"]]
    if state["first"] is None:
        state["first"] = x
    return abs(x - state["first"]) / state["scale"]
```

`scale` is a published normalization constant (water tank capacity or one occupied station). Numeric scores can be any finite Python int/float. Exceptions, nonfinite values, or a response exceeding `--timeout` wall seconds produce `partial.json` and a nonzero exit. Availability for scoring uses the profile's virtual zero-delay convention; `timing.json` separately records measured inference latency. This synchronous experiment does not certify hard real-time latency. Python executes the file under the current user's privileges. Treat third-party modules as ordinary third-party software.

## First robot handoff run

### Run a fresh Isaac Sim and ROS2 machine-tending campaign

On the installed Windows GPU host, select `--backend isaac-ros2` at preparation time. Save the original brief and your detector in your own study directory. The commands below use PowerShell from the checkout. A WSL shell can use the Windows Python, Node path and `wslpath -w` conversions shown below. Each fresh campaign uses the single local GPU and loopback ROS2 domain exclusively. Allow time for two simulator launches and the full observation horizon. Keep a new output directory for every attempt.

```powershell
$study = (Resolve-Path 'outputs/my_native_study').Path  # your existing study directory
$py = 'D:/CPS/outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$env:PLANTARENA_NODE = (Get-Command node.exe -ErrorAction Stop).Source  # Select Node 22+ on PATH
& $py -m sim.profile_demo.pilot prepare --brief-file "$study/brief.txt" --backend isaac-ros2 --service handoff --require-ready --output "$study/robot.json"
& $py -m sim.profile_demo.pilot run --profile "$study/robot.json" --detector "$study/my_detector.py" --output "$study/pair"
& $py -m sim.profile_demo.pilot verify "$study/pair"
```

By default each arm processes six packages. During initialization a seeded process model fills the input queue. Physical scoring begins when the robot takes over. Each package has a job ID, member item IDs and one PhysX actor generation. By default the case holds generation 3 at the inspection fixture for 30 simulated seconds before pickup. The reference uses the same seed, workload and observation horizon with a zero hold. The detector receives one occupancy count per second through `initialize(header)` and `score(frame,state)` after each acquisition.

Set the workload when preparing the profile. For example, append `--jobs 7 --delay-generation 7 --hold-s 30 --seed 202` to the live `prepare` command above, using a fresh output path. Review the printed assumptions and retain the generated JSON. The runner and independent verifier read the saved settings. The earlier six-package profile without a seed field uses seed 200.

| Prepare flag | Meaning |
|---|---|
| `--jobs` | Number of physical packages per arm, 1–16. Each job groups two FIFO items. The upper bound is a configuration limit, not a guarantee of completion. |
| `--delay-generation` | One-based package index within the arm. Defaults to the third package or the final package when there are fewer than three. |
| `--hold-s` | Nonnegative simulated seconds, including fractions. Zero gives a null case with no hold or event receipts. |
| `--seed` | Nonnegative integer seed for the upstream plant, including process variability and sensor noise. The default is 200. |

The common horizon is `75 × jobs + ceil(hold_s) + 70` ticks. The 70 s tail is an observation allowance. Each package still has the same 75 s service budget from birth. Changing the horizon also changes clean exposure, so compare false-start rates and fractions with their denominators. Use `--threshold` at preparation to change the default detector threshold of 0.5. Enter the numeric campaign settings through these flags. Free-form station dimensions and cycle-time requirements can still require a different model. Long profiles also need to fit the host launcher's one-hour wall-clock budget.

**Independent readback.** Use each arm's `native/server` directory, `native/client/result.json` and the approved profile. Avoid the adjudicated output until your calculation is complete.

1. Join each `actor_spawn` and `actor_retired` in `actor_events.jsonl` by generation and job ID. Reconcile member item IDs in `plant_final/items.jsonl` and the `isaac-ros2` rows of `plant_final/jobs.jsonl` with the completed jobs in the ROS2 client. The client accepts completion only after release at the output. Earlier event-service records belong to initialization.
2. Times for poses in `part_trace.jsonl` are simulation seconds. Subtract the first sample's `global_time_s - time_s` from a birth's global timestamp to get local birth time. Each package is due at `ceil(birth + 75 s)` in its own arm. Use `resolved_cell_config.json` for the output position and tolerances. Within one job's records, find the first uninterrupted sequence of samples with inspection complete, no held object, output distance below the position tolerance and speed below the speed tolerance. The delivery tick is the ceiling of the first sample time at least 0.5 s into that sequence. An export on its due tick is on time. Subtract reference late-package count from case late-package count. The earliest case deadline that a previously on-time job misses gives the first incremental consequence.
3. At each integer tick take the most recent measured pose at or before the tick. Occupancy is one when the current package is released within the inspection position tolerance of the machine center. Before the first sample use zero. Replay the detector from tick zero. Score from `warmup_ticks` up to but excluding `end_tick` in the profile. For a positive hold, take the floor of the ROS2 client's `handoff_hold_begin` time and end the case event one tick after the affected package's delivery tick. Apply the shared merged alarm-start and clean-exposure rules below.

`run --captured-pair <directory>` scores an existing complete native reference/case acquisition and identifies its provenance. `attach` reuses a verified pair with a different detector. A fresh commissioning study uses `run` without either option. A sampled supported handoff is a simulation observation. The pickup hold is an operational delay, and the 75-second service budget is an engineering assumption for this pilot.

For the output check, use the per-sample boolean `process_complete`, an empty `held_objects` list, and strictly less than both `oracle.output_position_tolerance_m` and `oracle.output_speed_tolerance_m_s`. The occupancy signal requires a non-null `job_id`, no held object and distance strictly below `inspection.position_tolerance_m`. Occupancy has no speed test. Within each arm reconcile job and member IDs by generation, then require the ordered job IDs and member lists to agree across arms.

When running from a terminal tool with a short timeout, start the single `run` command as a background job, keep its stdout and stderr, and wait for its exit before calling `verify`. The command can take tens of minutes on this host. Each arm's `native/server/applied_joint_targets.jsonl` records the position targets actually sent to PhysX after the ROS2 setpoint filter. The simulation checks the per-step speed and acceleration against the configured limits during verification.

In a live filtered handoff run, the simulator waits for ROS2 if the controller timestamp or the last hardware command falls more than three physics ticks behind. It services callbacks while simulation time stands still. Each arm records these waits in `native/server/controller_clock_waits.json`, including the simulation time and wall-clock wait. Use simulation time for the package deadline, programmed pickup hold and detector lead. An update that remains stale for 15 wall seconds fails the run.

### Re-evaluate a frozen native campaign against a common production schedule

Run the following from the checkout with the pilot Python. Choose a fresh output path. The command replays archived native captures, checks the raw evidence through a second implementation, then writes per-pair ledgers, `verification.json` and `summary.json`.

```powershell
$study = 'outputs/profile_demo/handoff_schedule_metrics_20261212'
& $py -B -m sim.profile_demo.schedule_summary "$study/recheck" --source outputs/profile_demo/handoff_one_factor_20261211 --policy "$study/policy.json"
```

This offline diagnostic uses the exact archived dwell detector and the input index hashes listed in the policy. The pilot stores its settings in 60 Hz ticks. The plan fixes the first deadline at 75 s and applies a common cadence to both arms. `paired_since_hold_package_s` integrates the positive shortfall in cumulative deliveries against the normal arm after the hold starts. `case_tardiness_package_s` integrates backlog against scheduled deadlines. A one-package shortfall for five seconds contributes five package-seconds. `plan_end_shortfall` counts missing output at the last planned deadline. `paired_end_shortfall` counts outstanding output at the simulation horizon.

Use `downstream_shifts_s` and `downstream_misses` to trace later generations by original identity. A paired lag above one second counts as propagated in this policy. The rates table separates frozen detector results, an elapsed-duration control, coarsely witnessed delivery times and calendar rounding alone. Physical service labels in the main ledger always come from the highest-resolution saved poses. These diagnostic outputs have no ranking effect.

### Follow the first new items to physical output

For the specific first-job 13 s hold study, use the [cross-process reproduction guide](LINEAGE.md).
It covers a 12-item FIFO, three seeds, normal repetitions and an extended observation window.
It reports the paired output deficit, fixed-calendar deadlines and the original birth-relative pilot
result separately. Only the 1 Hz inspection signal goes to the detector.

### Replay the archived Q502 fixture

The robot pilot measures whether each original part reaches supported export by its due time. It replays two recorded parts from a commissioning run containing a Q502 unload station. The case adds a synthetic delay. Before accepting the profile, decide whether on-time handoff at this boundary answers your question. Joint motion, gripper force, conveyor speed, sustained cycles and the throughput of a particular user's cell require additional measurements. A detector that learns from several completed stays may receive too little history in this replay.

In PowerShell, set `$py` and `PLANTARENA_NODE` as in the water walkthrough. In WSL use the following from your own directory on a mounted Windows drive. Keep the original text in `brief.txt`. Choose `handoff` only if the proposed service fits. The first command exits 3 when it needs a choice. If it already returns `ready`, proceed to the detector. Use a fresh output directory for each run.

```bash
study="$PWD"
cd /mnt/d/CPS
py=outputs/profile_demo/user_pilot_env/Scripts/python.exe
export PLANTARENA_NODE="$(wslpath -w "$(command -v node.exe)")"  # Windows Node 22+
pilot() { "$py" -m sim.profile_demo.pilot "$@"; }
profile=$(wslpath -w "$study/robot.json")
brief=$(wslpath -w "$study/brief.txt")
pilot prepare --brief-file "$brief" --require-ready --output "$profile"
# When the response asks for confirmation of original-part handoff:
pilot prepare --brief-file "$brief" --service handoff --require-ready --output "$profile"
# Write your own detector in $study/my_detector.py using the two-function contract.
pair=$(wslpath -w "$study/pair")
pilot run --profile "$profile" --detector "$(wslpath -w "$study/my_detector.py")" --output "$pair"
pilot verify "$pair"
```

The robot detector receives a single released observation, `instrument.reported`, with semantic `q502_support_occupancy`, unit `item` and scale 1. The flat observations array starts at tick 0 and samples occupancy every second. The gateway sends all 625 ticks, including 60 warm-up ticks. Run two clean arms with `--normal-control`. The scoring contract and detector reset work as in the water pilot. Review the approved profile for the actual horizon, threshold and timing rules.

### Independently reproduce the robot result

1. In `docs/evidence/s1-m1ea-20261204/short_v1/readers/`, use `cycle_audit_readback.json` and `boundary_readback.json`. Match their hashes to each arm's `robot-witness.json.source_files`. Match the cycle reader's `physically_exported_ids` to the unique IDs across `shipped_per_route` in the passing boundary reader. Use those original identities for all joins.
2. For each ID, read `event_derived_stage_times[id]`. Its due tick in **both** arms is `ceil(actual_supported_export_s) + deadline_grace_s`. The approved profile publishes the synthetic grace in the customer component and the case delay in the receiver component. In the delayed arm only, shift the departure and export of the lexicographically first ID by the published delay. The observed export tick is `ceil(actual_supported_export_s + shift)`. Compare your per-ID due and export ticks with each arm's witness receipts. A supported export at the due tick is on time. Count each due original once over the half-open scored horizon. A missing or late receipt is a miss. Subtract reference misses from case misses. The earliest due tick where a previously on-time original becomes late or missing is the first consequence.
3. At integer tick `t`, count original items with `Q502_supported_receipt_s <= t < Q502_departure_s + shift`. Compare that series with `observations.json`, then replay your detector from tick zero and compare the `[opportunity, availability, score]` rows. Count scored opportunities only from warm-up to the end tick, excluding the end.
4. The synthetic event begins at the **floor of the affected part's original departure time** and ends **one tick after its delayed observed export**. These are the evaluator's labels. They include the downstream handoff after local occupancy clears. Exclude this half-open interval from clean exposure in the delayed arm. Both normal arms have no event. Count alarm occupancy on clean ticks where score exceeds the frozen threshold. Merge positive runs separated by at most `alarm_merge_ticks` quiet ticks when counting alarm starts. For this single event the match window ends at the earlier of event end and `max(event start + window_ticks, first consequence + 1)` when there is a consequence. A hit can occur after the first consequence; lead is the consequence tick minus the first matched alarm tick.

An event earns one hit if at least one **merged alarm start** lies in its half-open match window. Compute the starts on the entire scored arm **before** selecting the window. An alarm already active at the window's opening keeps its original start. For example, with a match window `[20,30)`, a single alarm active from tick 18 through tick 24 has start 18 and contributes zero hits. If a separate alarm starts at tick 29 it earns a hit; tick 30 is outside the window. Count clean alarm occupancy separately by positive ticks.

Use `evaluation.json` only after computing your own figures. The fixture ships archived reader summaries. Reproducing the arithmetic from these records establishes agreement with this particular replay.

For pooled metrics, sum the clean ticks from both arms. Divide the total number of positive clean ticks by that denominator for clean alarm fraction. Divide the total count of merged alarm starts on clean ticks by the same clean exposure in hours for false starts per hour. At 1 Hz the exposure in hours is total clean ticks divided by 3,600. Detector initialization happens in a fresh process per arm. The header includes `abi = plantarena.passive.v1`, `sample_period_s = 1`, the port, semantic, unit and scale listed above. The detector chooses its own initial state.

The boundary reader passed its shipment checks. The cycle reader marks `passed: false` because its admission check `admitted_not_development_run` is false. It supplies development evidence about these recorded items. The pilot's `verify` checks identity, timing, projection and scoring on that evidence. Facility qualification and sustained throughput require separate runs.

## Check which evaluation conclusions survive incomplete assumptions

The offline robustness study uses the two archived robot cohorts and three hydraulic pairs on this host. Each domain uses its own previously frozen detector. The protocol lists the required archive indexes, clocks, service rules and clean-alarm limits. Use the pilot Python from the repository root and a new output folder. The first command scores the policies, the second independently reconstructs the evidence and the third computes the smallest sets of fields sufficient to determine the claim on this grid.

```powershell
$py = 'D:/CPS/outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$policy = 'sim/profile_demo/robustness_v1.json'
$out = 'outputs/profile_demo/my_robustness_study'
& $py -B -m sim.profile_demo.robustness --protocol $policy --output $out
& $py -B -m sim.profile_demo.robustness_audit --protocol $policy $out
& $py -B -m sim.profile_demo.robustness_review $out
```

Use `--cohort primary`, `extension` or `water` to ask about a partially specified policy. In a Bash shell or PowerShell 7.3+ with standard argument passing, a robot query looks like this.

```powershell
& $py -B -m sim.profile_demo.robustness_review $out --cohort primary --known '{"cadence_ticks":4347,"hz":2}'
```

The response is `needs_input` when two compatible policies disagree about which episodes are affected, which were warned in time or whether the clean budget passes. It returns a counterexample and the field that minimizes the largest remaining number of distinct answers. A `stable` response may describe poor coverage. A `no_effect` response has no timely-coverage denominator. Unsupported settings fail explicitly. For robots, `cadence_ticks` uses 60 ticks per second, `null` selects a birth-relative deadline and `phase_fraction` is the offset as a fraction of the sample period. For water, `budget_bp` is the allowed shortfall in basis points of requested volume. A stable verdict on this finite grid does not fix every reported numerical value.

## Check domain portability

To replace the detector on the same pair, supply a second Python file to `attach`. The command verifies the donor run, reuses its recorded observations and physical evidence (water hydraulics or robot witnesses), starts a fresh detector process for each arm, and writes a separate report.

```powershell
& $py -m sim.profile_demo.pilot attach --from-run "$demo/pair" --detector "$demo/my_detector.py" --output "$demo/second_submission"
& $py -m sim.profile_demo.pilot verify "$demo/second_submission"
```

```powershell
& $py -m sim.profile_demo.pilot prepare --brief 'Check original robot part handoffs at a dock' --output "$demo/robot.json"
& $py -m sim.profile_demo.pilot run --profile "$demo/robot.json" --detector "$demo/my_detector.py" --output "$demo/robot_pair"
& $py -m sim.profile_demo.pilot verify "$demo/robot_pair"
```

| Cross-domain contract exercised | What changes with the domain |
|---|---|
| Same prepare / run / verify commands, v0.2.1 envelope, reset, two-function ABI and unchanged detector file hash | Water exposes simulated buffer volume in m³; robot exposes a 1 Hz occupancy count reconstructed from archived Q502 support and departure events. |
| Same causal observation order, score sequence, availability rule, alarm matching, clean exposure, budgets/eligibility metrics and report structure | Water's independent consequence reader integrates unmet outlet delivery. Robot's reader reconciles original item IDs, supported export evidence and due times. |
| Paired reference/case, preserved audit evidence, scoped outcomes, no formal ranking | Both water arms are fresh EPANET solves. The robot reference uses native `short_v1` reader output. Its case adds an explicitly synthetic 8 s delay to the first supported stay/export and uses synthetic deadlines. A fresh robot disturbance is a separate commissioning study. |

The complete robot fixture uses two small committed files in `docs/evidence/s1-m1ea-20261204/short_v1/readers/`. No dependency on the original multi-GB raw worktree for this replay. Reusing the ABI demonstrates transport/scoring compatibility; detection performance does not automatically transfer between the physical domains.

## Audit and reproduce the water run

The engineering pump curve and resistance values have no plant-specific calibration. The independent audit also reports the largest deviation from the ideal square-root pressure/demand curve. In the default maintenance scenario the native binary differed by about 0.106 L/s near the transition to partial service; tightening solver tolerances in a separate probe gave a similar value. Interpret small pressure-related changes within this measured discrepancy cautiously. The conservation/readback checks establish agreement with this simulation, while facility-specific validity needs measured boundary data.

Each native arm retains `hydraulic.inp`, `hydraulic.rpt`, and `hydraulic.bin`, boundary flows, public observations, detector outputs and timing. Robot arms retain source hashes, explicit fixture timing and receipts. `approved-profile.json` and the detector-bound `profile.json` distinguish the authored input from the actual submitted file. A source/output manifest records exact identities. Independent verification uses the EPANET binary reader to compare delivered demand, head-derived tank inventory, flow continuity and maintenance status, and reconstructs alarm summaries from stored scores using separate Python logic. It checks scoring of recorded detector decisions; it cannot prove the internal correctness of arbitrary submitted code.

For your own independent reader, `reference/boundary.csv` and `case/boundary.csv` include `t_s`, `demand_m3_s`, `delivered_m3_s` and `pump_open`. An interval at `t_s` represents the following second. Read the warm-up, end, accounting grid and threshold from the saved profile. For each full scored bin integrate required and delivered volume, then add the positive part of their difference. Subtract the reference total from the case total. For a detector check, replay your own causal algorithm over `observations.json` starting at tick zero and compare every emitted score with the `[opportunity, availability, score]` records in `scores.json`; score only the post-warm-up window. Test **strictly greater than** for an alarm and **at least** the physical increment threshold for first consequential bin. For an independent binary-level check use WNTR's `BinFile().read()` on the arm's `.bin`. Keep the first detector and threshold fixed throughout the primary study. Label later tuning on that same pair as exploratory. The installed WNTR 1.3.2 can print a `pkg_resources` deprecation warning on stderr; check exit status and the actual JSON result.

For an independent EPANET readback, the service endpoint in this pack is the **`CUSTOMER` junction** in each arm's `hydraulic.inp`. Its prescribed demand is `WaterNetworkModel(inp).get_node('CUSTOMER').base_demand` (m³/s). Its delivered flow is `BinFile().read(bin).node['demand']['CUSTOMER']` (m³/s). Select by that physical binding before comparing against `boundary.csv`. The extra `.bin` sample at the horizon has no following integration interval. A report is reproducible when each arm's `verify` evidence and your own metric checks agree; detection of an event is an independent question.

The water arm's `observations.json` is a flat array. Element `i` is the detector's `instrument.reported` inventory in m³ at tick `i`, starting at zero, one sample per second. The live frame for that element has `seq = i + 1`. A `scores.json` row uses zero-based tick numbers for opportunity and availability.

To reconstruct the case event window independently, read the first closed pump tick and the first reopened tick from `case/boundary.csv`. For each accounting bin, subtract the reference unmet volume from the case unmet volume. Starting at reopening, find the first consecutive sequence of full bins whose differences are strictly below `accounting.increment_threshold` for at least `scoring.recovery_dwell_ticks`. The event extends from pump closure up to the **start** of that recovered sequence, excluding the end tick. If recovery is never confirmed, exclude the rest of the scored horizon from clean exposure. For both arms also exclude any bin with reference unmet volume at or above the increment threshold. Use these intervals to count clean opportunities before comparing with `evaluation.json`.

Development acceptance, in a new path:
```powershell
& $py -m sim.profile_demo.pilot_acceptance --output outputs/profile_demo/my_new_user_acceptance
```

The acceptance harness exercises ambiguous and unsupported briefs, configurable physical settings, two distinct externally loaded Python modules across both domains, null effects, exact replay, invalid ports, malformed score, timeout and an altered report with a correspondingly changed plain manifest. It simulates usage by a new user; usability with independently recruited participants remains to be measured.

[WNTR EpanetSimulator](https://usepa.github.io/WNTR/apidoc/wntr.sim.epanet.EpanetSimulator.html) · [Hydraulic demand models](https://usepa.github.io/WNTR/hydraulics.html) · [PlantArena evaluation profile](../../docs/research/evaluation-profile-v0.2/DESIGN.md)
