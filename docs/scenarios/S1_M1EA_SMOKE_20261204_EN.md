# Goal 2 M1e-a: single-batch coupled smoke on the S1 control path (4 December 2026)

Status: **declared before running**. Development evidence only (Tier B, `--development-unadmitted`). This smoke
admits nothing, qualifies nothing and is not an S1 campaign run. Results are appended below after the run.

## Purpose

M1e-a is an early smoke of the frozen design on S1 control path D1
(`docs/scenarios/S1_PREREQUISITES_DECLARATION_20261203_EN.md`). The control path is:

- `--cell-control plc_plant --dose-coupling --robot-jobs plc_bridge`;
- ROS 2 on the Isaac stack;
- one batch per line, before W3b. Multi-batch programmes are still refused by `s1_campaign.check_batch_coupling`.

The smoke checks the following, and is meant to surface native problems early:

1. **D3, the filled grip.** The filled grip under ROS 2 without feedforward, judged against the S0-2N load-path
   criteria (`docs/scenarios/S0_2_FILLED_GRIP_20261203_EN.md`).
2. **W2 native hooks.** Container ingress re-enabling a parked body, teleport settling, arrival timing, lid refill.
3. **W4.** `dry_loop.bind_entry`: recycled PLC identity slots for supplied bodies.
4. **W1.** Boundary collection and dock_full under the PLC.
5. **R17.** The H-fix plant coupled to the dry cell for the first time.
6. **D6 rehearsal.** Every S1 reader, run on a coupled run.

## Plan variant: `configs/design/robot_packaging_native_line_hfix_s1_dev1.json`

The dev plan is derived from `robot_packaging_native_line_hfix_s1_v1.json`. It is not an S1 campaign plan; it has no
`s1_campaign` section, so `s1_campaign` treats it like any other development plan (default caps, no campaign
admission). It differs from the S1 plan as follows:

- **`s1_campaign`, `native_line.qualified_build` and `native_line.join_rule` are removed.** A plan with an
  `s1_campaign` section must be complete or it is refused. Without the section, `admitted_build` refuses a
  `qualified_build`.
- **The build is `outputs/rq_hfix_20261130/dual_build_v1`, not `dual_build_v2`.** The F1 gate is the DC1 v1 audit
  (`outputs/rq_hfix_20261130/dc1_audit_v1/readback.json`), which suffix-matches the build it qualified: v1. Only an S1
  campaign plan may name the horizon-only v2 rebuild (W3a). W3a showed v1 and v2 are horizon-only equivalent, so v1
  exercises the same plant. v2 itself is first exercised by M1e-b or S1.
- **The programmes are single-batch.** The lines are `R1` from 2.0 s and `R2` from 60.0 s, and
  `maximum_join_s` is 3,600 s.
- **The horizon fits the v1 build.** v1 covers 7,200 s native. The required-horizon check applies only to S1 plans
  and the native worker does not check the horizon, so the smoke keeps join + Isaac horizon at 3,600 + 3,500 s, which
  is no more than 7,200 s. The standalone RQ2 v1 run had every line done at 3,298.9 s native.
- **The run caps are `maximum_simulation_s` 3,600 and `maximum_wall_s` 36,000.**

Compared with `robot_packaging_native_line_hfix_v1.json` (the RQ2 plan), the dev plan differs only in id, lineage, the
maxima, `native_line.basis` and `maximum_join_s`.

## Run declaration

| Item | Value |
| --- | --- |
| Case | `nominal` (S1 is production). Gate C, S0-1N and S0-2N used `weak_closure`, so the scrap exchange and the REJECT route are not exercised here. |
| Orders | 20 (10 per lane). Lane stock is 9 pre-placed bodies plus 21 supplied (`boundary_supply_s1_v1.json`), so at least one supplied body per lane is admitted, bound to a recycled slot and processed. With 6 pre-placed lids per lane, at least 4 lid refills per lane are needed. |
| Isaac horizon | `--maximum-sim-s 3500`, `--maximum-wall-s 36000` |
| Recording | `--record-period-s 2.0` |
| Profiles | inspection `q502_retention_v9`, unload `robot_unloading_v3`, grip hold lock `grip_hold_lock_v2`, boundary supply `boundary_supply_s1_v1`, `--surface-rest-off`, `--scrap-tray-exchange`, grip-load instruments `grip_load_instruments_v1` |
| PLC build | `outputs/s1_m1ea_20261204/plc_build_v1`: `setup/gen_plant_gc_plc.py --manifest` on the probe manifest, then `setup/compile_plant_plc.mjs`, then `setup/build_plant_plc.py` (WSL `CPS-OpenModelica-1.27.1`). The regenerated `plc/plant_gc` stays in the working tree during the run, because DryPLCLoop verifies the build receipt's files against the checkout. It is restored afterwards and never committed. |
| Launcher | `setup/launch_m1ea_20261204.ps1`, run in steps `probe`, `build`, `run`, `audit`, `restore` |
| Wrapper | `setup/run_ros2_robot_cycle.py --ros2-stack isaac --max-attempts 1` per series (`smoke_v1`, `smoke_v2`, ...) |

Capacity expectation, not a criterion:

- the lane-balanced robot cycle is 149.4 s per package;
- Gate C gc_v3 took 817.7 s for 4 orders;
- so 20 orders need about 817 + 16 × 149.4 ≈ 3,207 s simulated, at roughly 10× wall.

If the horizon is reached first, the run is truncated. That is recorded as a capacity observation, not a failure.

## Declared revisions (before any run)

1. **`native_robot_cycle.py --grip-load-instruments <profile>` (record only).** The S0-2N jaw contact points and the
   lid contact sensor existed only under `--drop-recovery`, which is declared for Python cell control and is refused
   under the PLC and job bridge. D3 could not be judged on D1 without them.
   - The new flag installs the same instruments with no drop tray, forced release or recovery.
   - The instruments are `robot.record_contact_points` and the lid sensor with the two jaw, carrier and floor filters.
   - It is refused together with `--drop-recovery`.
   - It changes no physics and only adds `lid_contacts_N` to `handling_physics_witnesses.jsonl.gz`.
   - The profile is `configs/design/grip_load_instruments_v1.json`. Its `load_path` equals `drop_recovery_v2.json`'s,
     the values S0-2N passed with.
2. **`setup/audit_filled_grip.py` instruments mode (reader revision).** When the manifest carries
   `grip_load_instruments` and no `drop_recovery`, the reader:
   - checks the instrument profile snapshot;
   - judges S0-2N verdict item 1 (load path) and item 2 (lid contact);
   - requires that no forced release happened;
   - and stops there. Item 3 (placement) belongs to the cycle reader.

   The drop-recovery path is unchanged. Regression: re-reading S0-2N `acceptance_v1` with the revised reader
   reproduces the stored `docs/evidence/s02n-20261203/acceptance/acceptance_v1_filled_grip_readback.json` exactly,
   including `passed: true`.
3. **`setup/gen_plant_gc_plc.py --manifest` admits any order count ≥ 1.** It used to require 4. W4 removed the
   order count baked into the dry program (completed ring, running count; `IdOverflow` bit 2 is informational when
   `NCompleted > 4`). Regression: regenerating from the gate-C manifest leaves `plc/plant_gc` content unchanged.

## Readers (on the final attempt)

The readers run with `C:\cps-envs\gdn` or, where they need Isaac-era packages, the robot-platform pixi env.

Gate C's set:

- `audit_robot_cycle` and `audit_native_recording`, through `run_frozen_audit.py`;
- `audit_ros2_robot_trace`;
- `audit_dry_plc_trace`;
- `audit_robot_job_trace`;
- `audit_plant_wet_trace`;
- `audit_dose_coupling`;
- `gate_c_evidence`, then `audit_gate_c`.

W1/W2 additions and the rest:

- `audit_native_filling`;
- `audit_native_packaging`;
- `audit_boundary_sink --scope s02n`;
- the fill-time reader `diag_filler_head` (fill time against receiver mass, M1a);
- the D3 load-path reader `audit_filled_grip` (instruments mode).

**D3 criteria (S0-2N, unchanged).** For every filled grip:

- the ledges carry at least 0.8 of the vertical impulse, and the block mean is at least 0.8 of the weight
  (blocks of 6 frames);
- the body moves no more than 1 mm in the tool;
- tool and lid contact stays below 0.1 N, and the lid never touches the floor;
- placement is qualified by the cycle reader.

## What counts as a finding

The smoke has no pass/fail verdict. Each of the following is recorded as a finding for S1 or W3b:

- a driver refusal or crash;
- a native, PLC, ROS 2 or bridge failure;
- a body or lid lost, stalled or unaccounted;
- a D3 load-path or lid-contact violation;
- a reader that refuses or misreads the new features (supplied bodies, recycled slots, H-fix, lid refill,
  instruments-only grip load);
- horizon truncation before the declared order count.

A reader that cannot handle a new feature is recorded, not patched silently. A declared reader revision with a
re-read of the stored run is allowed, and is listed here.

## Attempt policy

At most 3 attempt series. Each failed series is preserved. Before a rerun, a revision is declared in this document,
stating the diagnosis and the change. Only one Isaac instance runs at a time (Zenoh 7472, ROS domain 72). Ports
7472, 15205 and 15206 are checked free before each run.

## Pre-run notes

**Worktree line endings.** Frozen gates hash the main checkout's bytes, which mix LF and CRLF. For example, the capper
reference hashes `capping.py` as LF, while the DC1 F1 plan hashes `line_channels.py` and `native_io.py` as CRLF.
A fresh `core.autocrlf=true` worktree checkout is all CRLF, so the first admission probe was refused
("Capper reference source/profile changed"). The fix makes the run's checkout byte-equal to the main checkout for
every tracked file whose content is unchanged. No content changed, and nothing is committed by it.

Finding for S1: only `s1_campaign.source_matches` tolerates line endings. The capper reference and other
`sha(ROOT/name)` checks in the driver require the building checkout's exact bytes, so a CRLF checkout cannot run.

## Attempt log

### smoke_v1: startup failure, environment (preserved)

`outputs/s1_m1ea_20261204/smoke_v1/attempt_1`; the wrapper classified it `startup_failure`; no physics ran.

**Cause.** The dry PLC owner refused to start with "Another OpenPLC runtime owns this distro". A concurrent W3b
replay (`check_dry_plc_replay.py`, another worktree) had started its own `plc_main` in the shared
`CPS-OpenModelica-1.27.1` distro. That happened after the pre-run check found ports 15205 and 15206 free and no
`plc_main` running. OpenPLC allows one runtime per distro (a fixed control socket), whatever the Modbus port, so the
guard refused cleanly. No other WSL distribution holds the OpenPLC toolchain.

**Masking bug (driver finding).** The failure path then raised `UnboundLocalError: supply_events`. The `finally`
block writes the boundary supply events, but `supply_events` was first assigned after the PLC start. `failure.json`
kept the real error, but the Kit stderr showed only the secondary one.

**Revision 4 (declared before smoke_v2).**

- `native_robot_cycle.py` defines `supply_events=[]` before the main `try`.
- The run is unchanged in every other respect: the same plan, arguments, PLC build and readers.
- smoke_v2 starts only after the distro has held no `plc_main` for 5 consecutive minutes, polled every 20 s.
  The launch follows the quiet window immediately, in the same script.
- Finding for S1 and W3b: the single-runtime-per-distro limit serialises every PLC-bearing run on this machine.
  A multi-hour coupled run blocks other agents' PLC replays for its duration, and their replays block it.

### smoke_v2: startup failure, environment (preserved)

`outputs/s1_m1ea_20261204/smoke_v2/attempt_1` failed at the first native-line transaction (`initialize`), before the
join. The dry plant PLC had started (the 5-minute PLC-quiet window held).

**Cause.** The native owner refused with "Preserve existing local endpoint". A concurrent W3b wet run
(`run_s1_w3b_wet.py`, another worktree) had launched its own native H-fix runtime about 10 s earlier. That runtime
listens on the same fixed local OPC UA endpoint. Like the OpenPLC runtime, the native owner refuses a second
instance cleanly. No leftover process of this run remained, in WSL or on Windows.

**Revision 5 (declared before smoke_v3, the last permitted series).**

- smoke_v3 starts only after the shared distro has run no user process for 10 consecutive minutes, polled every 20 s.
- "User process" means anything other than `init`, `plan9` and the polling `ps`. This covers PLC runtimes, native
  plant runtimes and OPC UA clients.
- Everything else is unchanged.
- Finding for S1 and W3b: the native wet owner's endpoint is a second machine-wide single-instance resource, besides
  the OpenPLC control socket. Coupled runs and W3b wet runs cannot overlap on one machine.

### smoke_v3: native finding at the first coupled PLC block (preserved, final)

`outputs/s1_m1ea_20261204/smoke_v3/attempt_1`; wrapper classification `final`, Isaac activated. Wall time was 8 min
in all, of which the native join took about 7 min.

**What happened.**

1. The H-fix dual plant ran under the plant PLC's wet part to the join at native 2,931.8 s (tick 29,318).
   - Both lines finished their single-batch programmes (`phase: done`).
   - The receivers held 19.78 kg (line 1, lane A) and 17.80 kg (line 2, lane B) against the 6.0 kg join rule.
   - Gate C gc_v3 joined at 2,927 s.
2. The driver parked the boundary pools: 21 bodies per lane, simulation disabled, invisible (`pools_parked`).
3. At the first coupled dry PLC block (`dry_loop.scan_s`, tick 60), the slot encoder refused the zone images with
   `ImageRefused('body without an identity slot in a zone image: A009')`. A009 is lane A's first pool body, never
   supplied.

**Diagnosis (code, confirmed against the stored run).** `instrument_image` places a body in a zone's `stopped` set
when the body is:

- in the zone's lane (y);
- at the zone's deck height;
- slower than `body_stopped_tolerance_m_s`.

There is no x-range test. `body_parking_cell` parks the supplier's stock in line with each lane, at
`package_root_z_m`, at rest. So every parked pool body is in the `stopped` set of every zone in its lane.

- Under Python cell control (S0-1N, S0-2N) the extra stopped entries were inert.
- Under the dry PLC with S1 W4 identity slots, every body in a zone image must hold a slot, and a pool body gets one
  only through `dry_loop.bind_entry` when it is supplied.

So no run combining `--boundary-supply` with `--cell-control plc_plant` can pass its first dry block. W4's acceptance
used replays, and W2's runs used Python control, so neither met this combination.

**Proposed revision 6 (declared, not run).** The 3-series budget is spent, so this revision is declared but not run.

- Change: `instrument_image` skips items whose observer owner is the boundary supplier (`bsup.SUPPLIER`, the parked
  stock beyond the boundary). The run's arguments are otherwise unchanged.
- Rationale: a parked pool body is outside the modelled plant. No real zone sensor sees it.
- Separate S1 question: should `stopped` (and `approach`) also require the body to be inside the zone's x range?
  Pre-placed bodies anywhere in a lane also enter every zone's `stopped` mask. Gate C accepted that, because all of
  them hold slots.
- A rerun of M1e-a after revision 6 needs a new attempt budget from the caller.

## Results

M1e-a stopped at the attempt limit after 3 series:

- two startup failures caused by the shared distro (environment);
- one native finding at the first coupled dry PLC block.

Most of the declared observations were therefore **not reached**:

- D3: no grip occurred;
- W2: no ingress, teleport settling or lid refill;
- W4: `bind_entry` never ran;
- W1: no boundary collection and no dock_full;
- no capacity numbers.

What was observed:

| Item | Observation |
| --- | --- |
| R17, H-fix plant with the plant PLC to the join | Clean. 29,318 wet PLC transactions, one per tick. `audit_plant_wet_trace` passed W1-W6 (no bad images, sequences or commands; twin clean; rows and hash). The join came at native 2,931.8 s with receivers 19.78 / 17.80 kg and both lines `done`. One coupled step only. |
| Dose coupling | `audit_dose_coupling`: D1-D3 and D5-D7 true; D4 (doses equal fills, at least two) false, because no fill happened. |
| ROS 2 / job bridge startup | `audit_ros2_robot_trace` passed (1 request, 12 frames to 3.28 s, targets equal reference). `audit_robot_job_trace` passed (2 PLC scans forwarded, 1 job, bitwise recomputed). |
| W2 pools | Parked with simulation disabled at tick 0, then refused by the PLC image encoder, as diagnosed above. |
| Filling / packaging / boundary / filled-grip / cycle / recording readers | Refused with FileNotFoundError: a failed attempt has no `result.json`. The frozen-audit wrapper confirmed the source snapshots unchanged. |
| `audit_dry_plc_trace` | Crashed: `KeyError('final_sim_s')` on `failure.json`. |
| `gate_c_evidence` | Crashed: `IndexError`, no samples. `audit_gate_c` then failed on the missing evidence file. |
| `diag_filler_head` | Empty lanes, no fills. |

The reader rehearsal (D6) is incomplete, because no reader saw a supplied body, a recycled slot, a lid refill or an
instruments-only grip. The two crashing readers should report a failed run rather than raise.

## Findings for S1 and W3b

1. **Blocking (S1, W2 × W4).** Parked boundary-pool bodies enter the dry PLC zone images (`stopped`), and the W4 slot
   encoder refuses them at the first block. See revision 6 above. M1e-a should be rerun after the fix.
2. **Machine-wide single-instance resources (S1 scheduling, W3b).** Two shared resources cannot be held by two
   agents at once:
   - the OpenPLC runtime's control socket, one per WSL distro;
   - the native wet owner's fixed local OPC UA endpoint.

   A coupled run and any W3b PLC replay or wet run cannot overlap; whichever starts second is refused cleanly. A
   multi-hour coupled S1 run blocks all other PLC and native work on the machine. A lock or schedule is needed.
3. **Checkout bytes.** Frozen gates hash the main checkout's exact bytes, which mix LF and CRLF. Only
   `s1_campaign.source_matches` tolerates line endings, so a fresh `core.autocrlf=true` checkout is refused (capper
   reference). S1 runs must use the main checkout, or a byte-mirrored one.
4. **Driver failure path (fixed, revision 4).** `supply_events` was undefined when a failure occurred before the
   supply setup. That masked the real error in the Kit stderr.
5. **Readers on failed runs.** `audit_dry_plc_trace` and `gate_c_evidence` raise instead of reporting.
6. **D3 instruments.** The S0-2N grip-load instruments existed only under drop recovery, which the PLC path refuses.
   S1 needs `--grip-load-instruments` (revision 1) and the reader's instruments mode (revision 2), or an equivalent,
   to judge D3.
7. **Build admission.** A non-S1 plan cannot use `dual_build_v2`, because the F1 gate names v1 and `qualified_build`
   is reserved for S1 plans. Development smokes run on v1, so v2 is first exercised by S1 itself.

Evidence summaries (local paths replaced by `<root>`, no raw bulk): `docs/evidence/s1-m1ea-20261204/`.

## Continuation: smoke_v4 and smoke_v5 (declared 4 December 2026, before running)

The coordinator granted a new budget of 2 series (smoke_v4, and smoke_v5 only if v4 fails for a reason fixed by a
declared revision). The branch merges `codex/native-factory-loop` at 73e8ef3, which brings:

- W3b, merged: release hold, `first_batch` join, the S1 v2 plan, and plant programs regenerated from the combined W4
  and W3b templates;
- `setup/runtime_lock.ps1`.

The dev1 plan is unchanged. It is single-batch with no `join_rule` or `release_hold`, so the generator writes the
release hold as the constant FALSE. The plant PLC is rebuilt from the merged templates as
`outputs/s1_m1ea_20261204/plc_build_v2` (new probe `manifest_probe_v2`). After the merge the worktree's tracked files
are again byte-mirrored to the main checkout (finding 3). No EOL-only change is committed.

**Revision 6 (driver).** `instrument_image` skips a body that is still the supplier's parked stock: its observer owner
is the boundary supplier (`bsup.SUPPLIER`) and it is not in transit.

- A body being handed over (departure observed, in transit) stays visible to the zone sensors, and `bind_entry` binds
  its slot in the same block, so this run's ingress path is unchanged.
- Without `--boundary-supply` no item has the supplier as owner, so every earlier run's images are unchanged.
- Out of scope: the zone x-range test for `stopped`/`approach`. Today a body at rest anywhere in a lane at deck
  height enters every zone's `stopped` mask, which gate C accepted because all such bodies hold slots. Whether S1
  wants the range test is recorded as an **open S1 question**.

**Revision 7 (readers).** `setup/audit_dry_plc_trace.py` and `setup/gate_c_evidence.py` report a failed or incomplete
run instead of raising:

- `audit_dry_plc_trace.py` writes `passed: false` with a reason when the run has no `result.json` or no
  `final_sim_s`.
- `gate_c_evidence.py` writes an evidence file with `complete: false` and a reason when the run has no `result.json`
  or no macro samples.
- `setup/audit_gate_c.py` reports such an evidence file as `passed: false, complete: false` with the reason, instead
  of reading on.

Passed or complete runs read exactly as before. smoke_v3 is re-read with both, and the new summaries are committed
next to the old ones (`readers/*_rev7.*`).

**Revision 7 results.**

- *smoke_v3 re-read.* All three readers now report `passed: false, complete: false`, with the reason "incomplete run:
  no result.json; failure.json error ImageRefused(...A009)".
- *Gate C gc_v3 regression.* The revised readers were re-run on gc_v3 and compared with the stored readbacks.
  - `audit_dry_plc_trace` is identical apart from the auditor hash, and passes.
  - `audit_gate_c` passes. It differs only in its own hash and the signal-map counts (607 against 582 stored).
  - The unrevised `gate_c_evidence` at the merge commit also gives 607. So the count comes from the register maps
    that W4/W3b appended since 18 November, not from revision 7.

**Revision 8 (launcher; replaces revision 5).** The `run` step takes the machine-wide runtime lock:
`Enter-RuntimeLock 'm1ea'` around the whole step, with `try`/`finally` `Exit-RuntimeLock`. Before taking the lock it
waits until no Windows process command line matches `launch_merge_v1`, a merge-check launcher that predates the lock.
That check uses `Get-CimInstance` only and runs no `wsl` calls. The 10-minute quiet window is dropped.

**Revision 9 (driver admission; declared after the v2 probe was refused, before any run).** The v2 admission probe
was refused with "Native line source changed since F1: sim/materialflow/recipe_plc.py".

- *Cause.* W3b (merged at 73e8ef3) changed the wet twin `recipe_plc.py`. The driver's F1 check compares that file
  byte-for-byte (up to line endings) with the DC1 v1 F1 plan. So after the merge every native-line coupled run is
  refused, and the S1 v2 plan with it.
- *Why it is safe here.* W3b's change is opt-in. Without `RecipePLC(release_hold=...)`, every statement and log entry
  is as before. The new statements are guarded by `release_mode`, which is False by default, and W3b's acceptance
  showed the recorded-parity variant with 0 differences.
- *Change.* `s1_campaign.f1_source_matches` admits a declared successor of an F1-recorded source, and the driver uses
  it for the three native-line sources. The only successor is the 73e8ef3 `recipe_plc.py` (LF sha256
  `13282c43...bc15a`), and only for a plan that declares **no** `native_line.release_hold`. The dev1 plan qualifies.
- *Left to S1.* A plan with a release hold (S1 v2) is still refused. Admitting W3b's release hold under the F1 gate
  needs its own decision there.

**Revision 8 amendment (a launcher deadlock, before smoke_v4 started).** The first smoke_v4 launch waited for
`launch_merge_v1` for an hour, and nothing ran: no lock was taken and no series folder was written. The two waits
blocked each other:

- `launch_merge_v1` (written before the lock) waits while any process command line matches `launch_m1ea_`, or any
  other `launch_*.ps1`;
- the M1e-a launcher waits while any command line matches `launch_merge_v1`.

The fix:

1. The waiting launcher was stopped.
2. A scratch poll script whose command line names neither launcher waits, Windows side only, until no
   `launch_merge_v1` process remains.
3. It then starts the `run` step, which takes the runtime lock as declared.

Finding: a Windows-side wait keyed on another launcher's name must not itself be visible to that launcher's wait.
The runtime lock alone avoids this.

The same pattern is now between two other launchers, and the M1e-a poll is behind both (08:40):

- `launch_merge_v1` has two runtime steps left, and its `Wait-Runtime` treats W5's `launch_w5_v1.ps1` as busy;
- W5 waits, Windows side, for `launch_merge_v1` to end before taking the lock.

This is not permanent. Each merge-check step goes ahead after its 10,800 s timeout, so smoke_v4 is expected to start
in the afternoon of 4 December. W5 and M1e-a then contend only for the lock; whichever loses waits on the lock, so
there is no further deadlock. M1e-a did not start either of these processes and leaves them alone.

**Run.** smoke_v4 has the same arguments as smoke_v1 to smoke_v3, with revisions 1 to 8 and the v2 PLC build. Every
declared reader runs on it. A smoke_v5 needs a further declared revision here first.

### smoke_v4 (4 December, 08:44 to 08:52 local; v2 build; revisions 1 to 9)

**Lock and wait.** The coordinator stopped the merge-check launcher at 08:41. The scratch poll saw it gone at 08:42.
The `run` step took the runtime lock `m1ea` after a 2 min wait, and smoke_v4 started under it.

**Startup.** It started cleanly:

- the dry PLC runtime came up from the v2 build;
- the wet worker started;
- Isaac and ROS 2 control came up.

**Failure.** The run failed on the first boundary-supply step, after 2 K, 2 C and 1 S dry-PLC transactions:

    UnboundLocalError: cannot access local variable 'supply_events' where it is not associated with a value
      native_robot_cycle.py, supply_step: ...;supply_events += sup.events[n:]

This is finding 8, a latent driver bug from W2 (64022b4). `supply_step` is a nested function. In Python, its two
augmented assignments (`supply_events += ...`, for the container ingress and for the lid refill) make
`supply_events` local to `supply_step`, so the first call raises. Earlier smokes never reached it:

- smoke_v1 and smoke_v2 failed at startup;
- smoke_v3 failed at tick 60 on the parked-stock image (revision 6), before a supplier emitted an event.

An AST scan of the driver finds no other augmented assignment of an enclosing variable in its nested functions.
`boundary_supply_events.json` holds only the tick-0 `pools_parked` event. revision 6 reached past tick 0, but the run
says nothing yet about D3, W2, W4 or W1.

**Readers.** Every declared reader ran (`smoke_v4_readers/`):

- dry PLC and gate C: `passed:false, complete:false`, with the failure as the reason (revision 7 as declared);
- job, ROS 2 and wet readers: pass on the short prefix;
- boundary, dose, filling and packaging: fail (incomplete);
- filled-grip: stops on the missing `result.json`.

**Revision 10 (declared before smoke_v5).** In `supply_step`, both `supply_events += X` become
`supply_events.extend(X)`. This mutates the enclosing list, with no change in meaning. Nothing else changes: plan,
build, arguments and revisions 1 to 9 stay as they are.

**smoke_v5.** It runs only after revision 10 is applied, with the same launcher (`-Step run -Series smoke_v5
-Build v2`), taking the runtime lock. The lock may be queued behind W5 and the merge-check v2. smoke_v5 is the last
series in this budget.

### smoke_v5 (4 December, lock taken 10:12 after 79 min behind the merge check v2; run until 12:56 local; revisions 1 to 10)

**Outcome.** The run went much further. It failed at simulated 475.6 s (tick 285,360):

    ImageRefused: body without an identity slot in a zone image: A000   (dry_plc.zone_fields, block C, outbound images)

This is finding 9: the boundary-collected body is still in the zone image. At tick 285,330 the PLC requested
collection of A000 from GOOD_07 (`boundary_collection_requested`, rested 36,000 ticks), and at tick 285,360 it was
shipped:

1. The driver's `boundary_step` moved A000 to the dock end plus 1 m. It stays in the lane, at deck height and at
   rest, with simulation disabled.
2. The shipment freed A000's identity slot (S1 W4).
3. The next block-C image still listed A000, because `instrument_image`'s `stopped` set has no x-range test.

This is the same mechanism as the parked supplier stock (revision 6, smoke_v3), now on the exit side. It is a second
instance of the open S1 question recorded with revision 6: no zone x-range test on `stopped`. This revision budget
does not fix it (see proposed revision 12).

**Readers.** Every declared reader ran (`smoke_v5_readers/`). There is no `result.json`, so:

- dry PLC and gate C report `complete:false`;
- the boundary, filling, packaging and dose readers fail;
- the job, ROS 2 and wet readers pass.

The dry-PLC transport carried K 9,513, C 9,512 and S 4,756 transactions, with 0 mismatches, 0 echo errors and
0 safe latches. The mean exchange was 15.6 ms and the maximum 70.6 ms.

**What the run shows, read from its raw records** (development, unadmitted):

- **W2 ingress.** There were 14 boundary bodies: A009 to A015 and B009 to B015.
  - Each was supplied at STAGE08 with the infeed free and the belt stopped.
  - Each was confirmed 60 ticks (0.1 s) later with a support force of 1.10 N.
  - Supplier stock fell from 21 to 14 per lane.
- **W2 lid refill.**
  - Lane A refilled once at tick 232,680 and lane B once at tick 234,960.
  - Each refill took the magazine from 1 to 6 lids, with the capper idle, 5 lids supplied and 19 left in the pool.
- **W4 `bind_entry`.** The S block wrote 14 `IdBind` words, one per supplied body. Each was written once, in the block
  of its entry confirmation (codes 1010 to 1016 and 2010 to 2016). There was no identity fault until the exit-side
  image of finding 9.
- **W1 collection and dock_full.**
  - A000 went to GOOD_00 by robot (receiver claim at tick 181,020), was collected from GOOD_07 and shipped at tick
    285,360.
  - B000 was claimed at GOOD_00 at tick 270,300.
  - No `dock_full` refusal occurred. With one shipment, a back-pressure test was out of reach.
- **Robot cycle** (600 ticks per simulated second). The first pick was at 150.1 s (A) and 150.9 s (B).
  - Each body took about 149 s from the loading controller's `PICK_HOVER` until it was idle again after the same-body
    unload:
    - A000: tick 97,920 to tick 187,200;
    - B000: tick 187,230 to tick 276,480.
  - The unload part, from `same_body_unload_started` to `reported_order_receiving_complete`, took 63.5 s per body:
    - A000: tick 149,130 to tick 187,200;
    - B000: tick 238,410 to tick 276,480.
  - So one robot serves about one body per 149 s, against a filler cycle of about 70 s per lane.
- **Capacity.**
  - 6 fills and 6 closures per lane by 475 s.
  - 2 orders received, 1 package shipped.
  - Startup until the lock: 79 min. The run itself took about 164 min of wall time for 475.6 s simulated, about 0.05 ×
    real time.
  - This is not a throughput measurement: the single robot (about 149 s per body) was the bottleneck, and the run
    ended at the first exit.
- **Filler times against receiver (buffer) mass** (`filler_head.log`). Fill times rise as the receiver drains:
  - lane A: 34.9 s, then 35.2, 35.6, 36.0, 36.4 and 36.8 s, as the buffer fell from 19.73 kg to 13.76 kg;
  - lane B: 35.6 s, then 35.9, 36.4, 36.8, 37.2 and 37.6 s, from 17.76 kg to 11.79 kg;
  - the mean nozzle flow fell from 0.0288 to 0.0273 kg/s (A) and from 0.0282 to 0.0267 kg/s (B);
  - there was no inlet mass at the fill end, so no refill reached the receiver within 475 s.
- **D3 load path, from `handling_physical_events.json`:**

  | Receipt | Body weight | Ledge normal | Grip vertical | Lift | Body offset in the tool |
  |---|---|---|---|---|---|
  | A000 robot receipt | 10.97 N | 11.58 N | 11.69 N | 0.122 m | about 5 mm |
  | B000 robot receipt | 10.97 N | 11.70 N | 11.21 N | | |

  At both Q502 receipts the Q502 support was 11.11 N and 11.10 N, with zero grip load.

**Revision 11 (reader, declared here before it is applied).** `audit_filled_grip` used to stop on a missing
`result.json`. Like the readers under revision 7, it now judges an incomplete run:

- `r` is `{}`;
- a check `run_complete:false` is added;
- `complete:false` and the reason are reported;
- the load-path statistics are still computed from `handling_physics_witnesses`.

Its verdict on such a run is always `passed:false`. smoke_v4 and smoke_v5 are re-read with it.

**Proposed revision 12 (driver, not applied; the series budget is spent).** `instrument_image` would skip bodies in
`boundary_removals`, the mirror of revision 6. The general alternative is the open S1 x-range test on `stopped`,
which would cover both revision 6 and revision 12. This is for the coordinator to choose. A smoke_v6 with revision 12
would be expected to reach further exits and the first `dock_full`.

**Revision 11 applied; D3 re-read** (`*_readers/filled_grip_readback_rev11.json`). On smoke_v5 there are 2 bodies and
4 carries: the load to Q502, then the unload to outbound.

- **Contact instruments.** 57,077 contact-point frames, no missing point pairs. The point sums match the jaw forces to
  within 3.2e-6 N, and the ledge points lie within 1.0 mm of the start-of-step poses.
- **Ledge share.** Of 1,302 six-frame blocks (651 per body), 12 fall below the declared minimum of 0.8, on the
  vertical impulse share or on the mean ledge weight fraction:
  - 3 blocks on A000 and 9 on B000;
  - the lowest share is 0.69 and the lowest mean weight fraction 0.56;
  - per-frame ledge share runs from -0.001 to 5.15, and side friction from -0.55 to 1.05 of the weight.
- **Body in tool.** It moves 0.48 mm and 0.73 mm on the load carries, within the 1 mm bound. On the unload carries it
  moves 12.1 mm and 11.5 mm, more than 11 times the bound.
- **Lid contact.** Tool-lid contact stays at 0.0 N on every frame, and no lid touches the floor.

On D3, then, the ledge carries the body on the load carry. On the unload carry the body shifts about 12 mm in the
tool, and in about 1 % of blocks the ledge share dips below 0.8. These are development numbers, not a verdict.

Two of the reader's checks fail only because `result.json` is missing: `hold_lock_profile_snapshot` and
`lid_contact_instrument_recorded`. smoke_v4 has no lifted body, so it has 0 judged blocks.

## Second continuation (4 December, after merge 8dd1418): revision 12 and smoke_v6

The branch fast-forwards to codex/native-factory-loop at 8dd1418, which already contains M1e-a through a2dea1e. The
fast-forward touches only documents and W3b merge-check evidence, so the EOL byte mirror (finding 3) is unaffected.

**Revision 12, narrow form (declared before it is applied; chosen by the coordinator).** A zone sensor sees no body
that `boundary_step` has collected at the boundary, that is, no body in `boundary_removals`. Such bodies have been
moved beyond the dock end and their simulation is disabled. This mirrors revision 6: there, the supplier's parked
stock is beyond the entry boundary; here, a collected body is beyond the exit boundary.

The two filters move out of the Isaac driver into a pure helper, `sim/materialflow/zone_visibility.py`, with an
offline unit test (`tests/test_m1ea_zone_visibility.py`). The test rebuilds finding 9 without Isaac:

1. Build the dry PLC's slot table.
2. Free A000's slot, as on shipment.
3. Put A000 in a stopped set and build the outbound zone image.

With the revision-6 filter alone, the image is refused (`ImageRefused`). With revision 12, A000 is not sensed, and
the image encodes.

The general zone x-range test on `stopped` remains the open S1 question, recorded with revision 6. Revision 12 does
not settle it. Body handling elsewhere is unchanged: the removal itself, the custody record and the PLC's slot free
on shipment.

**smoke_v6.** It runs with the same launcher (`-Step run -Series smoke_v6 -Build v2`), under the runtime lock, with
revisions 1 to 12 and the dev1 plan unchanged. The budget is one series. A smoke_v7 is allowed only if smoke_v6 fails
before 600 s simulated on a new driver-only or reader-only fault, fixed by a revision declared here first.

### smoke_v6 (4 December; lock taken 14:50 after 105 min; run until 17:31 local; revisions 1 to 12)

**Run inputs.** For the run, the regenerated `plc/plant_gc` was put back in the working tree: `gen_plant_gc_plc.py`
on `manifest_probe_v2`, giving `PlantControl.st` da625cd2… and `plan_constants.json` 24a790af…, the same as the v2
build receipt. A stub probe of the revision-12 driver (`manifest_probe_rev12`) passed the F1 and manifest checks
(exit 97), and its manifest snapshots `zone_visibility.py`.

**Outcome.** smoke_v6 failed exactly as smoke_v5 did: `ImageRefused A000` in block C, at 475.6 s (tick 285,360), one
block after A000 was shipped from GOOD_07. The two runs are identical up to the fault:

- dry-PLC transactions K 9,513, C 9,512 and S 4,756, with 0 mismatches and 0 latches;
- the same 14 boundary entries, 2 lid refills and boundary events, at the same ticks.

So revision 12 did not change behaviour up to that point.

**Finding 10 (a diagnosis error, recorded as such).** smoke_v5 was attributed to `instrument_image`, but that
function builds only the inbound and station images. The outbound images go into `dry_loop.scan_c` at
`native_robot_cycle.py` line 909, and they come from `OutboundScene.instruments` in `native_receiving.py`. That
function has the same missing y-range test on `stopped`, so the collected A000, parked past the dock end and at rest,
still reads as stopped. The revision-12 unit test passed because it tested the helper, not the call site that built
the refused image.

**Readers.** Every reader ran (`smoke_v6_readers/`), with the same verdicts as smoke_v5:

- job, ROS 2 and wet readers pass;
- dry PLC, gate C and filled-grip (revision 11) report `complete:false`;
- the rest fail as incomplete.

**Revision 12b (declared before it is applied; granted by the coordinator as completion of the same fault, not as a
new budget item).** It covers only the dry-PLC call site, line 909:

    outbound_scene.instruments(zone_visibility.sensed(items,None,removed=boundary_removals),...)

Collected bodies are then also invisible to the outbound zone sensors. What stays as it is:

- `native_receiving.py`;
- the other call sites, lines 922 and 946 (the S0 outbound-control modes, which have no slot encoder);
- the entry images. They come from the same call, so they no longer see collected bodies either. Entry readings use
  only the first outbound zone, which a collected body never occupies.

The general zone x-range test remains the open S1 question. It now has three instances: inbound parked stock
(revision 6), and collected bodies in the station images (revision 12) and in the outbound images (revision 12b).

The offline test gains a source-text check that the block-C call site passes the sensed items.

**smoke_v7.** It runs on the same base, with no merge of 56ec70b, the same v2 build, and revisions 1 to 12b, under
the runtime lock. If it stops before 600 s simulated for any other reason, the series ends and is reported without a
further revision.

### smoke_v7 (4 to 5 December; lock taken 17:53 after 18 min; wall limit at 04:01 local; revisions 1 to 12b)

Interim record, written while the run was going (5 December, 00:50 local):

smoke_v7 took the runtime lock at 17:53 on 4 December, after waiting 18 min. Revision 12b works: the run went through
A000's boundary shipment at 475.6 s, where smoke_v5 and smoke_v6 stopped.

| Local time | Simulated time | Fills (A/B) | Closures (A/B) | `failure.json` |
|---|---|---|---|---|
| 4 Dec 22:31 | 822 s | 8/8 | 7/7 | none |
| 5 Dec 00:50 | 1,216 s | 10/9 | 9/8 | none |

The run advances at about 2.8 simulated seconds per wall minute. The 36,000 s wall limit (`--maximum-wall-s`) will
therefore end it at about 03:53 on 5 December, before the 3,500 s simulated limit. The final outcome, the readers and
the evidence follow when it ends.

**Outcome.** smoke_v7 ran to the 36,000 s wall limit and ended at 1,741.9 s simulated (tick 1,045,120), at 04:01
local on 5 December. It wrote `result.json` and no `failure.json`; the driver exited 0 and the launcher released the
runtime lock. The series exit code is 1 only because the run is unfinished: `component_expectation_met` and
`component_endpoint` are false, and `failure_reason` is empty. There was no new finding and no fault of any kind.

**How far it got.**

- **W2, boundary supply.** 24 bodies entered (12 per lane), each confirmed, with nothing pending. Lids were refilled
  three times: lane A at ticks 232,680 and 861,600, and lane B at tick 234,960, each from 1 to 6 lids.
- **W4, identity slots.** 24 `IdBind` writes, each at its entry-confirm tick. No `ImageRefused` and no other identity
  fault.
- **Fills and closures.** 11 fills per lane completed (A000 to A010, B000 to B010):
  - fill time grew from 34.9 to 39.1 s on lane A and from 35.6 to 40.1 s on lane B, as the buffers fell from
    19.73 to 8.74 kg and from 17.76 to 6.77 kg;
  - no inlet mass arrived at any fill end, so no wet refill reached a receiver in 1,742 s.

  At the end filler A was in FILL and filler B was DONE, and both cappers were DONE. The first caps were at 85.1 and
  85.8 s, and the first picks at 150.1 and 150.9 s.
- **Robot and exports.** 10 bodies were received at GOOD_00 and exported over the plane (A000 to A004, B000 to B004),
  alternating lanes. At the wall limit the robot was in `U_Q_HOVER` on A005.
- **W1, boundary collection.** There were 9 collection requests and 9 shipments from GOOD_07 (A000 to A004,
  B000 to B003):
  - the first shipment was at tick 285,360 (475.6 s) and the last at tick 999,690 (1,666.2 s);
  - in steady state shipments are 89,280 ticks (148.8 s) apart, about 24 per hour, and the line runs at the pace of
    this chain: after A007 each lane fills about every 298 s;
  - B004 was exported at tick 1,013,195 (1,688.7 s) and was still on its way to GOOD_07 at the wall limit;
  - there was no `dock_full` (`boundary_first_dock_full_tick` is null) and no back-pressure pause, so the outbound
    dock never filled at this pace.
- **Physics.** No falls, overlaps, lid floor contacts or robot fixture contacts, and the maximum tool-lid contact was
  0.0 N.
- **Dry PLC.** K 34,837, C 34,837 and S 17,418 transactions were all acknowledged, with 0 mismatches, 0 echo errors and
  0 latches. The exchange took 14.6 ms on average and 239 ms at most.

**Readers** (`smoke_v7_readers/`, all run after the lock was released; recorded in
`docs/evidence/s1-m1ea-20261204/smoke_v7/`).

| Reader | Verdict | Failing checks and cause |
|---|---|---|
| job, ROS 2, wet | pass | none |
| dose coupling | pass | D1 to D7 all true (D4 and D5 now hold: 22 doses equal 22 fills) |
| recording | pass | 871 frames, 0.1 to 1,740.1 s |
| dry PLC | fail | `one_transaction_per_block_scan_in_order`: reader only (finding 11) |
| gate C | fail | `G3_command_to_physical_response`: 2 belt pairs at the wall limit (finding 12) |
| boundary sink | fail | `run_completed_without_fault`, `every_export_shipped_and_every_shipment_exported`: the wall limit (B004 still in transit) |
| filling, packaging | fail | `ValueError('Undeclared non-dry transfer')`: invoked without robot-cycle flags (finding 13) |
| robot cycle | fail | the wall limit, D-scope checks and `continuous_original_body_motion` (below) |
| filled grip (D3) | fail | `ledge_block_impulse_share_and_mean`, `body_in_tool_motion_bound` (below) |

**Finding 11 (dry-PLC reader).** The transaction sequence is a 16-bit register that wraps: `seq % 65535 + 1` in
`dry_plc.py`. Row 65,536 (frame 157,290) carries seq 1 again. The reader requires `seq == i + 1` over the whole
trace, so it fails on any run longer than 65,535 transactions, which is about 1,311 s on D1 (50 transactions per simulated second). The frames and blocks
match the expected schedule exactly (87,092 of 87,092), and every acknowledgement and echo check passes. The fix would
be reader-only: compare against `i % 65535 + 1`.

**Finding 12 (gate C reader).** Of 1,948 belt-speed pairs, 1,946 respond within the 0.2 s bound (the slowest takes
0.1 s). The 2 without a response are STAGE01_A and STAGE02_A, commanded from 0 to 0.04 m/s at 1,741.8 s, one sample
before the last. They had no time to respond. All other witnesses are within bound: filler mechanism 135 of 135,
dosing head 45 of 45, wet valve 65 judged (plus 18 receipt-only) and robot goal 189 of 189. The fix would be
reader-only: treat a command closer than its bound to the end of the trace as receipt-only, as wet valves already are.

**Finding 13 (launcher reader invocation).** `audit_native_filling` and `audit_native_packaging` are called from
`launch_m1ea_20261204.ps1` through their command lines. Those command lines cannot set `robot_cycle`, so the reader
rejects the first robot transfer (ROBOT to Q502). The robot-cycle reader calls the same filling and packaging audits
with `robot_cycle=True`, and there:

- the ledger, mass, centre-of-mass and inertia and bounds reconstruction errors are at most 8.9e-8;
- the only failing check is `reported_endpoint`, which is the wall limit.

The two standalone readers add nothing on D1 and should be dropped from the launcher's reader list, or given a
`--robot-cycle` flag.

**Robot cycle reader.** The finite original-body set is A000 to A005 and B000 to B004. A005 was in the robot at the
wall limit, so its Q pick and outbound place are missing, and so is its export. The checks that depend on that fail:
the order set, orders against exports, supported export, the four hand-offs per original, and the outbound stages.
`admitted_not_development_run` is false by design. Two further checks fail and are not yet diagnosed:

- `continuous_original_body_motion`, with a maximum body motion residual of 2.3 mm;
- `sequenced_receiver_binding_precedes_physical_Q_departure`.

The likely cause of both is the boundary features this pre-S1 reader does not model: the boundary-removal relocation
and the S1 receiver binding. That is not confirmed. Every reconstruction is exact or near-exact: forward kinematics
within 2.6e-5, mount within 1.9e-7, jaw load 0.0 kg, body-jaw reaction 0.0 N and force 0.0 N.

**D3, the filled grip** (development numbers, not a verdict).

- **Coverage.** 6,777 six-frame blocks over 11 lifted bodies, about 651 per body; A005 has 270 so far.
- **Ledge share.** 69 blocks (1.0 %) fall below 0.8, on the vertical impulse share or on the mean ledge weight
  fraction. Shares range from 0.69 to 1.04 and mean fractions from 0.56 to 0.80.
- **Body in tool.** Each body has two carries:
  - on the load carry (1,622 frames) the body moves 0.45 to 0.82 mm, inside the 1 mm bound;
  - on the unload carry (2,288 frames) it moves 9.6 to 14.8 mm, 10 to 15 times the bound.
- **Lid contact.** Tool-lid contact is 0.0 N on every frame, no lid touches the floor, and `tool_lid_contact_bound`
  passes.
- **Receipts.** The ledge normal ranges from 11.07 to 11.70 N against a body weight of about 10.94 to 10.97 N. The
  Q502 support is about 11.08 to 11.11 N, with zero grip load.

This is the smoke_v5 pattern repeated on 10 more bodies, so it is systematic, not incidental. The unload-carry slip is
the open D3 item.

**What smoke_v7 shows.** Revisions 6, 12 and 12b together close the identity faults on D1. The coupled single-batch
chain ran for 1,742 s simulated with no fault, through 24 boundary entries, 22 fills, 10 exports and 9 boundary
shipments. Every stop condition in the readers comes from three sources:

- the wall limit;
- three reader or launcher defects (findings 11 to 13);
- the D3 unload-carry slip, which is a physical result.

The first `dock_full` was not reached: at 148.8 s per shipment the collection chain keeps the dock clear.

**Recommended next steps** (for the coordinator):

1. **The S1 zone-visibility question.** Decide whether S1 adopts the general zone x/y-range test on `stopped` in
   `instrument_image` and `OutboundScene.instruments`. It would replace the three point fixes (revisions 6, 12 and
   12b), but it changes `native_receiving.py`.
2. **Reader revision 13**, declared before it is applied:
   - the dry-PLC sequence wrap (finding 11);
   - the gate C end-of-trace pairs (finding 12);
   - dropping or flagging the standalone filling and packaging readers on D1 (finding 13).

   Then re-read smoke_v7. No new run is needed.
3. **Merge 56ec70b** (W5 planned stop, F1-RH, revision 9a) and rebuild the v2 PLC from the merged templates, then
   probe the stub.
4. **Diagnose D3** on the unload carry from the stored smoke_v7 data before any further run.
5. **A dock_full test.** The first `dock_full` needs a slower collection rest or a shorter dock in a declared test
   variant, or a run longer than about 1 h simulated. At about 2.8 simulated seconds per wall minute, 3,500 s
   simulated needs about 21 h of wall time.

## Third continuation (5 December, after merge 71caefb): reader revision 13 and the smoke_v7 re-read

The branch was fast-forwarded to `codex/native-factory-loop` at 71caefb. This continuation changes readers and the
launcher's reader list only. Plant, PLC and driver behaviour stay as they are. There is no new run and no runtime
lock: the stored `smoke_v7` is re-read into `smoke_v7_readers_r13/`.

**Revision 13 (declared here, before any code change).**

- **13a, finding 11, `setup/audit_dry_plc_trace.py`.** The expected sequence of transaction `i` (0-based) becomes
  `i % 65535 + 1`, the 16-bit wrap of `DryPLCLoop` (`self.sequence % 65535 + 1`). Everything else in
  `one_transaction_per_block_scan_in_order` stays the same: the frame and block schedule, and the tolerance of 3
  missing trailing transactions. On a run with fewer than 65,536 transactions the two forms are identical.
- **13b, finding 12, `setup/gate_c_evidence.py`.** A witness pair becomes receipt-only, and is flagged
  `end_of_record: true`, when both of these hold:
  - its command is closer to the end of the recorded trace than its response bound;
  - no response is recorded.

  The end of the trace is the last macro sample for belts, filler mechanisms, dosing heads and robot goals, and the
  last `line_res.csv` row for wet valves, which are timed in native seconds. A pair that did respond is still judged
  on its latency, so revision 13b can only turn an unjudgeable pair into receipt-only. It cannot hide a late response,
  because inside that window any response would already be within the bound. The wet-valve receipt check and the
  robot target-leaves-hold check still cover every pair. `setup/audit_gate_c.py` is unchanged: it already skips
  receipt-only pairs when it judges bounds.
- **13c, finding 13, `setup/launch_m1ea_20261204.ps1`.** The two standalone readers `audit_native_filling.py` and
  `audit_native_packaging.py` are dropped from the D1 reader list, and the robot-cycle reader stands in for them. It
  runs the same two audits with `robot_cycle=True` and reports them under `packaging` and `packaging.filling`. The
  alternative, a `--robot-cycle` flag, was not chosen because dropping changes the least:
  - no reader file changes, so no reader hash recorded in earlier evidence changes;
  - the S0 launchers keep calling these readers on their own scopes, where they are correct.

  The audit step also gains a `-Readers` folder name (default `<series>_readers`, as before), so the re-read does not
  overwrite the first reading.

**Rehearsal (before the re-read).** The passing gate-C run `plant_gc_20261118/gc_v3`, with 40,885 dry transactions,
is re-read with the changed dry-PLC and gate-C readers. Its verdicts and counts must stay the same:

- dry PLC passes;
- gate C passes, with the same judged counts per witness.

**Offline tests.** `tests/test_m1ea_reader_r13.py` rebuilds both findings:

- 13a: a synthetic trace that wraps at 65,535 fails under the old rule and passes under 13a;
- 13b: smoke_v7's two belt pairs at 1,741.8 s fail the bound under the old rule and become receipt-only under 13b. A
  late response and a missing response in the middle of the record are still judged and still fail.

**Robot-cycle diagnosis (item 4).** Both undiagnosed checks are diagnosed from the stored data before anything else
is changed. Only a reader defect is added to revision 13, and it is declared here before it is applied.

**Robot-cycle diagnosis (from the stored smoke_v7 data; neither check is a reader defect).** Nothing is added to
revision 13.

- **`sequenced_receiver_binding_precedes_physical_Q_departure`** is the wall limit.
  - The check was replicated on `outbound_message_events.json`. All 20 messages are well formed: the layer, the
    accepted reply, the sequence and epoch echo, the age and the route are correct, and the sequence has no gap.
  - The 10 exported bodies each have exactly one `reserve_original_body` followed by one `commit_robot_delivery` on
    the same transfer. Each commit comes 1,860 to 1,865 ticks (3.1 s) before the body's Q502 departure.
  - The check fails only for A005. The reader judges every handled original, and A005 was still hovering at Q502 when
    the run ended. It had no binding and no Q departure yet.
  - This is the same truncation as the other A005 checks. The reader asks for a finished episode, and that is by
    design.
- **`continuous_original_body_motion`** (maximum residual 2.30 mm against 2 mm) is physical, and it belongs to the D3
  unload carry.
  - The residual `|Δp − v·dt|` was replicated frame by frame over 209,024 frames. It exceeds 2 mm on only 4 frames,
    and the boundary relocation and the supplied bodies contribute nothing:

    | Body | Frame | Residual |
    |---|---|---|
    | B000 | 51,722 | 2.30 mm |
    | B000 | 51,707 | 2.16 mm |
    | B004 | 194,578 | 2.14 mm |
    | A003 | 141,035 | 2.12 mm |

  - All 4 frames fall in robot custody, on the unload carry. All 25 largest residuals do too.
  - At the largest frame, B000's reported velocity points down at 0.19 m/s, in that frame and the one before, while
    its position rises by 0.5 mm. Its angular velocity is 1.6 rad/s about the horizontal axes and reverses between the
    two frames. The body is tilting and rattling between the jaws, and contact keeps correcting its position.
  - That is the same carry on which D3 measures 9.6 to 14.8 mm of body motion in the tool.
  - For comparison, gc_v3 (no slip) passed at 1.70 mm, and the S0-2N acceptance passed at 0.41 mm.

  The check sees a real discontinuity, and it should go when the D3 slip is fixed.

**Rehearsal result.** The changed dry-PLC and gate-C readers were re-run on the stored `plant_gc_20261118/gc_v3`
(`rehearsal_r13_gc_v3/`):

- **Dry PLC.** It passes with the same checks and the same transactions (K 16,354, C 16,354, S 8,177).
- **Gate C.** It passes with the same checks. The witness pairs, recount, judged counts, bound verdicts, per-witness
  summaries and causal trace are identical, and every witness has `end_of_record` 0.
- **Signal map.** Only its size differs: 615 signals against 582 stored. The signal map is built from the current
  `dry_io` and `wet_plc` register layouts, which grew with W4 and W5, and smoke_v7's first reading, at b069ebb,
  already had 607. Revision 13b does not touch it, and G2 still passes.

The verdicts are unchanged.

**Offline tests.** `tests/test_m1ea_reader_r13.py` (10 tests) and `tests/test_m1ea_zone_visibility.py` (6) pass.

**smoke_v7 re-read under revision 13** (`smoke_v7_readers_r13/`). There was no new run and no lock. The first reading
is kept in `smoke_v7_readers/`.

| Reader | First reading (b069ebb) | Re-read (revision 13) | What remains, and why |
|---|---|---|---|
| job, ROS 2, wet | pass | pass | — |
| dose coupling | pass | pass | — |
| recording | pass | pass | — |
| dry PLC | fail (sequence order) | **pass** | — (87,092 transactions, sequence wrap at row 65,536) |
| gate C | fail (G3, belt) | **pass** | — (2 belt pairs `end_of_record`; 1,946 of 1,946 judged within bound) |
| filling, packaging | fail (`Undeclared non-dry transfer`) | not run on D1 (13c) | the robot-cycle reader's `packaging.filling` fails only `reported_endpoint`: the wall limit |
| boundary sink | fail | fail | the wall limit: `run_completed_without_fault` and B004 exported but not yet shipped |
| robot cycle | fail | fail | the wall limit (A005 in the robot: order set, exports, hand-offs, stages, binding); `admitted_not_development_run` by design; `continuous_original_body_motion`: the physical D3 unload-carry rattle |
| filled grip (D3) | fail | fail | physical: the unload-carry slip, 9.6 to 14.8 mm; 69 ledge blocks below 0.8 |

After revision 13 every remaining failure comes from one of three sources:

- the wall limit, which an unfinished development run cannot avoid;
- the development-run flag;
- the D3 unload-carry slip, which shows in both the filled-grip and the motion-continuity checks.

No reader defect is left open.

## Fourth continuation (5 December, after fast-forward to 4bd679b): smoke_v8 with revision 14 (declared before the run)

**Revision 14 on D1.** Revision 14 is the ROS 2 arm velocity feedforward. Its diagnosis, criteria, its passing
confirmation `ff_on_v2` and its admission are in `S1_M1EA_D3_FEEDFORWARD_20261205_EN.md`, sections 8 to 9.1.
smoke_v8 is the first coupled D1 run with it.

**What is the same as smoke_v7:**

- the launcher and every argument: the dev1 plan `robot_packaging_native_line_hfix_s1_dev1.json`, profiles, boundary
  supply, grip hold lock, grip-load instruments, `--development-unadmitted`, 3,500 s simulated and the 36,000 s wall
  limit;
- the Isaac ROS 2 stack and one attempt.

**What is different, and only that:**

1. **`-Feedforward`.** The launcher appends `--ros2-arm-velocity-feedforward`, and its audit step also runs
   `setup/diag_d3_feedforward.py`.
2. **Cell PLC build v3.** The build v2 receipt no longer matches the checkout. Since smoke_v7's base, W5 has changed
   these sources (commits 4bc67f0, 9b808d0 and c2e6667):
   - `DryLineProgram.st.in`;
   - `dry_io.py`;
   - `gen_dry_plc.py`, `gen_plant_plc.py`, `gen_plant_gc_plc.py` and `gen_plant_c2_plc.py`.

   As the coordinator required after the 56ec70b merge, the cell PLC is rebuilt from the merged templates:
   - a new probe `manifest_probe_v3`, run with `-Feedforward`;
   - a new build `plc_build_v3`;
   - smoke_v7's `plc_build_v2` stays as its record.

   W5 appends registers and is opt-in through the plan key `planned_stop`, which the dev1 plan does not have. By W5's
   own declaration, programs generated without the key behave identically. So build v3 adds no behaviour on D1.

   The launcher's `-Build` set gains `v3`, and nothing else in it changes. The regenerated `plc/plant_gc` stays in the
   working tree for the run and is restored afterwards, as before.

**Readers.** The revision-13 reader set (dry PLC with 13a, gate C with 13b, no standalone filling or packaging
readers under 13c) and `diag_d3_feedforward`, into `smoke_v8_readers/`.

**Criteria for smoke_v8, fixed now.** All four must hold:

1. **D3 in-tool motion.** On every judged carry, load and unload, the body moves at most 1 mm in the tool. This is
   `audit_filled_grip` `body_in_tool_motion_bound` (`body_in_tool_motion_max_m` 0.001), read per carry. smoke_v7's
   unload carries reached 9.6 to 14.8 mm.
2. **Motion continuity.** The robot-cycle reader's `maximum_body_motion_residual_m` is under 2 mm, so
   `continuous_original_body_motion` holds. smoke_v7 had 2.30 mm.
3. **No new fault before the wall limit.** No `failure.json` and no native, driver or identity fault. The run ends
   only at the wall or simulated limit.
4. **Joint velocity (criterion 4').** From `diag_d3_feedforward` on the coupled attempt:
   - 4'a: the pre-step velocity-target readback is within 1e-6 rad/s of the command on every recorded frame, every
     motion has a nonzero command, and the position target equals the controller reference within 1e-6 rad;
   - 4'b: the RMS of PhysX minus encoder joint velocity is at most 0.03 rad/s on every moving joint in each motion
     group (approach, load and unload).

**Expected, not a criterion.** At about 2.8 simulated seconds per wall minute, the 36,000 s wall limit again ends the
run near 1,700 s simulated. So these will fail on the wall limit, as on smoke_v7, and that is expected:

- the boundary reader's completion and its export-to-shipment check;
- the robot-cycle completion checks (the finite order set, exports, the four hand-offs and stages, and the receiver
  binding of the body in the robot at the end);
- `admitted_not_development_run`, by design.

The ledge-share check (`ledge_block_impulse_share_and_mean`) is reported, not judged here. It belongs to D3's own
criteria, and `ff_on_v2` passed it on one body.

**Attempt policy.** One attempt, under the runtime lock. If it stops before the wall limit on a new fault, the fault
is recorded and diagnosed from the data, and there is no second run in this item.

### smoke_v8 (5 December; 13:27 to 23:35 UTC; wall limit; revisions 1 to 14, build v3)

**How it ran.** One attempt under the runtime lock: probe `manifest_probe_v3`, build `plc_build_v3`, the run, the
revision-13 readers plus `diag_d3_feedforward`, then the restore of `plc/plant_gc`. The attempt reached the wall
limit at 1,771.4 s simulated (17,714 samples, 212,568 frames, 169.4 ms per frame). It is classified `final`, with
`activated` true, no startup exception and `result.json` written. Exit code 1 means only that the component endpoint
was not reached, the same as smoke_v7. The startup line "Windows fatal exception 0xc0000139" is also in smoke_v7's log,
and the run continued past it.

**The four declared criteria: all pass.**

| # | Criterion | smoke_v8 | Bound | smoke_v7 |
| --- | --- | --- | --- | --- |
| 1 | D3 in-tool motion, per judged carry | max 0.050 mm over 22 carries; `audit_filled_grip` passed and complete, 7,026 judged blocks, 0 failing | at most 1 mm | unload 9.6 to 14.8 mm |
| 2 | Motion continuity | `maximum_body_motion_residual_m` 0.41 mm; `continuous_original_body_motion` true | under 2 mm | 2.30 mm, false |
| 3 | No new fault before the wall limit | no `failure.json`, no fall, no overlap, `no_native_failure` true; ended at the wall limit | none | none |
| 4'a | Pre-step readback, nonzero command, position target | readback max 5.95e-8 rad/s; 195 motions, none with a zero command; position target max 1.2e-7 rad | 1e-6 | not run |
| 4'b | RMS of PhysX minus encoder velocity, per group | approach 0.0076, load 0.0079, unload 0.0074 rad/s | at most 0.03 rad/s | not run |

The ledge-share check is reported only. It holds inside `audit_filled_grip`, which passed with every check true.
Maximum tool-lid contact is 0 N.

**Effect on the cycle reader.** `sequenced_receiver_binding_precedes_physical_Q_departure` now holds; it failed on
smoke_v7. It shares the D3 cause: the unload slip moved the body before the receiver binding.

**Other readers.**

| Reader | Result | Failed checks |
| --- | --- | --- |
| dose, dry PLC (13a), gate C (13b), job, ROS 2, wet, recording (886 frames) | pass | none |
| filled grip (`audit_filled_grip`) | pass, complete | none |
| boundary | fail, expected | `run_completed_without_fault` and `every_export_shipped_and_every_shipment_exported` (9 of 10 exports shipped at the wall limit) |
| robot cycle | fail, expected | `conservative_fill_closure_and_global_custody`, `original_both_lane_order_set`, `reported_orders_and_actual_exports_agree`, `supported_original_body_export`, `all_four_robot_handoffs_per_original`, `all_supported_outbound_stages_before_export`, `admitted_not_development_run` |

All of the expected failures are completion checks on the finite order set, and the run ended at the wall limit as the
declaration predicted. The handling state at the end is A005 in `U_Q_HOVER`, with no fault. A005 has neither its
physical export nor its outbound place hand-off. The conservative fill closure fails on the packaging reader's
`reported_endpoint`, the same as on smoke_v7. Revision 13c keeps that reader inside the cycle audit.

**Finding.** Revision 14 removes the D3 unload slip in the coupled D1 run. The maximum in-tool motion drops by more
than two orders of magnitude. The motion-continuity and receiver-binding checks, which failed on smoke_v7 because of
the slip, now hold. No new fault appeared in 1,771 s simulated. What remains on D1 is completion: boundary and
robot-cycle completion are still out of reach of the 36,000 s wall limit at this wall speed (see the next section).

**Evidence.** `docs/evidence/s1-m1ea-20261204/smoke_v8/` holds the sanitised run files, the reader outputs under
`readers/`, and `result_extract.json`, which carries the SHA-256 of the full `result.json`. The full `result.json` and
`witnesses.json` stay under `outputs/` because of their size.

## Wall-speed profile of smoke_v7 (read-only, written while smoke_v8 ran)

**Scope.** Where smoke_v7's wall time went, from its stored data only. No new run, no lock, no behaviour change; the
offline benchmarks replay stored records or synthetic arrays of the declared shapes and touch no Isaac process. The
scripts and their outputs are in `docs/evidence/s1-m1ea-20261204/speed_profile_v7/`.

**Rate.** 209,022 physics frames (dt 1/120 s) in 35,999 s of wall time: 172.2 ms per frame, 0.048 of real time. The
rate falls during the run, from 154.6 ms per frame over the first 100 simulated seconds to 182 ms per frame after
1,200 s. Before the first frame, startup took about 512 s more: the native line's pre-join (29,318 native steps,
449 s) and the ros2_control bring-up.

**The step change came with M1e-a.** The same driver ran every earlier coupled run at 63 to 74 ms per frame (gate C
gc_v3 71.4; S0-1N acceptance_v5 68.8; S0-2N acceptance_v1 74.1; D3 ff_on_v2 63.0, with the grip-load instruments and
the grip hold lock). smoke_v5 to smoke_v7 ran at 162 to 172 ms per frame, and smoke_v7 already ran at 153 ms per frame
while only the 18 initial bodies were enabled. What M1e-a adds is the S1 boundary supply. Its pool parts are parked,
invisible and simulation-disabled, but they stay registered in every per-frame view and loop: 60 bodies and 60 lids
(30 per lane), against 18 bodies and 6 lids in gate C. The capper's lid-by-body pair loop, for example, grows from 108
to 3,600 pairs per frame.

**Attribution per frame (smoke_v7 average, 172 ms).**

| Part | ms per frame | Share | Source |
|---|---|---|---|
| Isaac physics (PhysX CPU step) | about 5 to 10 | 3 to 6% | ros2_control settle stage: 360 bare steps at 10.2 ms each (pool parts still simulated) against 5.0 ms in gc_v3 |
| Dry PLC exchange (Modbus to OpenPLC in WSL) | 6.1 | 3.5% | 87,092 exchanges, mean 14.6 ms (p50 13.9, p99 20.7) |
| Dry PLC scan work around the exchange | about 4.8 | 2.8% | regression: 1.8 ms of wall per exchange-millisecond |
| Wet native line (OpenModelica owner, wet PLC inside) | 0.9 | 0.5% | 17,422 coupled steps, mean 10.6 ms; DASSL solver 12.5 s for the whole run |
| Driver's 0.1 s control scan (controller, observers, contents, trace, wet bridge) | 9.4 | 5.5% | regression: 112.7 ms per scan; the native step is about 11 ms of it |
| ROS 2 job server | under 0.3 | under 0.2% | 190 job-carrying scans, 48.9 s in all; plain scans are not timed and sit in the constant |
| Native recorder | 0.6 | 0.4% | regression: 154 ms per capture, one capture per 240 frames |
| Witness JSON and gzip (six streams) | 7 at 300 s, 12.6 at 1,500 s | 4 to 7% | stored records re-serialised; level-9 gzip alone is 4.2 then 8.8 ms |
| Per-frame Python over every registered part | about 27 | 15% | offline replicas: `snapshot()` 11.0 ms (3.2 at 18 bodies), capper `read()` 14.6 ms for two lanes (1.4 in gate C), lid and jaw contact loops 0.9 ms |
| Not attributed | about 95 to 100 | 55 to 60% | `app.update()` (Kit loop, viewport render, OmniGraph `/clock`, controller-manager update); the per-frame handling and outbound observers and outbound instruments with zone visibility; the Q502 scene read; garbage collection |

**Within the run.** A least-squares fit over 34,826 six-frame scan intervals (R² 0.19, with the activity terms above)
gives two trends:

- 0.64 ms per frame for each enabled body. Going from 18 to 34 bodies adds about 10 ms per frame.
- A drift of 12 ms per frame per 1,000 simulated seconds that does not depend on the body count. The handling
  witness grows from 13 to 78 KB per frame between 300 s and 1,500 s, and in-memory event logs grow (the reservation
  log is 87 MB). Garbage collection over that growing heap is a likely part of the drift.

ROS 2 and the native wet line are not the bottleneck. Physics is a small share. The PLC exchange is about 6%.

**Proposed speed-ups.** Each is to be declared before use. The first three leave every recorded value and decision
unchanged.

1. **Vectorise the per-frame loops and reuse unchanged rows (identity-safe).**
   - `snapshot()`: one vectorised nonzero mask per contact matrix replaces the per-pair `np.linalg.norm` calls. A
     row whose raw inputs (pose, velocity, contact and friction rows) are bitwise unchanged since the last frame is
     reused, which covers every parked pool part.
   - Capper `read()`: a conservative vectorised distance prefilter. Only pairs certainly beyond 0.2 m by a margin are
     skipped; the rest keep today's exact test. The lid bounds are computed in one batched product.
   - `forces()` and the lid, jaw and Q502 loops visit only nonzero contact counts.

   Measured on replicas: about 25 ms per frame (snapshot 11.0 to 0.3 ms; cappers about 14.6 to 2 ms).
2. **Witness gzip level 9 to level 1 (identity-safe).** Applies to the trace, capper, handling and Q502 streams (the
   outbound stream already uses level 1). The decompressed bytes are identical; the files are about 25% larger.
   Measured gain: 3.3 ms per frame at 300 s and 6.9 ms at 1,500 s. A writer thread for the compression (zlib releases
   the GIL) would add about 2 ms more.
3. **`gc.freeze()` after setup, plus a higher generation-2 threshold (identity-safe; memory only).** This targets
   the drift, up to 12 ms per frame late in the run. It must be measured.
4. **A declared profiling smoke first.** About 120 to 300 simulated seconds of D1 with the same arguments, plus
   section timers (`perf_counter` around the physics step, `app.update()`, the state reads, cappers, observers,
   witness writes and the dry, wet and job scans), written to a separate profile file. This resolves the 95 to 100 ms
   that is not attributed. A sampling profiler attached from outside would need no code change, but none is
   installed.
5. **Render only for captures (declared; the evidence images change).** The viewport renders on every
   `app.update()`, but only every 240th frame is captured. Disabling viewport updates between captures leaves
   physics and the manual-clock contract alone. Because the renderer carries temporal history, the PNG bytes would
   change, so this is declared as an evidence-image change; the images are not judged. The gain is unknown until
   item 4 measures `app.update()`.
6. **Not identity-safe; listed for completeness.** Dropping parked pool parts from the per-frame witness and observer
   sets would remove most of the step change, but it changes the evidence content and its readers. The dry exchange
   is 3.5 times the wet one (p50 13.9 against 4.2 ms). It waits on the OpenPLC scan across the Windows-to-WSL
   boundary, and shortening that wait would change PLC timing, so it is not proposed.

**Expected effect.**

| Change | ms per frame | Speed-up | Note |
|---|---|---|---|
| Items 1 and 2 | about 140 | about 1.2 times | 172 ms before, measured parts only |
| With item 3 | lower again late in the run | | if the drift is GC |
| With items 4 and 5 | possibly 80 to 100 | | depends on what item 4 finds in `app.update()` and the observers |
| Floor | about 65 to 75 | | the earlier runs' rate with 18 bodies |

**What this means for the wall limit.** A full 3,500 s simulated run is 420,000 frames:

| Rate | Wall time |
|---|---|
| Today | about 20 h |
| Items 1 and 2 | about 16 h |
| 90 ms per frame | about 10.5 h |

So boundary and robot-cycle completion also need a raised `--maximum-wall-s` or the C3 segmented restart. Both are to
be declared.

**Verification of identity.** The D3 runs showed that a rerun is byte-identical: `ff_on_v2` reproduced `ff_on_v1` byte
for byte. So items 1 to 3 can be checked by rerunning a short D1 segment before and after the change and comparing
every output byte for byte, with the gzip streams compared after decompression.

## Fifth continuation (5 December, after merge 5b52e7e): speed revision 15 (declared before any change)

**Goal.** Make D1, and later the S1 campaigns, fast enough to reach completion. smoke_v7 and smoke_v8 ran at 172 and
169 ms per frame, so the 36,000 s wall limit ends them near 1,750 s simulated. Revision 15 adopts proposals 1 to 3 of
the wall-speed profile, which must leave every recorded value unchanged, and runs proposal 4, the profiling smoke.
Proposal 5 is declared later, as a separate evidence-format change, only if the profile shows that it is clearly
worth it. The base is 5b52e7e. No plan, PLC, controller, physics or reader change is part of revision 15.

**15a. Vectorised per-frame loops with reuse of unchanged rows.** Every item keeps the old arithmetic on the values
it keeps, so the results are equal bit for bit. The pure parts move into a new module,
`sim/materialflow/frame_fastpath.py`, so they can be tested without Isaac.

1. **Friction sums.** These are in `native_robot_cycle.snapshot()`, `CapperScene.forces()` and the lid-sensor loop.
   - Only `(i, j)` cells with a nonzero patch count are visited, in the same row-major order.
   - Each sum is the same slice sum as before.
   - Cells with a zero count stay zero, as before.
2. **Contact dictionaries in `snapshot()`.** These are `support_forces_N`, `mechanism_contact_forces_N`,
   `handling_contact_forces_N` and `friction_forces_N`.
   - A row whose three components are all zero has norm 0 and never passed the `> 1e-8` test. A vectorised "any
     component nonzero" mask skips it.
   - Every other row keeps the exact per-row `np.linalg.norm(...) > 1e-8` test, so keys, order and values are the
     same.
3. **Body AABB reuse in `snapshot()`.**
   - Per body, the rotation and the world AABB are reused when the float32 position and quaternion rows are bitwise
     equal to those of the previous frame.
   - Otherwise they are computed by today's code.
   - This covers every parked pool body.
4. **`CapperScene.states()`.** The pose and velocity arrays are converted to Python floats once per array
   (`astype(float).tolist()`) and then indexed. The values are the same as the per-row conversion.
5. **`CapperScene.read()` pair loop.**
   - A batched lid-to-body distance skips a pair only when it exceeds 0.2 m + 1e-6 m. The margin is many orders of
     magnitude above the rounding difference between the batched and the per-pair norm.
   - Every other pair keeps today's exact `np.linalg.norm(...) > .2` test, in the same lid-then-body order.
   - So `seat_geometry`, `law.observe` and the fastener callback are called in the same order with the same
     arguments.
6. **`CapperScene.read()` lid bounds and support sums.**
   - The eight corner points of a lid are reused when its `p` and `q` lists equal those of the previous frame.
     Otherwise they are computed by today's code.
   - `contact + friction` is formed once per read instead of once per lid. It is the same elementwise sum.
7. **Lid-sensor loop in the frame loop (grip-load instruments).** A cell with a zero patch count and an all-zero
   normal row has a total of exactly zero, so norm 0, and is skipped. Every other cell keeps today's exact code.

**15b. Witness compression level 1.**

| Stream | Before | After |
|---|---|---|
| `trace.jsonl.gz` | default level 9 | `compresslevel=1` |
| `capper_physics_witnesses.jsonl.gz` | default level 9 | `compresslevel=1` |
| `handling_physics_witnesses.jsonl.gz` | default level 9 | `compresslevel=1` |
| `q502_physics_witnesses.jsonl.gz` | default level 9 | `compresslevel=1` |
| `dry_plc_trace.jsonl.gz` | default level 9 | `compresslevel=1` |
| `outbound_physics_witnesses.jsonl.gz` and `ros2_velocity_feedforward.jsonl.gz` | already level 1 | unchanged |

The decompressed bytes are unchanged, and the files grow by about 25%. Every reader opens them with `gzip`.

**15c. Garbage collection.** At the start of the frame loop, after setup and before the first frame, the driver calls
`gc.collect()`, `gc.freeze()` and `gc.set_threshold(700, 10, 100)`. The generation-2 threshold rises from 10 to 100.
This changes memory management only, not any value.

**15d. Section timers (proposal 4), opt-in.** A new flag, `--profile-sections`, is off by default. With the flag off,
nothing is timed and nothing is written. With the flag on:

- **Section laps.** `time.perf_counter()` laps time each part of the frame loop:
  - the physics step and `app.update()`;
  - `snapshot()`, `robot.read`, the lid sensors and the Q502 read;
  - the capper read, witness and scan;
  - the dry PLC blocks K, C and S;
  - the handling and outbound observers, the outbound instruments, the boundary step and the job scan;
  - each witness write, the wet step, the macro images, the overlap check, the recorder and the progress write.
- **Garbage collection.** A `gc.callbacks` hook times each collection per generation.
- **Output.** Totals and per-frame means go to a separate file, `profile_sections.json`, rewritten every 1,200 frames
  and at the end.
- **Render benchmark.** After every other output is written and closed, the driver times 600 `app.update()` calls
  with the active viewport's updates enabled and 600 with them disabled. The timeline is paused and physics is not
  stepped. This separates the render share of `app.update()`.

**Launcher.** `setup/launch_m1ea_20261204.ps1` gains three options:

- `-MaxSimS`, default 3500 (today's value);
- `-Profile`, which appends `--profile-sections`;
- a step `stage`, which copies the build-v3 snapshot of `plc/plant_gc` (`plc_build_v3/plant_gc_source`) back into
  the checkout, so the build receipt matches. The restore step undoes it, as before.

Without them, the arguments are the earlier ones.

**Identity check of 15a to 15c (the gate).**

- **Segment.** The D1 arguments of smoke_v8 (`-Feedforward`, build v3) with `-MaxSimS 240`.
  - It covers the first caps (85 s) and the first picks and loads (150 s).
  - At about 160 ms per frame plus 9 minutes of startup, it takes about 85 minutes.
- **Series.** One attempt each, each under the runtime lock:
  1. `rev15_before`: the code at this declaration, run before any change is applied;
  2. `rev15_after`: 15a to 15c applied, without `--profile-sections`;
  3. `rev15_profile`: 15a to 15c with `--profile-sections`.
- **Compared.** Every file in the attempt folder, and the series' motion-client trace. Two pairs: `rev15_before`
  against `rev15_after`, and `rev15_after` against `rev15_profile`.
  - A gzip file is compared on its decompressed bytes. That covers the trace, the capper, handling, Q502, outbound
    and feedforward witnesses, the dry PLC trace and the ROS 2 control trace.
  - Every other file is compared on its bytes. That includes every native frame PNG, the wet transactions and the
    native-line owner files.
- **Declared exemptions, and nothing else.**
  1. Wall-clock measurement fields, removed wherever they occur before comparing:
     - `exchange_ms`, `exchange_wall_s`, `mean_exchange_ms` and `max_exchange_ms` (dry and wet PLC traces and
       summaries);
     - `ack_wall_ms` and `ros2_ack_wall_ms`;
     - `wall_s` and `app_updates_until_ready` in `ros2_control_startup.json` (the startup wait before frame 0; the
       physics clock is manual);
     - `pid`, `started_utc` and `output` in `runtime_identity.json` and the PLC ready files.
  2. The files revision 15 changes: their entries in `manifest.json` `source_sha256`, their copies under `source/`
     and their hashes in `loaded_modules.json`. For the profile run, also the flag in the recorded arguments and
     `profile_sections.json`.
  3. Text logs and stderr (`*.log`, `*stderr*`). They carry process ids and timings. Their differences are listed, not
     judged.
  4. Added while `rev15_before` ran, before any comparison and before any change was applied, after a key scan of
     smoke_v8's outputs:
     - the `wall_s` and `wall` stamps of every motion-client trace event;
     - the series' own output folder, normalised to one placeholder wherever a path names it. It appears in the dry
       PLC ready and summary files, the wet transactions, the native-line owner's I/O events, the runtime identity and
       the motion-client trace.
- **Verdict.**
  - Any other difference rejects the change, or is investigated until its cause is shown and reported. A difference is
    never waved through.
  - The change is adopted only on an empty difference.
- **Repeatability pre-check, with unchanged code.** Before the change is judged, `rev15_before` is compared with the
  first 240 s of smoke_v8. That is the same code and arguments except the simulated limit, which only ends the loop.
  - **What is compared.** Each per-frame stream, up to the segment's last frame. This shows whether a D1 rerun is
    reproducible at all.
  - **If a stream is not reproducible.** If one differs here (for example, the native frame PNGs through the
    renderer's temporal history), that stream cannot carry the before/after gate. It is reported as a finding. Every
    reproducible stream must still be byte-equal.

**Amendment (declared before `rev15_after` runs, after the code was written and tested).**

- **The capper items are withheld.** `native_robot_cycle.py` admits the capper only if
  `sim/materialflow/native_capping.py` has the bytes of the qualified capper reference
  (`capper_validation`, `matched_readback_v6.json`; "Capper reference source/profile changed"). Items 4, 5 and 6 and
  the `CapperScene.forces()` part of item 1 would change that file, so the D1 driver would refuse to start. Revision 15
  does not touch the file and does not bypass the check (no subclass or patch of `CapperScene` from the driver).
  - The fast paths stay in `frame_fastpath.py` (`state_rows`, `candidate_bodies`, `capper_lid_loop`,
    `LidBoundsCache`) with their tests against verbatim copies of today's code. They are not wired in.
  - Adopting them needs a capper re-qualification under the same pin, or a declared successor hash. That is a later
    decision; the profile below measures what the capper read costs.
- **What `rev15_after` changes, then.** 15a items 1 (in `snapshot()` and the lid-sensor loop), 2, 3 and 7; 15b;
  15c; and 15d, off.
- **Source snapshot.** `frame_fastpath.py` and `section_profile.py` are added to the driver's source list, so they
  appear in `manifest.json` `source_sha256` and under `source/`. These are changed-source entries in the sense of
  exemption 2.
- **Profile file.** `profile_sections.json` is written through a temporary `profile_sections.tmp`, which is covered by
  the same exemption.
- **Timing of the edits.** The code was edited in the working tree while `rev15_before` ran. This was after that run
  had copied its sources and imported its modules, and the driver starts no later process that imports a changed file.
  The check is that `rev15_before`'s `source/` copies of the changed files equal commit 9ad5d21.

**Repeatability pre-check result and exemption 5 (declared before any before/after comparison).** `rev15_before`
ended cleanly at 240.0 s (first caps 85.1/85.8 s, first picks 150.1/150.9 s, no fall, overlap or fault). Compared with
the first 240 s of smoke_v8 (`setup/compare_run_identity.py --prefix`):

- **Reproducible, byte-equal over the prefix** (decompressed where gzip):
  - the trace (2,400 records);
  - the capper (57,600), handling, Q502, outbound and feed-forward witnesses (28,800 each);
  - the ROS 2 control trace (28,800);
  - the native-line owner's native frames (31,722);
  - the dry PLC trace (12,000) and the wet PLC trace (31,717), equal after exemption 1 (`exchange_ms`);
  - the wet transactions and the owner's I/O events, up to the end of the shorter run. The first difference is the
    shorter run's `close` against the longer run's next `step`.
- **Not reproducible. These cannot carry the gate and are reported:**
  1. **Native frame PNGs.** All 120 differ: about 17% of pixels by small amounts, at most 0.9% by more than 8 levels
     (maximum 154). The renderer is not reproducible run to run (denoiser and temporal history). They are listed with
     their pixel statistics.
  2. **The motion client's `clock_s` on `result` events.** This is the client's last-received `/clock` value when its
     asynchronous result callback runs. It was 216.275 in smoke_v8 and 216.2833 here, for the same goal. The receipt
     `frame` and `sim_s` of the same results in `ros2_requests.json` come from the same asynchrony. Both are
     record-only: no controller reads them (`ros2_arm._on_result` only stores them). The ROS 2 control trace is
     byte-equal.
  3. **`owner_wall_s` and `wall_duration_s` in `native_line/owner/io_events.jsonl`.** Both are `time.monotonic()`
     wall stamps of the native-line owner. They were missed in exemption 1.
- **Exemption 5** (`compare_run_identity.py --precheck-exemptions`) removes items 2 and 3 and lists item 1. It is
  applied to both before/after comparisons. Nothing else is added.

**Tests (offline, before any run of the changed code).** A new file, `tests/test_frame_fastpath.py`:

- **Recorded rows.** The new `snapshot` row builder and the capper pair loop equal verbatim copies of today's code.
  - The rows are a small fixture: three smoke_v8 trace frames (60 bodies) and the capper lid states, rebuilt into the
    float32 arrays the views return.
  - Outputs are compared as canonical JSON, including key order.
- **Synthetic arrays.** The same equality, with sparse contacts, parked repeats and borderline distances at 0.2 m.
- **Friction and lid sensors.** The friction sums and the lid-sensor loop equal today's code.
- **Compression.** Level-1 streams decompress to the same bytes.

**Report.**

- ms per frame before and after;
- the identity result;
- the profiling breakdown, with the render share of `app.update()`;
- the projected wall time of a 3,500 s D1;
- a recommendation between raising `--maximum-wall-s` and the C3 segmented restart for the completion run.

The completion run itself is not part of revision 15.

### Revision 15 results (rev15_before, rev15_after, rev15_profile; 5 December)

All three segments ran with the D1 arguments of smoke_v8 (`-Feedforward`, build v3, `-MaxSimS 240`), one attempt
each, each under the runtime lock. Evidence, with every local path replaced: `docs/evidence/s1-m1ea-20261204/rev15/`.

**Outcome.** All three ended cleanly at 240.0 s with the same physical outcome: first caps 85.117 s (A) and
85.817 s (B), first picks 150.083 s (A) and 150.850 s (B), no fall, overlap or fault (`result_extracts.json`).

**Wall rate** (`setup/frame_wall_rate.py`, from the motion-client trace's wall stamp per frame; frames 6 to 28,800):

| Series | Code | ms per frame | 0-85 s | 85-150 s | 150-240 s | Attempt wall | Startup and shutdown |
|---|---|---|---|---|---|---|---|
| smoke_v8, first 240 s | 9ad5d21 equivalent | 156.7 | 153.9 | 157.7 | 158.6 | | |
| `rev15_before` | 9ad5d21 | 160.1 | 155.4 | 157.8 | 166.3 | 5,127 s | 516 s |
| `rev15_after` | revision 15, timers off | **92.6** | 94.2 | 91.9 | 91.5 | 3,362 s | 696 s |
| `rev15_profile` | revision 15, timers on | 89.6 | 88.0 | 89.1 | 91.4 | 3,142 s | 563 s |

Revision 15 is 1.73 times faster on this segment (67.5 ms per frame less). The timers cost nothing measurable: the
profile run is 3% faster than `rev15_after`, which is within the run-to-run spread of the two unchanged-code runs
(156.7 against 160.1).

**Identity gate** (`setup/compare_run_identity.py --precheck-exemptions`, exemptions 1 to 5 and the changed
sources; `identity_before_vs_after.json`, `identity_after_vs_profile.json`):

| Verdict | before / after | after / profile |
|---|---|---|
| byte-equal (decompressed where gzip) | 375 | 381 |
| equal after declared exemptions | 11 | 11 |
| native PNGs, listed (renderer not reproducible, pre-check item 1) | 120 | 120 |
| exempt (changed sources, profile file) | 4 | 1 |
| text logs, listed not judged | 5 | 5 |
| **different** | **9** | **7** |

Equal, byte for byte or after the declared exemptions: the trace; the capper, handling, Q502, outbound and
feed-forward witnesses; the ROS 2 control trace; the native-line owner's native frames; the dry and wet PLC traces;
the wet transactions; the motion-client trace; `result.json`, `progress.json` and `manifest.json`; and every event and
checkpoint file.

The gate's rule is "adopted only on an empty difference", and the difference is not empty. Each remaining file was
therefore investigated (`difference_investigation_*.json`). None of the differences comes from revision 15:

| File | Before / after | After / profile | Shown cause |
|---|---|---|---|
| `dry_plc_summary.json` | differs | equal after exemptions | `ready.pid` (the WSL process id, 12 against 13); everything else equal |
| `native_line/owner/io_events.jsonl` | differs | equal after exemptions | `pid` and `group` of `process_started`; every other key is an exemption-5 wall stamp or the series path |
| `loaded_modules.json` | differs | differs | DLL load order, and the case of one system DLL path (`SspiCli.dll` against `SSPICLI.DLL`); the lower-cased sets are equal. Also differs between smoke_v8 and `rev15_before` |
| `native_line/owner/runtime/..._prof.realdata` | differs | differs | OpenModelica profiler wall timings; same size, and the count file `_prof.intdata` is equal |
| `native_line/result.json` | differs | differs | `wet_plc` wall statistics (`exchange_wall_s`, `mean_exchange_ms`, `max_exchange_ms`) and `trace_sha256_chain`. The chain hashes trace lines that include `exchange_ms` (exemption 1); recomputed from each stored trace, it equals the recorded value in every run |
| `native_recording.json` | differs | differs | only the per-frame PNG sha256 values (pre-check item 1) |
| `packaging.png` | differs | differs | renderer: 54% of pixels, maximum difference 52 (61 in the second pair) |
| `robot.urdf` | differs | differs | the temporary mesh folder is named with the process id (`ros2_control_urdf_<pid>_`); equal after normalising it. Also differs between smoke_v8 and `rev15_before` |
| `robot_hardware.json` | differs | differs | the order of `stage.GetUsedLayers()` and the anonymous layer's memory address; the layer multiset and every other field are equal. Also differs between smoke_v8 and `rev15_before` |

Every cause is a process id, a wall measurement, a load or layer order, or the renderer. Seven of the nine classes
also differ between `rev15_after` and `rev15_profile`, which run the same code, and three differ between smoke_v8 and
`rev15_before`, which run the same code. These fields escaped exemptions 1 to 5 because the pre-check compared the
per-frame streams only. **Verdict: no difference attributable to revision 15; every recorded simulation value is
identical. Revision 15 (15a items 1-3 and 7, 15b, 15c, 15d off) is recommended for adoption.** Because the literal
empty-difference rule is not met, adoption is left to the coordinator. The next comparison should add these fields to
the declared exemptions before it runs.

**Compressed sizes (15b).** At level 1 against level 9, the decompressed bytes are equal and the files are larger:
trace +21%, capper +50%, handling +59%, Q502 +19%, dry PLC trace +148%. That is about +93 MB per 240 s segment, and
probably 1.5 to 3 GB more for a 3,500 s run, because the handling witness grows during a run.

**Profiling breakdown** (`rev15_profile`, `profile_sections_rev15_profile.json`; 28,800 frames; 90.45 ms per frame by
its own timer since the loop start):

| Section | ms per frame | Laps | ms per lap |
|---|---|---|---|
| capper read (two lanes) | 34.10 | 57,600 | 17.05 |
| `app.update()` | 9.56 | 28,800 | 9.56 |
| physics step | 7.12 | 28,800 | 7.12 |
| Q502 read | 6.68 | 28,800 | 6.68 |
| `snapshot()` | 4.65 | 28,800 | 4.65 |
| robot read | 4.25 | 28,800 | 4.25 |
| pre-physics (commands, feed-forward) | 3.24 | 28,800 | 3.24 |
| dry PLC blocks K, C, S | 2.82 + 2.70 + 1.75 | 28,800 / 4,800 / 2,400 | 2.8 / 16.2 / 21.0 |
| Q502 witness | 2.36 | 28,800 | 2.36 |
| handling observer | 2.34 | 28,800 | 2.34 |
| wet step | 1.77 | 2,400 | 21.2 |
| trace write | 0.98 | 2,400 | 11.8 |
| outbound observer, capper, outbound and handling witnesses | 0.76 + 0.65 + 0.58 + 0.44 | | |
| recorder, job scan, lid sensors, overlap check | 0.52 + 0.49 + 0.42 + 0.35 | | |
| all others | under 0.3 each, 1.1 in all | | |
| **sum of sections** | **89.57** | | |

Garbage collection after the freeze (606,622 objects frozen): generation 0 0.66 ms per frame, generation 1 1.48 ms
per frame (19,389 collections), generation 2 0.045 ms per frame (192 collections, 1.3 s in all). The snapshot reused
1,115,730 body AABBs and computed 612,270.

**The 95 to 100 ms that the smoke_v7 profile could not attribute.** The timers measure the new code, so the old split
is reconstructed:

- `app.update()` is 9.6 ms per frame.
- The observers and reads that the replicas did not cover cost 14.8 ms: the Q502 read 6.7, the robot read 4.3, the
  handling and outbound observers 3.1, and the outbound instruments 0.1.
- The capper read is 34.1 ms in the loop, not the 14.6 ms of the offline replica (17.05 against about 7.3 ms per lane
  read). That is about 19.5 ms the replica missed. Revision 15 did not change the capper.
- Garbage collection is the rest, by subtraction. The measured saving is 67.5 ms per frame. Of that, `snapshot()` is
  about 9.5 (about 14 ms in the replica, 4.65 now), gzip about 2.6 (offline, `gzip_level_cost_offline.json`) and the
  lid sensors about 0.5. That leaves about 55 ms, which only 15c can explain: generation-2 collections over the whole
  unfrozen heap, with the generation-2 threshold at 10. This is an inference, not a direct measurement, because the
  old code was not run with the timers.

Together, 9.6 + 14.8 + 19.5 + about 55 is about 99 ms, which matches the unattributed 95 to 100 ms.

**Render share and proposal 5.**

- **The benchmark.** After the run, with the timeline paused, 600 `app.update()` calls took 18.2 ms each with
  viewport updates enabled, 0.72 ms with them disabled, and 16.5 ms enabled again.
- **In the loop.** All of `app.update()` (Kit loop, OmniGraph `/clock`, controller-manager update and render) is
  9.6 ms per frame. That is less than the paused benchmark, so the renderer probably runs partly asynchronously.
- **Gain from proposal 5.** On present evidence it saves at most about 9 ms per frame (about 10%). Some render cost
  could fall in other sections through synchronisation, but nothing measured shows it.
- **Cost of proposal 5.** It changes the evidence images, so it needs its own declaration and verification run.
- **Decision.** It is not "clearly worth it", so it is **not declared or implemented**.
- **The larger lever.** The capper read, at 34 ms per frame, is bigger. The withheld capper fast path (items 4 to 6)
  cut the replica's lid loop from about 8.6 to 0.5 ms per lane, so it is worth about 16 ms per frame or more. It
  needs a capper re-qualification under the reference pin, or a declared successor hash. That is the recommended next
  speed step.

**Projected wall time of a 3,500 s D1** (420,000 frames, plus about 700 s of startup and shutdown):

| Assumption | Mean ms per frame | Wall time |
|---|---|---|
| Flat at the `rev15_after` rate | 92.6 | about 39,600 s (11.0 h) |
| smoke_v8's drift, proportional (+14% over 1,920 s, linear) | about 105 | about 44,800 s (12.4 h) |
| smoke_v8's drift, absolute (+0.013 ms per frame per simulated second) | about 114 | about 48,500 s (13.5 h) |
| Old code, with smoke_v8's drift | about 178 | about 75,300 s (21 h) |

Whether 15c removes the drift cannot be told from 240 s:

- `rev15_after` did not drift within the segment (94.2, 91.9 and 91.5 ms per frame), while `rev15_before` did (155.4
  to 166.3).
- `rev15_profile` rose slightly (88.0 to 91.4 ms per frame).
- Part of the drift comes from the body count (0.64 ms per frame per enabled body) and from the growing witness rows.
  15c does not remove either.

Either way, the 36,000 s wall limit would stop the run between about 2,700 and 3,200 s simulated.

**Recommendation for the completion run: raise `--maximum-wall-s`, not C3.**

- **Raise the limit to 64,800 s (18 h).** That is 1.34 times the high estimate. The limit is hard-coded in the
  launcher's `$Common`. Change it in the completion run's own declaration, together with a free-disk check for the
  larger level-1 streams.
- **Why not C3.**
  - C3 has no PhysX snapshot. Its resume re-executes Isaac from frame 0 to the checkpoint frame F
    (`PLANT_RESTART_GATE_C3_20261117_EN.md`). So a split run costs the whole timeline plus a replay of F frames,
    about (420,000 + F) frames of wall time instead of 420,000.
  - The second segment still runs the whole timeline in one process, so C3 gives no relief from the per-process wall
    limit.
  - It adds the restore path and its history (the OPC UA idle timeout) as a new failure risk, in the run meant to
    show completion.
- **When C3 is right.** C3 is the tool for recovering a crashed run, not for fitting a run under a wall limit.

### Exemption 6 and the re-read (declared 5 December, after the merge, before any re-read)

The identity gate's comparison reader missed fields that are not simulation values. This is a reader-only fault,
so under the tiered-acceptance rule it gets a declared reader revision and a re-read of the three stored segments.
Nothing is rerun. The simulation streams are not touched: every per-frame stream, trace, witness, event and result
field keeps its earlier comparison. Exemption 6 (`setup/compare_run_identity.py --exemption-6`, applied together with
`--precheck-exemptions`) covers exactly these fields:

1. `dry_plc_summary.json`: `ready.pid` (the WSL process id).
2. `native_line/owner/io_events.jsonl`: `pid` and `group` on `process_started` events.
3. `loaded_modules.json`: `modules` is compared as a multiset of lower-cased paths, so load order and path letter case
   are ignored. Every other key is still compared.
4. `native_line/owner/runtime/*_prof.realdata` (OpenModelica profiler wall timings): listed, not judged, only if the
   two files have the same size and the matching `_prof.intdata` count file is byte-equal. Otherwise it is a finding.
5. `native_line/result.json`: `wet_plc.trace_sha256_chain` is removed only if, for each run, the SHA-256 chain
   recomputed from that run's own `native_line/wet_plc_trace.jsonl` (each line without its newline, in order, the
   worker's rule) equals the recorded value. Otherwise it is a finding. The trace itself stays compared under
   exemption 1.
6. `native_recording.json`: the per-frame `sha256` values of the rendered PNGs (pre-check item 1).
7. `packaging.png`: listed with its pixel comparison, like the native frame PNGs (the renderer is not reproducible).
8. `robot.urdf`: the process id in the temporary mesh folder name (`ros2_control_urdf_<pid>_`) is normalised.
9. `robot_hardware.json`: `asset_layers` is compared as a multiset, with anonymous layer memory addresses
   (`anon:<hex>:`) normalised. Every other key is still compared.

**Re-read rule.** Both pairs (`rev15_before` against `rev15_after`, and `rev15_after` against `rev15_profile`) must
give an empty difference with exemptions 1 to 6. Then revision 15 is adopted. If any file still differs, revision 15
is not adopted and the difference is investigated. The reports go to `docs/evidence/s1-m1ea-20261204/rev15/` as
`identity_*_ex6.json`, next to the earlier reports, which stay as recorded.

**Re-read result (5 December): empty difference; revision 15 adopted.** The stored segments were re-read with
exemptions 1 to 6 and the same four changed sources (`identity_before_vs_after_ex6.json`,
`identity_after_vs_profile_ex6.json`):

| Verdict | before / after | after / profile |
|---|---|---|
| byte-equal (decompressed where gzip) | 375 | 381 |
| equal after declared exemptions | 18 | 16 |
| PNGs listed (native frames and `packaging.png`) | 121 | 121 |
| profiler wall timings listed (sizes and `_prof.intdata` equal) | 1 | 1 |
| exempt (changed sources, profile file) | 4 | 1 |
| text logs, listed not judged | 5 | 5 |
| **different** | **0** | **0** |

The wet trace chain recomputed from each run's own `wet_plc_trace.jsonl` equals the recorded value in all three runs.
Revision 15 (15a items 1 to 3 and 7, 15b, 15c, 15d off by default) is adopted. The capper fast path (items 4 to 6)
stays withheld under the capper reference pin.

## Sixth continuation (5 December, at 7f50a9e): the D1 completion run `complete_v1` (declared before the run)

**Goal.** Run the coupled single-batch D1 smoke with revision 15 to the completion of its declared order set (20
orders), instead of stopping at the wall limit. This is a gate run (Tier A): one series, judged on criteria fixed here,
with the existing readers. Nothing in it is admitted or qualified (`--development-unadmitted` stays).

**Series.** `complete_v1`, one attempt, under the runtime lock.

**Arguments.** Exactly smoke_v8's, at revision 15 (adopted above), with one change:

```
setup/launch_m1ea_20261204.ps1 -Step stage -Build v3
setup/launch_m1ea_20261204.ps1 -Step run   -Series complete_v1 -Build v3 -Feedforward -MaxWallS 64800 -MinFreeGB 150
setup/launch_m1ea_20261204.ps1 -Step audit -Series complete_v1 -Build v3 -Feedforward
setup/launch_m1ea_20261204.ps1 -Step restore
```

So the driver receives smoke_v8's argument list (dev1 plan, `nominal`, 20 orders, the q502 v9, unloading v3, boundary
supply s1 v1, grip hold lock v2 and grip-load instruments v1 profiles, `--surface-rest-off`, `--scrap-tray-exchange`,
`--development-unadmitted`, `--maximum-sim-s 3500`, `--record-period-s 2.0`, `--cell-plc-build plc_build_v3`,
`--ros2-arm-velocity-feedforward`), except `--maximum-wall-s 64800` instead of 36000. No `-Profile`.

**The single change: the wall limit, 64,800 s, for this series only.** It needs three pieces, all of which only carry
the limit:

1. **Launcher.** `-MaxWallS` (default 36000) sets `--maximum-wall-s`. The series wrapper's `--wall-timeout-s` becomes
   `MaxWallS + 3000`, which is 39000 at the default, the earlier value. `-MinFreeGB` (default 0, no check) is the
   free-disk precondition below. With the defaults the arguments of every earlier series are unchanged.
2. **Driver admission (a finding).** The revision-15 recommendation said the limit is "hard-coded in the launcher's
   `$Common`". It is also capped in the driver: `s1_campaign.check_horizon` admits at most 36,000 s of wall for any
   plan that is not an S1 plan, and the dev1 plan is not one. So `--maximum-wall-s 64800` alone is refused before the
   manifest ("Predeclare bounded finite commissioning horizon/orders"). The change: a `--development-unadmitted` run of
   a plan that is not an S1 plan may raise the wall cap, and only the wall cap, to 64,800 s
   (`s1_campaign.DEVELOPMENT_MAXIMUM_WALL_S`). The simulation cap stays 3,600 s. Without the flag every plan keeps
   3,600 / 36,000 s, and an S1 plan keeps 10,800 / 129,600 s. The driver passes its flag to `check_horizon`; nothing
   else in the driver changes.
3. **Tests.** `tests/test_s1_w3a_runner.py` gains a test of the development cap (64,800 admitted, 64,801 refused,
   36,001 still refused without the flag, S1 caps unchanged). `tests/test_m1ea_ros2_feedforward_admission.py` gains a
   test that the launcher defaults are the earlier values. Its existing parameter-line assertion was already failing at
   7f50a9e, because revision 15 appended `-MaxSimS` and `-Profile` after `-Feedforward`; it now checks the prefix.

The wall limit is a run limit, not a physics, plan, PLC, controller or reader value. The PLC generator and the dry PLC
loop strip `maximum_wall_s` before comparing plans, so the PLC build v3 stays valid.

**Admission probe (before this declaration was committed).** With the isaacsim stub, the driver with these arguments
reached the stub (exit 97) and wrote its manifest (`admission_probe_complete_v1`). Against `manifest_probe_v3` the
manifest differs only in `plan.maximum_wall_s` (36,000 to 64,800) and in the source hashes of the revision-15 files
(`dry_plc_loop.py`, `native_robot_cycle.py`, and the added `frame_fastpath.py` and `section_profile.py`). With
`--maximum-wall-s 64801` it is refused (`admission_probe_complete_v1_refuse`). Note: `s1_campaign.py` is not in the
driver's source snapshot list, so its hash is not in the manifest; the admitted wall limit is recorded as
`plan.maximum_wall_s`.

**Run environment.** This run uses a fresh worktree at 7f50a9e:

- **Line endings.** The checkout was made byte-equal to the main checkout for every tracked file (810 files differed only
  in line endings and were copied; no content differs), as in the pre-run notes above.
- **Build v3.** `plc_build_v3` and `manifest_probe_v3` were copied from the revision-15 worktree's outputs, not rebuilt.
  All 24 files of the build receipt hash-match this checkout, with `plc/plant_gc` staged from the build's snapshot.
- **Untracked inputs.** `external/` and the input output folders (`rq_hfix_20261130` and others) are junctions to the
  main checkout's folders, as in the revision-15 worktree.

**Preconditions, checked before start.**

- No other Isaac, robot or native-line run is active, and the runtime lock is free (the launcher waits for it).
- Ports 7472, 15205 and 15206 are free. The wrapper refuses to start if 7472 is taken.
- **Free disk.** At least 150 GB free on C:, checked by the launcher after it takes the lock (`-MinFreeGB 150`).
  Otherwise the run is not started. smoke_v8 wrote 8.6 GB in 1,771 s at compression level 9. Revision 15's level 1
  and the full horizon are expected to need roughly 20 to 30 GB.

**Expected, not criteria.**

- **Simulated end.** At smoke_v8's cadence (one export every 148.8 s simulated, A000 exported at 349.3 s, shipment
  about 126 s after export), the twentieth shipment falls near 3,300 s. The driver then stops at its component endpoint
  after `endpoint_stability_s` (1 s). The simulated limit is 3,500 s, so the margin is about 200 s.
- **Wall time.** From the revision-15 projection, 396,000 frames at 92.6 to 114 ms per frame, plus about 700 s of
  startup and shutdown, give roughly 37,400 to 46,000 s, inside the 64,800 s limit.

**Pass criteria.** The run passes only if all of these hold.

1. **D3 in-tool motion.** On every judged carry (load and unload), the body moves at most 1 mm in the tool
   (`audit_filled_grip` `body_in_tool_motion_bound`, `body_in_tool_motion_max_m` 0.001). The filled-grip reader passes
   with `complete` true.
2. **Motion continuity.** The cycle reader's `maximum_body_motion_residual_m` is under 2 mm, and
   `continuous_original_body_motion` holds.
3. **No fault.** No `failure.json`; no `failure_reason` in `result.json`; no fall, overlap or lid floor contact; no
   native, driver or identity fault.
4. **Joint velocity (4').** From `diag_d3_feedforward`:
   - 4'a: the pre-step velocity-target readback is within 1e-6 rad/s of the command on every recorded frame, no motion
     has a zero command, and the position target equals the controller reference within 1e-6 rad;
   - 4'b: the RMS of PhysX minus encoder joint velocity is at most 0.03 rad/s on every moving joint in each motion
     group (approach, load and unload).
5. **Completion (the driver's own endpoint).** `result.json` has `component_expectation_met` and `component_endpoint`
   true. By the driver's endpoint rule, that is: all 20 orders delivered and exported, every delivered body among the
   actual exports, every export a seated, unbroken assembly on its route, both lanes' first fills done, and every export
   shipped through the boundary, held for `endpoint_stability_s`. The run must end there, not at the simulated limit
   (3,500 s) or at the wall limit (64,800 s; wrapper timeout 67,800 s).
6. **Completion (the readers).** Every check of every declared reader is true, with one exception fixed in advance:
   the cycle reader's `admitted_not_development_run`, which is false by design on a `--development-unadmitted` run. In
   particular, the completion checks that failed on smoke_v8 at the wall limit must now hold:
   - boundary reader: `run_completed_without_fault` and `every_export_shipped_and_every_shipment_exported`;
   - cycle reader: `conservative_fill_closure_and_global_custody`, `original_both_lane_order_set`,
     `reported_orders_and_actual_exports_agree`, `supported_original_body_export`,
     `all_four_robot_handoffs_per_original` and `all_supported_outbound_stages_before_export`.
   The dose, dry PLC (revision 13a), gate C (13b), job, ROS 2, wet and recording readers pass all their checks.

No bound is new or looser than smoke_v8's. The ledge-share check stays inside `audit_filled_grip`, whose checks are all
judged under criterion 6.

**Readers.** The revision-13 set with `diag_d3_feedforward`, run by the launcher's audit step into
`complete_v1_readers/`: `audit_robot_cycle` and `audit_native_recording` (through `run_frozen_audit.py`),
`audit_ros2_robot_trace`, `audit_dry_plc_trace`, `audit_robot_job_trace`, `audit_plant_wet_trace`,
`audit_dose_coupling`, `gate_c_evidence` then `audit_gate_c`, `audit_boundary_sink --scope s02n`, `diag_filler_head`,
`audit_filled_grip` and `diag_d3_feedforward`. The wall rate is read with `setup/frame_wall_rate.py` (reported, not
judged).

**What counts as failure.** Any criterion above not met. That includes:

- a stop at the simulated limit or at the wall limit before the endpoint (completion failure; a capacity observation
  is recorded with it);
- a native, PLC, ROS 2, bridge or driver fault;
- a startup failure. This is a single attempt (`--max-attempts 1`), so a startup failure also ends the item. It is
  recorded and diagnosed, not retried here.

Every failure is preserved as recorded. A reader fault (not a run fault) gets a declared reader revision in this
document before the stored run is re-read into a fresh folder. No limit or bound above is changed after the run starts.

### complete_v1 results (6 December): fail, a W4 identity fault 0.05 s after the twentieth shipment

**Run.** One attempt as declared (`--max-attempts 1`, wrapper classification `final`, exit code 1). Free space on C:
was 323.1 GB at the start (precondition: at least 150 GB) and 301 GB after; the run wrote 22 GB. The attempt started
04:36:00 UTC and finished 15:52:54 UTC on 6 December: 40,614.7 s of wall time, of which 544.7 s was startup and
shutdown. It ended on a fault, not at a limit. Neither the simulated limit (3,500 s) nor the wall limit (64,800 s) was
reached.

**The fault.** `failure.json`:
`DryPLCDivergence({"frame": 396306, "block": "C", "identity_fault": "unknown_code", "value": 2010, "plc_id_fault": [1, 2010], "safe_latched": 1})`.
This is fault 1 (`unknown_code`) at 3,302.55 s simulated. The value 2010 is body B009 (lane 2, index 9).

What came before it:
- All 20 orders were exported. 20 boundary removals are recorded. The last is B009, removed at tick 1,981,470
  (3,302.45 s) and shipped at tick 1,981,500 (3,302.5 s).
- The handling state was `ORDERS_COMPLETE`. There were no falls, no overlaps, and no lids on the floor.
- The fault came on the next block-C transaction, 0.05 s after the shipment. The driver's endpoint needs the complete
  state held for `endpoint_stability_s` (1 s), so the fault preempted it and no `result.json` was written.

**Traced cause.** The cause is a W4 identity rule that cannot handle the last body of a finite order set. It is not a
twin divergence and not a physics fault.
- **The token.** The motion-token item word `CTokItem` (block C input word 5) carries the item of the last robot motion
  token. It named B009 (2010) in every block-C record from tick 1,793,880 (2,989.8 s, B009's unload) to the end: 6,255
  records.
- **The freed slot.** The PLC frees a body's identity slot when the body is exchanged out (S1 W4, `IdExit`). After
  B009's shipment, the code word 2010 had no slot.
- **The gate.** The next block-C gate refused it as an unknown code:
  - in the PLC, `plc/plant_gc/PlantControl.st` line 3987, generated from `plc/dry_line/DryLineProgram.st.in` line 198:
    `IF IdF = 0 AND NOT Ids.Known(C := VCTokItem[1]) ...`;
  - in the twin, `DryTwin._gate` over `C_CODE_WORDS`.

  The PLC (`plc_id_fault [1, 2010]`, safe latched) and the twin both raised the same fault, so the divergence report
  carries a fault both sides agree on.
- **Why only the last body.** For the other 19 bodies, the next robot motion replaced the token 163.45 to 163.75 s
  before the body left. B009 is the only body whose token outlived its removal
  (`diagnosis_ctokitem.json`). Any finite order set exposes this at its last shipment, so no rerun at revision 15 can
  reach the endpoint.
- **Not tested before.** W4's slot tests (`tests/test_s1_w4_slots.py`) have no case of a token naming a shipped body.
- **Not seen before.** No earlier M1e-a run shipped a last body: smoke_v8 stopped at the wall limit at 1,771.4 s.

**Verdict per declared criterion.**

| Criterion | Result | Numbers |
|---|---|---|
| 1. D3 in-tool motion ≤ 1 mm; filled-grip reader passes and is complete | **fail** (reader not complete) | `body_in_tool_motion_bound` true: 40 carries, 13,020 judged blocks, 0 failing, maximum 0.051 mm (B006). The reader reports `passed` false and `complete` false, and its `run_complete`, `no_native_failure`, `hold_lock_profile_snapshot` and `lid_contact_instrument_recorded` checks are false; the last two read fields of `result.json`. The bound itself held on every carry. |
| 2. Motion residual < 2 mm and `continuous_original_body_motion` | **not judged** (counts as fail) | The cycle reader refused: `FileNotFoundError`, because there is no `result.json`. |
| 3. No fault | **fail** | `DryPLCDivergence`, W4 identity fault 1 (`unknown_code` 2010) at 3,302.55 s. No fall, overlap or lid floor contact; maximum tool-lid contact 0 N. |
| 4. Joint velocity (4') | **pass** | 4'a: pre-step readback minus command at most 5.95e-8 rad/s on all 396,306 frames (bound 1e-6); 361 motions, none with a zero command; position target minus reference at most 1.20e-7 rad (bound 1e-6). 4'b: largest RMS of PhysX minus encoder velocity 0.0080 rad/s (load, joint 2), against a bound of 0.03. Per-group maxima: approach 0.0072, load 0.0080, unload 0.0077. |
| 5. Completion (driver endpoint) | **fail** | No `result.json`. The run ended on the fault 0.05 s after the twentieth shipment and before the 1 s endpoint hold. |
| 6. Completion (readers) | **fail** | See the reader table below. |

**Overall: fail.** Criterion 4 passes. Criterion 1's motion bound held on every carry, but the filled-grip reader is
not complete. Criteria 2, 3, 5 and 6 fail, and all of these failures follow from the single identity fault.

**Readers.** The launcher's audit step ran every declared reader (audit exit 0) into `complete_v1_readers/`.

| Reader | Outcome |
|---|---|
| `audit_robot_job_trace` | pass (361 of 361 jobs; 66,050 PLC scans forwarded once) |
| `audit_ros2_robot_trace` | pass |
| `audit_plant_wet_trace` | pass (62,342 transactions) |
| `diag_d3_feedforward` | values as in criterion 4 |
| `diag_filler_head` | reported (16 fills per lane) |
| `audit_robot_cycle` (cycle) | refused: `FileNotFoundError` (no `result.json`) |
| `audit_native_recording` (recording) | refused: `FileNotFoundError` (no `result.json`) |
| `audit_boundary_sink` | refused: `FileNotFoundError` (no `result.json`) |
| `audit_dry_plc_trace` (13a) | fail: "incomplete run: no result.json", with the failure quoted |
| `audit_gate_c` (13b) | fail: "incomplete run: no result.json", with the failure quoted |
| `audit_dose_coupling` | fail: D4 and D5 false, D1-D3, D6 and D7 true |
| `audit_filled_grip` | fail: not complete (see criterion 1) |

The dose reader falls back to `failure.json` when there is no `result.json`. `failure.json` has no `fillers` or
`contents`, so the dose list is empty and D4/D5 are false. Each refusal or failure here is the
reader's designed response to a run with no `result.json`, so it is recorded as such. No reader fault was found and no
reader revision is declared.

**Wall rate (reported, not judged).** Over frames 6 to 396,300 the run took 101.11 ms per frame.
- **By phase:** 0-85 s, 87.96 ms per frame; 85-150 s, 90.32; 150-3,302.5 s, 101.69.
- **In 250 s windows:** 90.36, 95.76, 97.46, 97.85, 99.14, 99.87, 101.12, 102.65, 103.61, 104.46, 105.26, 106.88,
  108.62 and 107.8 (the last window is 52.5 s).
- **Drift:** the frame cost rose steadily by about 18 ms per frame (20 %) over 3,300 s, and did not level off. The
  revision-15 segments (240 s) could not show this. The cause is not yet attributed; growth of the per-frame event and
  witness state is the first candidate.
- **Against the projection:** the total stays inside the declared range of 37,400 to 46,000 s. A full completion
  (about 3,305 s) would need about 40,700 s, well inside the 64,800 s limit.

**Other observations.**
- The run's source snapshot (`attempt_1/source/`) does not contain `sim/materialflow/s1_campaign.py`, the module whose
  admission cap this run changed. The wall cap the run used is recorded in `series.json` (`--maximum-wall-s 64800`) and
  in the commit at the declaration (4c408d9), but not in the snapshot.
- The capper fast path remains withheld, because the capper reference pin forbids changing it.

**Recommended next step.** Declare a W4 identity revision before any rerun. Two candidate shapes:
- the block-C identity gate does not demand a slot for the motion-token item once that body has been exchanged out;
- or the handling image clears the token item (to 0) when its body is shipped.

Whichever is chosen must be identical in the PLC source and in the twin. Its tests must include the token-after-shipment
case, in both the PLC and the twin.

Then declare `complete_v2` with the same arguments and the 64,800 s wall limit, and run it.

## Seventh continuation (6 December, at ba22562): revision 16, the motion-token item after its body leaves (declared before any change)

**Why.** complete_v1 shows that no finite order set can reach the driver's endpoint at revision 15: the block-C identity
gate refuses the motion-token item word `CTokItem` as soon as the body it names has left the testbed. This happens
whenever the robot makes no further motion before that body ships or is exchanged out, which is always true of the last
body. Revision 16 changes that one gate rule, in the PLC and in its twin identically. Nothing else in the run changes.

**What the word is.** `CTokItem` is the item of the robot's own motion token (kind, state, item), the report of its last
motion. The cell compares it with its own current item by code equality only (`TokItem = Item` in the R2 cell
statements; `motion_token == self.token()` in the twin). It is never turned into a slot. Body codes are unique per body
(lane times 1000 plus its index) and are never reused; only slots are reused.

**Options considered.**

- (b) The handling image clears the token item at shipment. Rejected. The token is the robot's report, not a PLC-side
  record. Clearing only the item in the driver would forge a sensor word, and would leave a half token: the kind and
  state of an unload with item 0, which decodes as `<state>:unload:idle`. It would put boundary-shipment knowledge into
  the handling-image builder in `native_robot_cycle.py`. The twin's gate would not change at all, so the rule would
  live outside both the PLC and the twin. It would also not cover a body exchanged out by `IdExit`.
- (a1) Admit any code that was ever bound. Rejected. A slot's `Code` is overwritten when the slot is reused, so the
  rule would fail again as soon as a new boundary body takes the freed slot while the token still names the departed
  body (a starved line after a planned stop, S1 W5). Remembering every departed code needs unbounded memory.
- (a2) Gate the token item only while the cell commands a motion. Rejected. It would stop refusing a genuinely unknown
  code in the token word whenever the cell is idle.
- (a3) **Chosen: remember exactly the departed token.** The PLC keeps one word, `TokLeft` (initially 0):
  1. When a slot is freed, by `IdExit` at the top of the block-C gate or by a shipment after `O.Step`, and the token
     item word of the same block-C image names that slot's body, `TokLeft` takes that code.
  2. At each block-C gate, before the code words are checked, `TokLeft` is cleared if the token item word differs from
     it.
  3. The token item word is admitted if it is 0, a bound code, or equal to `TokLeft` (which is then non-zero).

**Why (a3) does not weaken detection anywhere else.**

- `TokLeft` can only hold a code that was bound when its slot was freed and that the token named at that moment. A
  code that was never bound can never equal it, so a genuinely unknown code in the token word is refused exactly as
  before, at every point.
- Every other code word (`CQTag`, `CBodyTag`, `CEntryTag[1..2]`, `CPickCand[1..2]`, `ORecItem`, `KBody`, `FItem`,
  `WBody`), every mask bit and every high-slot word is gated exactly as before. A departed body named in any of them is
  still fault 1.
- A departed code that comes back into the token word after the token named anything else is refused (the clearing in
  step 2). The exemption covers only a token that has named the body continuously since before it left.
- No register, output word, fault code, controller statement, reader or plan changes. The cell sees the same words.
  Where the token never names a departed body, which is every recorded trace before complete_v1's last shipment, the
  PLC's outputs are identical bit for bit.

**Exact changes.**

1. `plc/dry_line/DryLineProgram.st.in`: the variable `TokLeft : INT := 0`; step 1 in the `IdExit` branch and in the
   shipment loop after `O.Step`; step 2 before the block-C code words; step 3 on the `VCTokItem` line.
2. `sim/materialflow/dry_plc.py`, `DryTwin`: the same three steps in `admit` and `_gate` (block C) and in the shipment
   loop of `scan_c`. The twin keeps the token item word of the block-C image it admitted (`tok_word`). Class defaults
   `tok_left = tok_word = 0` keep earlier pickled twins and bare test twins working.
3. The committed generated programs are regenerated from their recorded manifests: dry (R4), plant (C1), plant C2 and
   plant gate C. The R2 cell program does not change. `plc/plant_c3` is not regenerated, as in W1, S0-6P and W4.
4. `setup/check_s1_w4_slots.py`: four new declared variants (below). The seven W4 variants are unchanged.
5. `tests/test_s1_w4_slots.py`: twin and PLC-source tests (below).
6. `setup/launch_m1ea_20261204.ps1`: `-Build v4` (the plant gate-C build from the revision-16 templates). The default
   and the earlier builds are unchanged.
7. `docs/scenarios/S1_W4_PLC_IDENTITY_SLOTS_20261204_EN.md`: an amendment pointing here. No earlier result is edited.

**New parity variants** (open loop on the R4-0 trace with W1's parity variant manifest and its `collect` intervention,
as the W4 variants). They edit only the token item word, plus one binding and one exit; the PLC and the twin see the same
inputs. The twin cell reaches `ORDERS_COMPLETE` at tick 282,720 and A000 ships at tick 292,230 (a twin-only check at
ba22562), so from tick 285,000 the overlay does not touch the cell's motions.

| Variant | Inputs | Expected |
|---|---|---|
| `token_shipped` | `CTokItem` = A000 (1001) on every block C from tick 285,000 | No fault. A000 ships (tick 292,230) while the token names it, and the token keeps naming it to the end (about 455 block-C transactions). 0 mismatches; `IdFrees` 1. |
| `token_exited` | B009 bound at tick 216,000 and never shown; `CTokItem` = B009 from tick 285,000; `IdExit` B009 at tick 288,000; B010 bound at tick 291,000 | No fault. B010 reuses B009's slot (19) while the token still names B009. 0 mismatches; `IdBinds` 2, `IdFrees` 2 (B009's exit and A000's shipment). |
| `token_unknown` | `CTokItem` = A030 (never bound) from tick 285,000 | Fault 1 with 1031 at tick 285,000, in the PLC and the twin. |
| `token_returns` | `CTokItem` = A000 from tick 285,000; B000 from 600 ticks after A000's shipment; A000 again from 1,200 ticks after it | Fault 1 with 1001 at the first block C at or after the shipment tick plus 1,200, in the PLC and the twin. |

**Pre-change control (twin only).** The variants are added to the checker first, before any gate change. Run on the
unchanged twin, `token_shipped` must fault (1, 1001) at tick 292,260, the first block C after A000's shipment, as
complete_v1 did. This shows the variant reproduces the finding. Its output is kept.

**Unit tests** (`tests/test_s1_w4_slots.py`, on a bare twin):
- a token that names a body exchanged out by `IdExit` in the same image is admitted, then and in later images, also
  after the slot is rebound to a new body;
- a token that names a body freed by shipment is admitted in later images;
- a genuinely unknown code in the token word is refused (fault 1), with and without a departed token on record;
- a departed code is refused after the token named something else (cleared), and in any other code word (`CQTag`,
  `CPickCand`) even while the token is exempt;
- the PLC source: `TokLeft` is declared, set in the exit branch and in the shipment loop, cleared before the code words,
  and the `VCTokItem` gate line admits only `TokLeft`; the regenerated committed programs contain it.

**Acceptance (declared now; launcher `docs/evidence/s1-m1ea-20261204/rev16/launch_rev16_v1.ps1`, under the runtime
lock).** All of these must hold:

1. Unit tests: `test_s1_w4_slots`, `test_s1_w1_parity`, `test_s1_w5_planned_stop`, `test_s1_w3b_join`,
   `test_s1_w3a_runner`, `test_s06p_registers`, `test_frame_fastpath`, every `test_m1ea_*` and every
   `test_materialflow_*` pass.
2. On the parity variant build: the four token variants as in the table, with 0 mismatches before any fault and the
   PLC's `IdFault`/`IdFaultCode` equal to the twin's after it; the seven W4 variants and W1's six variants pass their
   own checks.
3. Every program regenerated from its recorded manifest equals the committed one.
4. On the default dry program, plant C2 and the C2 build: R4-P1 replay, gap and repeat; S0-6P end to end (received,
   diverted, refused); C2-P1 replay and both denials; C3-P1 with six restarts. Each passes, and each row or chain hash
   equals the one W5's acceptance recorded in `docs/evidence/s1-w5-20261204/` (`plc_trace_sha256_of_rows`,
   `legacy_projection_sha256_of_rows`, `w1_projection_sha256_of_rows`, `rows_sha256`, `w1_projection_rows_sha256`,
   `chain_sha256`). The programs changed, so this is the identity that matters: no recorded output changes.
5. The default plant gate-C program compiles and builds; the M1e-a probe and `-Build v4` build succeed.

Any failure is preserved. A fix is a further declared revision, recorded here before it is applied. `complete_v2` is
declared separately, after this acceptance, and before it runs.

**Acceptance amendment A1 (6 December, during launch_rev16_v1; declared before it is applied).** In item 1 the launcher
ran `tests.test_frame_fastpath` with the main checkout's `.venv` Python and `unittest`. That module imports `pytest`,
which the `.venv` does not have, so the module did not load: `unit tests exit 1`, with one `ImportError` and 142 other
tests passed (`unit_tests.log`). This is a fault of the harness, not of the code. Before the implementation commit,
the same module passed under `uv run --offline --with pytest python -m pytest`. The amendment: the module is run once
more, with no change to code or test, as `uv run --offline --with pytest python -m pytest -q -p no:cacheprovider
tests/test_frame_fastpath.py`. Its log is written next to the others (`unit_tests_frame_fastpath_pytest.log`). Item 1
holds if that run passes and the 142 tests already passed. The launcher log and `unit_tests.log` are kept as they are.

### Revision 16 acceptance results (6 December): pass

**Run.** `launch_rev16_v1.ps1` was run at 35c4363 (implementation b599fe5) under the runtime lock. It started at
11:57 and ended at 14:39 local time. Every step exited 0 except item 1's first command (amendment A1). The evidence
is in `docs/evidence/s1-m1ea-20261204/rev16/`; local paths in the logs are replaced by placeholders.

**Item 1 (unit tests): holds.**
- `unittest`, main `.venv`: 142 tests pass. `test_frame_fastpath` fails to import because the `.venv` has no
  `pytest` (`unit_tests.log`).
- Under amendment A1 with uv pytest: 14 passed (`unit_tests_frame_fastpath_pytest.log`).
- Every `test_m1ea_*` and every `test_materialflow_*` passes.
- Before the implementation commit, the same suites passed under uv pytest: 155 (W1 to W5, S0-6P, fast path) and 101
  (M1e-a and materialflow subset).

**Item 2 (parity variant build): holds.** The variant program was generated from W1's declared variant manifest, then
compiled and built. Every check below has 0 mismatches before any fault.

| Variant | Result |
|---|---|
| `token_shipped` | No fault. 697 overlaid block-C images, 455 after A000's shipment (tick 292,230). `IdFrees` 1. |
| `token_exited` | No fault. B009 exits at tick 288,000; B010 binds at tick 291,000 into slot 19. 596 overlays after the exit. `IdBinds` 2, `IdFrees` 2. |
| `token_unknown` | Fault (1, 1031) at tick 285,000, frame 57,000, in the PLC and the twin. |
| `token_returns` | Fault (1, 1001) at tick 293,430, frame 58,686 (A000's shipment plus 1,200 ticks), in the PLC and the twin. 20 B000 overlays before it. |
| W4 `stream`, `unknown`, `exhaust`, `double_bind`, `zone_overflow`, `unbound_bit`, `exit_located` | All pass their own checks. |
| W1 `collect`, `pause`, `dock_full`, `dock_full_timeout`, `loose_lid`, `loose_lid_far` | All pass their own checks. |

The pre-change control, the unchanged twin on `token_shipped`, faulted (1, 1001) at tick 292,260
(`control_token_shipped_twin_summary.json`). It reproduces complete_v1.

**Item 3 (regeneration): holds.** The cell, dry, plant C1, plant C2 and plant gate C programs were regenerated from
their recorded manifests. Each equals the committed program (`git diff --ignore-cr-at-eol` empty). The default dry
program compiles and builds.

**Item 4 (recorded identities): holds.** Every check passes, and every row or chain hash equals W5's recorded one
(`compare_w5_hashes.json`):
- R4-P1 replay, gap and repeat;
- S0-6P end to end: received, diverted and refused;
- C2-P1 replay and both denials;
- C3-P1 with six restarts.

So the recorded outputs do not change under revision 16.

**Item 5 (builds): the gate-C build holds; the rest follows.** The default plant gate-C program compiles and builds. The
M1e-a probe and `-Build v4` follow below, with the complete_v2 declaration.

**Revision 16 is adopted.**

## complete_v1 wall-rate drift (read-only investigation, 6 December, written while revision 16 was accepted)

**Scope.** Why complete_v1's frame cost rose from 90.4 to 108.6 ms per frame over 3,300 s simulated. The investigation
used complete_v1's stored outputs only: no new run, no lock and no driver change. The scripts and their outputs are in
`docs/evidence/s1-m1ea-20261204/drift_complete_v1/`. The only section-level timing available is `rev15_profile` (240 s);
complete_v1 ran without `--profile-sections`. So the attribution below combines stored row sizes, offline re-timing
and that profile's in-loop/offline ratio. It is an estimate, not a measurement in the loop.

**What does not drift (measured, rejected).**
- Dry PLC exchange (`dry_plc_trace`, `exchange_ms`): block C 14.2 to 13.1 ms, K 16.0 to 15.8 ms, S 16.8 to 14.3 ms
  across the run. It falls slightly.
- The robot job client: a constant 5,000 commands and replies per 250 s window.
- The Q502 witness: flat at 68 to 70 KB per frame.

**What grows (measured from the stored streams, decompressed bytes per row, first to last 250 s window).**

| Stream | Rows per frame | First window | Last window | What grows |
|---|---|---|---|---|
| handling witness | 1 | 12.0 KB | 247.9 KB | `control.order_history` (`CellControl.summary()` puts the whole order history in every frame's row): 0 to 201 KB |
| outbound witness | 1 | 13.1 KB | 94.7 KB | `control.transport` (4.2 to 48.5 KB) and `physical_items` |
| capper witness | 2 | 8.3 KB | 26.0 KB | `pairs`, 1.0 to 15.0 per lane, and `retainers`: every capped pair is kept, also after shipment |
| driver trace | 1/12 | 288.6 KB | 658.7 KB | `handling.order_history` (to 201 KB) and `capper` |
| Q502 witness | 1 | 69.5 KB | 71.3 KB | (flat) |

Over the run the rows written per frame grow from about 135 to about 520 KB. In-memory event logs also grow linearly:
`reservation_events` by about 80,000 events per 250 s (about 1.06 million at the end, 158 MB of JSON), and
`liquid_transfer_events` by 5,000 per 250 s. Neither is read per frame.

**Offline cost of the growth.**
- **JSON serialisation plus level-1 gzip.** The rows sampled in each window were re-serialised and compressed the way
  the driver writes them (`time_rows.json`). The cost rises from 2.87 to 7.85 ms per frame: handling 0.21 to 2.43,
  outbound 0.11 to 1.09, capper 0.35 to 1.49 (two rows), trace 0.52 to 0.96, Q502 flat at about 1.8.
- **In-loop ratio.** In `rev15_profile` the corresponding sections (capper, handling, outbound and Q502 witness, and the
  trace write) took 4.84 ms per frame in the loop, against 2.87 ms offline for complete_v1's first window: a ratio of
  about 1.7.
- **In-loop estimate.** About 8.4 ms per frame of growth.
- **Capper pairs.** `CapperScene.read()` runs `seat_geometry`, the force dot and the relative speed for every lid-body
  pair within 0.2 m. A capped pair stays within 0.2 m for the rest of the run: the boundary park moves a shipped body
  and its lid together. Offline, a near pair costs 0.041 ms and a far pair 0.004 ms (`time_pairs.json`, numpy rotation
  in place of pxr). The 28 added pairs cost about 1 ms offline. In `rev15_profile`, `capper_read` rose 0.76 ms while
  about 6 pairs were added, about 0.13 ms per pair in the loop. So the estimate is about 1.6 to 3.6 ms per frame.

**Accounting, by 250 s window.**
- **Measured rise.** From the first window: +5.4 ms in the second window, +18.3 ms in the window at 3,000 s.
- **Predicted rise.** Witness and trace serialisation (×1.7) plus capper pairs (0.13 ms each): +1.6 ms and +11.7 ms.
- **The early step.** The second window's step (about +3.8 ms not predicted) happens while the boundary supply first
  enables bodies. smoke_v7's regression found 0.64 ms per frame per enabled body; the enabled count is bounded after
  that, because a shipped body is simulation-disabled.
- **After 250 s.** The prediction explains about 10.1 of the measured 12.9 ms (about 78 %). About 2.8 ms over 2,750 s
  is not attributed.

**Ranked hypotheses.**
1. **Growing per-frame witness and trace rows** (strong: measured sizes, offline timing). The handling witness alone
   goes from 0.2 to 2.4 ms per frame offline, because the full order history is re-serialised 120 times per simulated
   second. About 8 ms of the 18 ms, roughly 45 %.
2. **Capper pairs that are never retired** (medium-strong: measured pair counts, offline timing and the rev15 trend).
   Capped and shipped pairs stay in `geometries`, `pairs` and `retainers`. About 1.6 to 3.6 ms.
3. **Early enabling of boundary bodies** (medium: timing coincides; smoke_v7 regression). About 3 to 4 ms, in the first
   250 s only, then flat. It is a step, not a drift.
4. **The heap growing with retained event logs** (low to medium, untested). About 1 million retained event dicts. Under
   `gc.freeze` and CPython's 25 % rule for full collections, generation 2 should stay roughly constant per frame:
   `rev15_profile` measured 0.02 to 0.06 ms. But generation 1 rose from 1.32 to 1.56 ms within 240 s, and cache effects
   are not excluded. A candidate for the unattributed 2.8 ms.
5. **Kit, PhysX or the host** (low, untested): `app.update()`, the physics step, Defender real-time scanning of about
   17 GB of growing gzip files (real-time protection is on; exclusions are not readable without admin). Nothing in the
   stored data separates these. OneDrive is not running, and no account is configured.

**Proposal (not declared or implemented here).** A future revision, declared before use and verified like revision 15
(byte identity of every output after decompression):
- **(a) Identity-safe: cache the JSON of slow-changing sub-objects.** `order_history` changes only when an order
  completes. `control.transport` and the capper retainers change only on events. The driver could keep each one's
  serialised fragment with a version counter, and splice it into the row string with the same `json.dumps` settings.
  The bytes written stay identical. A unit test can prove it against complete_v1's stored rows (splice versus full
  dumps, equal strings). Expected saving: most of hypothesis 1's growth, about 5 to 7 ms per frame late in the run.
- **(b) Not identity-safe, needs a capper re-qualification under its reference pin.** Retire a capper pair whose body
  has been collected at the boundary: skip it in `read()` and drop it from the witness. This changes the capper witness
  content and the pinned capper, so it waits for the capper fast path decision.
- **(c) Measurement first.** A `-Profile` segment late in a run (for example a C3 restart from a late checkpoint) would
  measure hypotheses 2, 4 and 5 directly.

None of these changes complete_v2, which runs at revision 15 plus revision 16 exactly as declared.

## Eighth continuation (6 December, at 4bb9bea): the D1 completion run `complete_v2` (declared before the run)

**Goal.** As complete_v1: run the coupled single-batch D1 smoke to the completion of its 20 declared orders. This is a
gate run (Tier A), with one series, judged on fixed criteria by the existing readers. Nothing is admitted or qualified
(`--development-unadmitted` stays). The only difference from complete_v1 is revision 16, through the plant gate-C build
v4.

**Series.** `complete_v2`, one attempt, under the runtime lock.

**Arguments.** These are complete_v1's (its `series.json` `cycle_args`), except `--cell-plc-build plc_build_v4`
instead of `plc_build_v3`:

```
setup/launch_m1ea_20261204.ps1 -Step stage -Build v4
setup/launch_m1ea_20261204.ps1 -Step run   -Series complete_v2 -Build v4 -Feedforward -MaxWallS 64800 -MinFreeGB 150
setup/launch_m1ea_20261204.ps1 -Step audit -Series complete_v2 -Build v4 -Feedforward
setup/launch_m1ea_20261204.ps1 -Step restore
```

**Build v4 (done before this declaration).**
- **Probe.** The M1e-a probe ran with the isaacsim stub: exit 97, manifest `manifest_probe_v4`.
- **Manifest difference.** Against complete_v1's run manifest it differs in exactly seven source hashes, all from
  revision 16: the dry program and its constants, the plant C1 program and its constants, the plant C2 program and its
  constants, and `sim/materialflow/dry_plc.py`. The plan, the arguments and every other source hash are equal.
- **The first probe is kept.** It is kept as `manifest_probe_v4_lf`. It also differed in
  `plc/robot_cell/RobotCellControl.st`, because the acceptance's regeneration had rewritten that file with LF line
  endings: the same content, other bytes. The file was restored byte-equal to the main checkout, as in complete_v1, and
  the probe was repeated.
- **Gate-C program.** `-Step build -Build v4` generated, compiled and built it (all exit 0). Against `plc_build_v3`, it
  differs only in the revision-16 lines (`TokLeft`: the declaration, the exit branch, the clear, the `VCTokItem` gate
  line and the shipment loop). Its constants differ only in the program hashes and the source manifest path.
- **Staged and checked.** After `-Step stage -Build v4`, all 24 files of the build receipt hash-match the checkout.

**Run environment.**
- The worktree's tracked files are byte-equal to the main checkout, except the files committed since (revision 16 and
  this document).
- `external/` and the input output folders are junctions to the main checkout's, as in complete_v1.

**Preconditions, checked before start.**
- No other Isaac, robot or native-line run is active, and the runtime lock is free (the launcher waits for it).
- Ports 7472, 15205 and 15206 are free.
- At least 150 GB is free on C: (`-MinFreeGB 150`; 300.2 GB at declaration). complete_v1 wrote 22 GB.

**Expected, not criteria.**
- **Course to 3,302.5 s.** complete_v1's course is reproduced to its fault point, 3,302.5 s simulated. Revision 16
  leaves the PLC's outputs identical wherever the token never names a departed body, and in complete_v1 that first
  happens at its last shipment.
- **Endpoint.** The driver then holds the component endpoint for `endpoint_stability_s` (1 s) and stops near 3,304 s.
  The simulated limit is 3,500 s.
- **Wall time.** About 40,700 s at complete_v1's rate, inside 64,800 s.

**Pass criteria.** Criteria 1 to 6 of complete_v1 ("Sixth continuation"), unchanged and judged on the same readers,
with the same single exception (`admitted_not_development_run`):
1. D3 in-tool motion.
2. Motion continuity.
3. No fault.
4. Joint velocity: 4'a and 4'b.
5. Completion at the driver's own endpoint.
6. Every check of every declared reader.

No bound changes.

**Readers.** As complete_v1, into `complete_v2_readers/`. The wall rate is read with `setup/frame_wall_rate.py` and
reported, not judged.

**What counts as failure, and what happens after one.** As complete_v1. Every failure is preserved. A reader-only fault
gets a declared reader revision and a re-read of the stored run into a fresh folder, not a new run.

### complete_v2 results (7 December): pass, all 20 orders to the driver's own endpoint

**Run.** One attempt as declared (`--max-attempts 1`, wrapper classification `final`, exit code 0, `outputs_written`
`result.json`). Free space on C: was 300.2 GB at the start (precondition: at least 150 GB) and 277.9 GB after. The
attempt started 19:42:15 UTC on 6 December and finished 07:14:05 UTC on 7 December: 41,509.8 s of wall time, of which
526.0 s was startup and shutdown. It ended at the component endpoint, at 3,303.5 s simulated (33,035 samples). Neither
the simulated limit (3,500 s) nor the wall limit (64,800 s) was reached.

**Course to complete_v1's fault point.** As expected, complete_v2 repeats complete_v1 exactly up to the fault:
- All 165,126 dry PLC trace records of complete_v1 (frame, tick, block, the written input words, the PLC outputs `qw`
  and `ql`, the decoded images, mismatch and rebuild flags) are equal in complete_v2. complete_v2 adds 49 records
  after them (`trace_prefix_vs_complete_v1.json`).
- The 20 boundary removal ticks, the 40 carries' in-tool motion maxima, and the cell order, loading, handling,
  outbound, lid and filler event records are equal.

**Revision 16 at the old fault point.** The motion-token item word `CTokItem` again named B009 (2010) from tick 1,793,880
(2,989.8 s) to the last record at tick 1,982,100 (3,303.5 s): 6,275 block-C records, including 21 after B009's removal at
tick 1,981,470 (3,302.45 s). B009 is again the only body whose token outlived its removal (`diagnosis_ctokitem.json`).
The PLC admitted the code through `TokLeft` and the twin agreed: `dry_plc_summary.json` reports 0 mismatches, 0 echo
errors, 0 safe latches and no divergence; the dry PLC runtime exited 0.

**Verdict per declared criterion.**

| Criterion | Result | Numbers |
|---|---|---|
| 1. D3 in-tool motion ≤ 1 mm; filled-grip reader passes and is complete | **pass** | `body_in_tool_motion_bound` true: 40 carries, 13,020 judged blocks (651 per body), 0 failing, maximum 0.0505 mm (bound 1 mm). The reader reports `passed` and `complete` true, all 14 of its checks true. Maximum ledge-point offset 0.027 mm; maximum tool-lid contact 0 N. |
| 2. Motion residual < 2 mm and `continuous_original_body_motion` | **pass** | `maximum_body_motion_residual_m` 0.000414 (0.41 mm, bound 2 mm); `continuous_original_body_motion` true. |
| 3. No fault | **pass** | No `failure.json`; no `failure_reason` in `result.json`; `falls` [], `overlaps` [], `lid_floor_contacts` []; maximum tool-lid contact 0 N; maximum robot-fixture contact 0 N. Dry PLC: 0 mismatches, 0 safe latches, no divergence. ROS 2: 361 of 361 results with status 4. Wet: 0 command differences, 0 protocol errors. |
| 4. Joint velocity (4') | **pass** | 4'a: pre-step readback minus command at most 5.95e-8 rad/s on all 396,420 frames, no frame without a command or without a pre-step readback (bound 1e-6); 361 motions, none with a zero command (smallest peak command 3.9e-6 rad/s); position target minus reference at most 1.20e-7 rad (bound 1e-6). 4'b: largest RMS of PhysX minus encoder velocity 0.0080 rad/s (load, joint 2), against a bound of 0.03. Per-group maxima: approach 0.0072 (62,898 frames), load 0.0080 (161,328), unload 0.0077 (120,720). |
| 5. Completion (driver endpoint) | **pass** | `component_expectation_met` true, `component_endpoint` true, `full_stability_s` 1.0, `final_sim_s` 3,303.5: the twentieth shipment at 3,302.5 s plus the 1 s hold. 20 boundary removals, 20 supported exports. |
| 6. Completion (readers) | **pass** | Every check of every declared reader is true, except the declared `admitted_not_development_run` (false by design). See the table below. |

**Overall: pass.** All six criteria hold. This is the first M1e-a run to complete its declared order set.

**Readers.** The launcher's audit step ran every declared reader (audit exit 0) into `complete_v2_readers/`.

| Reader | Outcome |
|---|---|
| `audit_robot_cycle` (cycle) | 734 checks true; the only false check is `admitted_not_development_run`, the declared exception (so its top-level `passed` is false by design). The six completion checks named in criterion 6 are true. |
| `audit_native_recording` (recording) | pass, 12 checks (1,652 video frames, 0.1 to 3,302.1 s) |
| `audit_boundary_sink --scope s02n` | pass, 9 checks (20 removals, 20 shipped, 0 back-pressure refusals); `run_completed_without_fault` and `every_export_shipped_and_every_shipment_exported` true |
| `audit_dry_plc_trace` (13a) | pass, 13 checks (66,070 K and C, 33,035 S transactions; exchange mean 14.7 ms, maximum 111.1 ms) |
| `gate_c_evidence`, `audit_gate_c` (13b) | pass, 4 checks (389,443 causal-trace records; 615 signals mapped, 611 required) |
| `audit_robot_job_trace` | pass, 8 checks (361 of 361 jobs; 66,070 PLC scans forwarded once) |
| `audit_ros2_robot_trace` | pass, 8 checks |
| `audit_plant_wet_trace` | pass, 7 checks (62,352 transactions) |
| `audit_dose_coupling` | pass, 8 checks (D1 to D7 true; 0 head and request mismatches) |
| `audit_filled_grip` | pass and complete, 16 checks (criterion 1) |
| `diag_d3_feedforward` | values as in criterion 4 |
| `diag_filler_head` | reported |

**Wall rate (reported, not judged).** `setup/frame_wall_rate.py`: 103.39 ms per frame overall (frames 6 to 396,420);
88.22 ms in 0 to 85 s, 90.20 ms in 85 to 150 s and 104.07 ms in 150 to 3,303.5 s. complete_v1 had 101.11 overall and
101.69 in the last phase. In 250 s windows (`rate_windows_250s.json`) the drift is the same as complete_v1's: 90.35 ms in
the first window, rising to 107.17 ms at 2,000 to 2,250 s and 107.91 ms in the last window (complete_v1: 90.36 to
108.62). One window, 2,250 to 2,500 s, is 113.33 ms against complete_v1's 104.46. The simulation in that window is
identical, so this is host-side. Its cause was not measured. The drift findings and the undeclared proposal above
therefore stand unchanged.

**Evidence.** `docs/evidence/s1-m1ea-20261204/complete_v2/` holds sanitised small evidence:
- the series file, the run and launcher logs, the wall-rate files and the small event files;
- `progress_summary.json` and `result_summary.json`: the keys under 4 kB of `progress.json` and `result.json`, with
  the dropped key names listed;
- every reader's JSON and log, except the gate-C evidence intermediates (witnesses, signal map, layer map);
- the diagnosis outputs, with their scripts in `tools/`.

Raw outputs stay in `outputs/s1_m1ea_20261204/complete_v2/` (about 22 GB).

**Next.**
- W3b, as planned.
- In parallel, declare the identity-safe drift revision (a), the cached JSON splice, with its byte-identity test
  against complete_v1's stored rows, before any further long run.

## Ninth continuation (7 December, at 5195784): revision 17, the cached order-history splice (declared before any change)

**Goal.** Remove the largest identity-safe part of the wall-rate drift (hypothesis 1 of the drift investigation above):
the full order history is re-serialised into every frame's handling witness row and into every trace row. This is
proposal (a), restricted to the order history. No run is part of this declaration.

**Scope.**
- In: `CellControl.summary()['order_history']` as written by `sim/materialflow/native_robot_cycle.py` in two places:
  the handling witness row (`control.order_history`) and the trace row (`handling.order_history`). It reaches 201 KB
  per row late in complete_v1.
- Out: `control.transport` and `physical_items` in the outbound witness (mutable dicts with no append-only
  invariant), and the capper `pairs` and `retainers` (they come from `native_capping.py`, which the capper reference
  gate pins; that is proposal (b)). `native_robot_packaging.py` and `native_packaging.py` are not M1e-a drivers and
  are not changed.

**Why it is identity-safe.**
- `CellControl.history` is append-only. Its only writers are the two `append` calls in `cell_control.py`, and every
  entry is a `copy.deepcopy` made at the moment the order closes. Nothing writes into an entry afterwards.
- With the driver's settings (`allow_nan=False`, default separators, `ensure_ascii`, no indent, no key sorting),
  `json.dumps` of a list is `'['` + `', '.join(json.dumps(item))` + `']'`. So a list fragment assembled from cached
  per-entry fragments equals the full serialisation of the list.
- The row is serialised with the list replaced by a sentinel string, and the sentinel's JSON form is then replaced by
  the fragment. The replacement happens only if the sentinel's JSON form occurs exactly once in the row string;
  otherwise the row is serialised in full, as now.
- The cache is invalidated (rebuilt from the list) if the list object changes (the driver reassigns `handling` when
  the PLC twin takes over), if the list gets shorter, or if any cached entry is no longer the same object at its index.

**Code (revision 17).**
- New module `sim/materialflow/json_splice.py`: `CachedListJSON` (per-entry fragment cache with the invalidation
  rules above) and `dumps_with_list(row, path, cache)` (sentinel serialisation and splice, full fallback).
- `native_robot_cycle.py`: the two writes use one shared cache for `handling.history`. No other output changes.
- A counter of spliced and fallback rows is added to the stdout summary only, not to any output file.

**Acceptance (all must hold before any run uses revision 17).**
1. Unit tests (`tests/test_json_splice.py`, synthetic): equality with `json.dumps` for empty, one-entry and growing
   lists, non-ASCII strings, nested floats; fallback on a sentinel collision; rebuild on list replacement, on shrink
   and on an entry replaced by another object; `allow_nan=False` still raises on NaN.
2. Byte identity against complete_v1's stored rows (`outputs/s1_m1ea_20261204/complete_v1/attempt_1`, read-only), by
   a new script `setup/verify_history_splice.py`:
   - streams: `handling_physics_witnesses.jsonl.gz` and `trace.jsonl.gz`;
   - rows: every 500th handling row and every 25th trace row, plus the first row after every change of the history
     length, in both streams;
   - the history is fed into one persistent list in stream order (appending only the new entries, after checking that
     the stored prefix is unchanged), so the incremental path of the cache is exercised as in the driver;
   - per checked row: `json.dumps(row)` equals the stored line, and the spliced string equals the stored line;
   - coverage: every history length from 0 to 20 occurs among the checked rows of each stream; zero fallbacks.
3. The existing test suite passes (`uv run --offline --with pytest python -m pytest tests`).

**Reported, not judged.** Offline time per row of full versus spliced serialisation (with level-1 gzip) for the
checked rows of complete_v1's last 250 s window. The drift investigation predicts most of about 2.2 ms per frame offline
for the handling witness and about 0.4 ms per trace row, roughly 4 to 6 ms per frame in the loop.

**What this does not establish.** The in-loop saving. It is measured at the next run that uses revision 17 (the
2-order short check required by process change A), from its wall rate against complete_v2's first windows; a full
drift answer needs a long run.

**Failure.** Any differing byte or any fallback in acceptance 2 rejects revision 17 as declared; the driver stays at
revision 16 and the failure is recorded here.

### Revision 17 results (7 December): byte identity holds; the offline saving is smaller than predicted

**Amendment 1 (made during implementation, before acceptance 2 ran).** `sim/materialflow/json_splice.py` is added
to the driver's snapshotted source list (`sources`), as revision 15 did for `frame_fastpath.py`. A run manifest of
revision 17 therefore differs from complete_v2's in the driver and this one new source.

**Acceptance 1 (unit tests): pass.** `tests/test_json_splice.py`, 8 tests.

**Acceptance 2 (byte identity on complete_v1's stored rows): pass.** `setup/verify_history_splice.py` on
`complete_v1/attempt_1`, read-only (`docs/evidence/s1-m1ea-20261204/rev17/identity_complete_v1.json`):

| Stream | Rows | Checked | `json.dumps` = stored | Splice = stored | Fallbacks | Cache rebuilds | History lengths |
|---|---|---|---|---|---|---|---|
| handling witness | 396,305 | 813 | 813 | 813 | 0 | 1 (the first list) | 0 to 20, none missing |
| trace | 33,025 | 1,341 | 1,341 | 1,341 | 0 | 1 | 0 to 20, none missing |

The stored prefix of the history never changed between checked rows, so the cache was fed by appends only, as in the
driver.

**Acceptance 3 (existing suite): no new failure, but the suite is not green at the base.** At 5195784, without
revision 17, four tests fail (`test_factory_domain_v5_admission::test_failed_full_regression_blocks_study_creation`,
`test_native_input_receipts::test_cleanup_never_requests_another_step_after_an_uncertain_step`,
`test_s01n_v3::test_cycle_wires_the_flag_opt_in`, `test_s01n_v4::test_readers_gate_on_the_manifest_flag`) and
`test_native_attack_path_media` cannot be collected (`imageio_ffmpeg` is not in `.venv`). With revision 17: 754
passed, 15 skipped, the same three of those failures and the same collection error; the domain-v5 test passed on that
run. Revision 17 adds no failure. The criterion as written ("passes") is not met by the repository itself; this is
recorded, not waived silently.

**Reported, not judged: offline saving.** Last 250 s window of complete_v1, serialisation plus level-1 zlib of the
row string:
- handling witness (every frame): 2.48 to 1.50 ms per row, 0.97 ms saved;
- trace (one row per 12 frames): 11.70 to 10.69 ms per row, 1.01 ms saved, 0.08 ms per frame.

About 1.05 ms per frame offline, about 1.8 ms per frame in the loop with the investigation's ratio of 1.7. The
declaration expected roughly 4 to 6 ms. The difference: only the JSON encoding of the history is removed; the
compression of its bytes, which are still written every frame, remains, and the drift investigation's per-stream
figures included that compression. So revision 17 removes about 10 % of the 18 ms drift, not most of hypothesis 1.

**Verdict.** Revision 17 is accepted as declared (identity-safe, acceptances 1 and 2 pass, acceptance 3 recorded as
above). It is used by the next run, the 2-order short check, whose wall rate is reported against complete_v2's.

**Consequence for the drift.** The remaining identity-safe margin in hypothesis 1 is small. A larger saving needs a
change to what is written, for example writing the order history once per change instead of in every row. That
changes the handling witness and trace schemas. No reader under `setup/` reads `order_history` from those streams
(only this revision's verifier), but the change ends byte comparability with earlier runs, so it is a separate,
declared output revision, not part of revision 17.

## Tenth continuation (7 December, at 14d48be): the short check `short_v1` with build v4 and revision 17 (declared before the run)

**Goal.** Process change A (`docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md`, section 4): a 2-order closed-loop run that
must pass through the last shipment, the 1 s endpoint hold, `result.json` and every reader before any further long
run. It is also the first run of revision 17, so it measures that revision in the loop. Development run (Tier B),
nothing admitted or qualified (`--development-unadmitted`).

**Build declared: v4.** `setup/short_check_m1ea.ps1` defaults to `-Build v3`, which predates revision 16 (`TokLeft`).
This check passes `-Build v4` explicitly in both steps; the probe and PLC build are `manifest_probe_v4_o2` and
`plc_build_v4_o2`.

**Commands** (in the main checkout, `D:\CPS`, at the commit of this declaration):

```
setup/short_check_m1ea.ps1 -Step prepare -Build v4
setup/short_check_m1ea.ps1 -Step run -Series short_v1 -Build v4
```

**Arguments.** Exactly section 4 of the process note: complete_v1's (and complete_v2's) arguments with `--order-count 2`,
`--cell-plc-build outputs/s1_m1ea_20261204/plc_build_v4_o2`, `--maximum-sim-s 900`, `--maximum-wall-s 14400`, and
`--ros2-arm-velocity-feedforward` (the wrapper's default). No other change.

**Source.** Revision 16 and revision 17 (this document's "Ninth continuation"). Against complete_v2's run manifest, the
probe manifest is expected to differ in the driver, the new `json_splice.py`, and the order-count-dependent plant
constants; any other difference is recorded before the run step.

**Location.** This is the first M1e-a run in the moved checkout: outputs go to `D:\CPS\outputs\s1_m1ea_20261204\`.
Earlier M1e-a outputs stay in their agent worktrees. The old C: checkout path is a junction to `D:\CPS`, so the WSL
paths in the launcher and the pinned configs resolve.

**Preconditions (checked before the declaration).** The runtime lock is free; no Isaac, robot-cycle or native-line
process is running; ports 7472, 15205 and 15206 are free; D: has about 1.1 TB free. The run step takes the lock.

**Pass criteria.** Section 4 of the process note, unchanged:
1. `result.json` exists, `failure.json` does not, `component_expectation_met` and `component_endpoint` are true;
2. every reader of the audit step passes with every check true and none refused, the only exception being the cycle
   reader's `admitted_not_development_run`; `diag_filler_head` exits 0 and writes its output;
3. `diag_d3_feedforward` writes its output.

**Expected, not criteria.** No W4 identity fault after the second shipment (revision 16). Endpoint near 625.6 s
simulated (about 75,070 frames); wall time about 7,600 to 8,100 s.

**Reported, not judged.** The wall rate in 250 s windows (`setup/frame_wall_rate.py`) against complete_v2's first
windows (90.35 ms in 0 to 250 s); revision 17's stdout counters (`history_splice_rows`, `history_splice_fallbacks`,
expected 0 fallbacks). Revision 17's history is short here (at most 2 entries), so a saving is not expected to be
visible; the in-loop saving needs a long run.

**Failure.** As the process note: a fault writes `result_partial.json`, the check fails, every output is kept, and a
reader-only fault gets a declared reader revision and a re-read, not a new run. No long run starts until a short check
passes.

**Prepare step and pre-run findings (before the run step).**
- **First prepare, kept as `*_crlf`.** Probe exit 97; generator, compile and build exit 0. Against complete_v2's run
  manifest it differed, beyond the declared differences, in the source hashes of `plc/dry_line/DryLineControl.st`,
  `plc/plant/PlantControl.st` and `plc/plant_c2/PlantControl.st`. Their content is equal; the main checkout held them
  with CRLF line endings, while complete_v2's worktree held the committed LF bytes. The main checkout's Git resolves
  `core.autocrlf` to true from the system configuration, so 366 tracked files there have CRLF working copies over LF
  blobs; 51 other manifest sources are among them, and they hashed the same way in complete_v2's manifest. The folders
  are kept as `manifest_probe_v4_o2_crlf` and `plc_build_v4_o2_crlf`.
- **Restored, as in complete_v2.** The three files were rewritten with the committed blob bytes (byte-equal to
  complete_v2's copies; no content change) and prepare was repeated: probe exit 97, generator, compile and build exit 0.
- **Manifest now.** Against complete_v2's it differs in exactly five leaves: `order_count` 20 to 2,
  `plan.maximum_simulation_s` 3500 to 900, `plan.maximum_wall_s` 64800 to 14400, and the source hashes of
  `native_robot_cycle.py` and the new `json_splice.py`. That is the declared set.
- **2-order program.** Against `plc_build_v4`, the generated plant program differs in one line, the order-count literal
  of the completion test (`IF 2 > 0 AND NCompleted >= 2`); the process note's "the program text is the same" holds
  except for that literal. Its constants differ in the order count (twice), the two program hashes and the probe path.

### short_v1 results (8 December): pass

**Run.** One attempt as declared (`--max-attempts 1`, classification `final`, exit 0, `outputs_written`
`result.json`), started 00:44:17 UTC and finished 02:46:40 UTC on 8 December: 7,342.0 s of wall time, of which 484.3 s
startup and shutdown, under the expected 7,600 to 8,100 s. It ended at the component endpoint at 625.4 s simulated (the
second shipment plus the 1 s hold), well inside the 900 s and 14,400 s limits. `falls`, `overlaps` and
`lid_floor_contacts` are empty. No W4 identity fault after the second shipment (revision 16).

**Verdict** (`setup/short_check_verdict.py`, `short_v1_verdict.json`): **SHORT CHECK PASS.**

| Line | Result |
|---|---|
| run | pass: `result.json`, last shipment and endpoint hold met at 625.4 s |
| cycle | pass: all checks true except the declared `admitted_not_development_run` |
| recording, ros2, dry_plc_13a, job, wet, dose, gate_c_13b, boundary, filled_grip | pass: all checks true |
| gate_c_evidence | pass: evidence complete |
| filler_head, d3_feedforward | output written |

All three pass criteria of section 4 hold. Under process change A, a long run may now be declared.

**Reported, not judged.**
- **Revision 17 counters** (stdout): `history_splice_rows` 81,302, `history_splice_fallbacks` 0.
- **Wall rate** (`setup/frame_wall_rate.py`, frames 6 to 75,048): 91.39 ms per frame. complete_v2 over the same frames:
  93.56. By window, short_v1 against complete_v2: 0 to 85 s 86.63 against 88.22; 85 to 150 s 88.35 against 90.20; 150 to
  625.4 s 92.65 against 94.97. The difference (1.6 to 2.3 ms) is already present before the first order closes, while
  the history is empty and revision 17 has nothing to save, so it is host-side (for example the outputs now on D:), not
  revision 17. As declared, revision 17's in-loop saving is not visible at 2 orders.

**Evidence.** `docs/evidence/s1-m1ea-20261204/short_v1/`: the verdict, wrapper log, series file, wall-rate files
(short_v1 and complete_v2 over the same frames), the probe manifest, `result_summary.json` (keys under 4 kB of
`result.json`, dropped key names listed) and every reader's JSON and log except the gate-C evidence intermediates; local
paths are replaced by `<checkout>`. Raw outputs: `outputs/s1_m1ea_20261204/short_v1/` (3.7 GB) and `short_v1_readers/`.

**Next.** The handover's next items: re-establish the remaining M1 items (the capper fast path or its successor pin,
the plant PLC regenerated for the S1 plan, the stop schedule in the native and robot-cycle drivers, a declared
`dock_full` variant), then M2. A further long M1e-a run needs its own declaration and, if the drift matters, a declared
output revision for the history (see revision 17's results).
