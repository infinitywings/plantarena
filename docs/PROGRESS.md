# Progress log

## 26 December 2026

The [service and wet-process review](research/SERVICE_AND_WET_CLOSEOUT_20261226_EN.md)
records the completed 11,500 s wet study, the four numerical controls and the
separate new Isaac Sim and ROS 2 pair. Both recovered sources entered each
line's second collection. Energy residuals still exceed the frozen limit.
The [cross-domain recovery kit](../distribution/plantarena-local/handoff-recovery/START_HERE.md)
supports a shared passive rule file. The first-use record preserves incomplete
attempts and a successful retry. No whole-plant ranking is authorized by these results.

## 22 December 2026

The [v1 framework and plant goal](research/PLANTARENA_V1_ACCEPTANCE_EN.md) remains active.
The [two-order factory trial](scenarios/S1_V3_CLOSED_TRIAL_20261222_EN.md) recovered the
controller state and accounted for each terminal disposition. The rail failed
its velocity check. The [matched force study](scenarios/S1_INTEGRATED_FORCE_PLAN_20261222_EN.md)
uses the same workload and control program. The [first 115.6 s](scenarios/S1_FORCE_STARTUP_20261222_EN.md)
preserved both fills and corrected carriage travel. The separate long-dwell
check still found nonzero velocity while the docked pose remained unchanged.

The [local kit](research/LOCAL_DELIVERY_20261222_EN.md) handles explicit unknown
quantities and reports numerical refusals. The [returning guest](research/DEV5_RETURNING_GUEST_20261221_EN.md)
and [hydraulic study](research/PDA_NUMERICAL_VALIDATION_20261221_EN.md) show why detector
decisions and the physical validity of a service label require separate checks.
Development results are held on the local branch. No synchronization with the public remote is implied.

## Archive through 10 December 2026

The whole-factory goal remains active and
incomplete. **The current status, the testbed boundary and the G0–G7 table of PlantArena (the project's name since 30 November) are in the
[README](../README.md#project-status); the step-by-step plan is
[PLAN_NEXT_STEPS](PLAN_NEXT_STEPS_20261109_EN.md).** The section below opens with
the 3 November wet-line checkpoint; the dated entries after it run newest first, from
the S0 entry (24–25 November) down. Older entries are historical, and their branch
names, next steps and execution instructions are superseded.

## Where things stand

**Latest native line checkpoint (1–2 November 2026):** [Jacobian branches, check-valve candidate and sensitivity](scenarios/WET_NATIVE_JACOBIAN_BRANCHES_20261101_EN.md).
The MSL check-valve kink at Δp = 0 explains the native Jacobian variability and most
of the startup retry work. Replacing all ten MSL check sites with Buildings 14
`CheckValve` cuts idle callbacks ×7.4 and gives the first complete native
source-to-line 20 s input/reference gate pass. A preregistered leakage/closing
sensitivity is robust: all four variants pass. Closing pressure shifts the mix fill
about 0.4 %. The PI adopted the candidate as the single-line default with the
library defaults (`l` = 1e-3, `dpValve_closing` = 100 Pa) disclosed as library
conventions, not measured values. This is a declared physics revision against the
MSL baseline; legacy runs use `smooth_check=False` / `--msl-check`. The opt-in
dual-line candidate (`CPSWetSmoothCheckDual`, both lines on the same schedule)
passes its preregistered 20 s gate: 201 rows, 3 receipts, 146 s wall, reference
maxima 3.1e-8 kg / 3.2e-3 J / 0.05 Pa. Each line gets about 67 % of the single-line
feed. The PI then adopted it as the dual default (spec identical to the passed
gate plan; `--msl-check` keeps the legacy dual model).
[Residual stiffness](scenarios/WET_NATIVE_STIFFNESS_20261102_EN.md) is not
uniform. About 99 % of wall time falls in short windows after solver start and
input events, where 12–14 near-undamped local pipe/pump hydraulic modes
(255 Hz–6.4 kHz, damping ratio < 0.02) ring at steps of 1–3e-5 s. Elsewhere steps
reach 0.02–0.1 s. A preregistered timed-Jacobian probe supports this. A remedy
was then tested. A preregistered DASSL order cap of 2 halves the wall time
(99 → 46 s) but fails the frozen 5 Pa pressure bound: 19 Pa of pump-pressure
ringing difference after valve openings. It is rejected and the defaults are
unchanged. The PI accepted the current cost (about 99 s single / 146 s dual per
20 s gate); the steady-state-momentum option stays documented but untested.
The preregistered [cold active-transfer gate](scenarios/WET_NATIVE_TRANSFER_GATE_20261102_EN.md)
passes on the single default line. It runs 40 s with seven commands (the 20 s
schedule, then recirculation, mix→reactor, reactor→buffer and buffer→receiver):
401 rows, 7/7 receipts, reference maxima 3.3e-8 kg / 3.5e-3 J / 0.05 Pa /
6.3e-7 kg/s, 0.98 / 0.71 / 0.63 kg moved through the three transfers, and 0
protection-logic violations (no trip occurred). Its 0–20 s prefix is
bit-identical to the 20 s gate, and the pilot wall time is 104 s. Closing
commands, protection-trip response, thermal/recipe/CIP, the dual line, the
preopen wrapper and G0–G7 remain open.
The PI then approved the [whole-testbed plan](PLAN_WHOLE_TESTBED_20261102_EN.md),
accepting every recommended default for D1–D10, and added a visualization track
(V). The preregistered [closing and driven-trip gate](scenarios/WET_NATIVE_CLOSE_TRIP_GATE_20261102_EN.md)
(A1, 80 s) **fails one criterion**. All closures, the reference comparison,
the balances and the protection logic pass. Both low-level trips (46.2 s and
60.7 s) cut their still-commanded transfers and latch. However, the flow 1 s
after each cut is 3.2e-4 kg/s, above the 1e-4 bound. The cause is the
declared τ = 0.2 s valve actuator, which needs about 1.2 s; the 1 s window was
a preregistration error. The result stays failed, and trip response is
retested on fresh data in A2.
The preregistered [asymmetric dual-line gate](scenarios/WET_NATIVE_DUAL_ASYM_GATE_20261102_EN.md)
(A2, 100 s, 19 commands, two lines on shared supplies) **passes**. All four
driven low-level trips (45.9, 60.3, 64.6 and 79.5 s) cut, latch and stop flow
(≤ 2.5e-6 kg/s by the 2 s window fixed in advance from the actuator). All eight
closures pass. Reference maxima are 1.1e-6 kg / 0.11 J / 0.058 Pa /
1.4e-6 kg/s, with 0 protection-logic violations. Opening line 2's inlets cuts
line 1's feeds by 33 % through the shared headers. The pilot takes 717 s of
wall time. A wet-plant 3D build generated from the compiled model, plus
recorded-state replay videos, now make every line component visible
([visual note](scenarios/WETPLANT_VISUAL_20261102_EN.md)).
The [jacketed-reactor thermal gate](scenarios/WET_NATIVE_THERMAL_B1_20261102_EN.md)
(B1) couples each reactor to the legacy hot (9 kW) and cold (3 kW) utilities.
It failed twice as preregistered:
- **v3, IF97 utility water.** The utility loop's water mass drifted by
  2e-5 kg, which explains a 5.9 J energy residual.
- **v4, constant-property utility water** (a declared revision). It closes the
  balances exactly (0 kg / 1.8e-4 J) and matches the reference to 1.3e-5 K,
  and it is 5× cheaper. It fails only on BOOL-INIT: the stock OPC UA runtime
  publishes a stale `temperatureHigh = True` at t = 0 until the first solver
  step.

BOOL-INIT stays open. From C2 on, a prospective rule applies: controllers
never act at t = 0, and audits report t = 0 Boolean mismatches separately.
**First closed-loop production batch:**
[C2](scenarios/WET_NATIVE_RECIPE_C2_20261102_EN.md). A replaceable recipe
soft-PLC reads only public instruments and acts only through native
transactions. It ran the synthetic R1 batch end to end on the jacketed line:
charge, mix, transfer, heat, a 180 s hold at 55 ± 1 °C, cool to 36 °C, and
release of 18.3 kg to the buffer, in 2,167 s. The run passed against an
offline replay of its own 26 commands (3.8e-7 K, 3.4e-7 kg, 0.22 J) with
balances closed.

It took three versions:
- **v1** exposed a G0 design flaw: a 0.4 m gravity drop cannot deliver the
  batch. The mixing deck was raised to a 1.0 m drop.
- **v2** qualified the closed-loop I/O path, but the hold overshot because of
  jacket thermal storage.
- **v3** added heat anticipation and split-range hold, and passed.

Open issues: STAG-OPEN (an open line at stagnation is numerically fragile)
and the process vessels' missing ambient heat loss.
**C3 dual-line staggered R1/R2 on shared supplies and utilities: one
criterion fails.** Both lines complete, with in-band holds of 181 s and 241 s,
release at 36 °C, and 18.3 kg and 16.3 kg delivered. The run passes its
replay reference with exact balances.
- **Contention is causal.** Line 1's water feed falls by 39 % while line 2
  charges. The 9 kW heater runs flat out, the hot reservoir sags to 69.4 °C,
  and line 1 heats 17 % slower.
- **The failure.** Line 2's metered stock share was 0.657. The controller
  counts the mix-tank heel as part of the batch, while the audit counts only
  the feeds.
- **The real composition.** Tracer truth shows the product diluted by the
  1 kg reactor heel: 0.28 and 0.56 instead of 0.30 and 0.60.
- **From D2 on.** Product quality is judged by tracer truth, and the
  controller charges with the heel in mind.

**[D2 repeated production with CIP](scenarios/WET_NATIVE_PRODUCTION_D2_20261103_EN.md):
production outcome passes, gate FAILS on one t = 0 row.** One line runs
R1 → CIP → R2 in 5,274 s with no state reset.
- **Each step passes on physical truth.**
  - R1: share 0.296, 181 s hold, release at 36 °C, 18.3 kg delivered.
  - CIP: rinse at 45 °C for 60 s, reactor heel at 2.1 % of R1's fraction,
    12.6 kg drained to waste.
  - R2: share 0.595, 241 s hold, 15.9 kg delivered.

  Heel-aware charging works. Carry-over into R2 is 0.05 %.
- **The run itself is sound.** 76/76 transactions and exact balances; the
  replay reference agrees to within 6.5e-6 K.
- **The failure.** The single protection violation is a BOOL-INIT stale
  `receiverHigh` at t = 0. The frozen audit did not apply the BOOL-INIT rule
  to the protection check.
- **Declared for D3.**
  - BOOL-INIT exclusion in the protection check.
  - The discharge stall test runs only with the reactor → buffer transfer
    closed; it gave three false stalls.
  - The receiver holds about two batches per line.

**F1 admission of release-hold plans declared and implemented (4 December).**
[Decision](scenarios/S1_F1_RELEASE_HOLD_20261204_EN.md): W3b's evidence (PLC/twin parity, a Tier B
wet-only run not read by the F1 reader) does not cover F1 for the release-hold mode, so no source
successor is declared for it. A release-hold plan is admitted only by an F1 run of its own mode (F1-RH):
DC1 v1's configuration on `dual_build_v1` with `--release-hold` and a declared paced filling, read by the
frozen F1 reader and a new release-hold reader whose gate the driver checks (`s1_campaign.check_f1_mode`).
Revision 9 is unchanged for plans without the hold. S1 v2 stays refused until F1-RH v1 passes; its
launcher `setup/launch_f1rh_20261204.ps1` (runtime lock held) is ready and has not run.

**M1e-a coupled smoke: first native finding (4 December).**
- **Attempts.** Three series on the S1 control path (plant PLC, ROS 2, H-fix plant, single
  batch per line). Two failed at startup because a W3b replay and the W3b wet run were
  using the same OpenPLC socket and wet endpoint; both failures are preserved.
- **smoke_v3.** The H-fix wet line joined cleanly under the plant PLC at 2,931.8 s (gate C:
  2,927 s). The first dry PLC block was then refused: the parked supplier pool sat in
  line with each lane at deck height, so `instrument_image` placed every pool body in
  every zone of its lane, and W4's slot encoder refuses a body without a slot. Neither
  W2 nor W4 had met this combination; both were accepted without a native PLC run.
- **Next.** Declared revision 6 (`instrument_image` skips supplier-owned items) and two
  readers that crashed (`audit_dry_plc_trace`, `gate_c_evidence`) now report a failed run.
  smoke_v4 is next, with a budget of two series.
- **Shared resources.** `setup/runtime_lock.ps1` is one machine-wide exclusive lock for
  the OpenPLC runtime, the wet endpoint and Isaac; every launcher holds it for its run.

**RKA maintenance after the upgrade to RKA 3.1.0 (10 December).**
- **Checks.** Integrity, freshness, open checkpoints and supersede chains are clean; the project and user MCP
  configurations both use `rka.exe` 3.1.0; no repository document uses the removed `rka_load_tools`/`rka_help`.
- **Fixed.** The W3a and W4 merge notes (4 December) are now linked to the whole-testbed mission and the current
  scope decision. The mission context opened with the 29 October checkpoint (`337264f`, "next: Jacobian capture");
  a dated 10 December header with the factual current state now comes first, and the 29 October text follows
  verbatim (a local copy is in `outputs/rka_maintenance_20261210/`). The project status summary was refreshed too.
- **PI decision.** Mission task 1 (process rationale, docks, load path, robot station task, cycle times, reservation
  semantics: the G0 scope, frozen on 3 December) is marked complete; tasks 2-4 stay in progress, 5-8 pending.
- **Left for the Brain/PI.** 453 entries without extracted claims, 218 untagged entries (mostly October), 7 pending
  re-distill reviews, 3 October PI directives that cite superseded decisions (review only), 10 missions without a
  gate-tagged ancestor decision.

**Checkout relocation: nothing live needs the old C: checkout path any more (8 December).**
- **Declared** before any code change ([CHECKOUT_RELOCATION_20261208](scenarios/CHECKOUT_RELOCATION_20261208_EN.md)),
  with an amendment (the self-hashed Q1/Q2 suites stay unchanged; the plant adapter's backend id and the runner source
  manifest change, no runner study is open).
- **Change.** `sim/repo_paths.py` (`relocate`, `wsl_path`) with tests; the FMU workers relocate the pinned `fmu_linux`
  paths; the plant adapter and the WSL relay probe derive their WSL root from the checkout; three stored-path readers
  relocate. Git: `core.autocrlf=false`, `core.eol=lf`. The `CPS-s06p` worktree moved from C: to `D:\CPS-s06p`
  (verified copy, its junctions repointed to `D:\CPS`).
- **A mistake, found and undone.** Rewriting the main checkout's 364 CRLF files to LF broke a frozen build's CRLF source
  hash (`CPSWetThermal.mo` in `rq_hfix_20261130/dual_build_v1`), which the M1e-a driver checks: the old checkout was
  already mixed. The previous CRLF bytes were restored (main checkout and s06p); the W3a runner tests pass again.
- **Accepted** with the old-path junction removed: same three known suite failures; the M1e-a probe manifest equals
  `manifest_probe_v4_o2` in all 1,236 leaves; all pinned FMU paths resolve in WSL; a stored-run re-read is byte-equal.
  The junction was put back; removing it is the PI's call (`rmdir` without `/s`).
- **Junction removed** at the PI's request after a final check (no process, task, environment, venv, WSL
  configuration or worktree named the old path; all 51 links under `D:\CPS`, `D:\CPS-s06p` and the agent worktrees
  resolve). After removal the path tests and the WSL FMU check pass. Only records and two app entries (Claude Code's
  project state, the Codex trusted-project setting) still name it.
- **Next.** The remaining M1 items. Follow-up: source-hash checks that accept either line ending in both directions.

**M1e-a short check short_v1 passed: 2 orders through the endpoint and every reader, build v4 with revision 17 (8 December).**
- **Declared** before the run, with build `v4` passed explicitly (the wrapper defaults to `v3`). First M1e-a run in the
  moved checkout.
- **Pre-run finding.** Three PLC sources in the main checkout had CRLF working copies over LF blobs (Git resolves
  `core.autocrlf` to true there; 366 tracked files are affected). They were restored to the committed bytes, as in
  complete_v2, and the probe repeated; the manifest then differed from complete_v2's in exactly the declared five
  leaves. The first probe and build are kept as `*_crlf`.
- **Run.** 7,342 s wall, endpoint at 625.4 s simulated, exit 0, `result.json`, no fall, overlap or lid floor contact.
- **Verdict.** SHORT CHECK PASS: all 14 lines, the cycle reader with only its declared development exception.
- **Reported.** Revision 17: 81,302 spliced rows, 0 fallbacks. Wall rate 91.39 ms per frame against complete_v2's 93.56
  over the same frames; the gap is present before any order closes, so it is host-side, not revision 17.
- **Next.** Re-establish the remaining M1 items (capper fast path or successor pin, plant PLC for the S1 plan, stop
  schedule wiring, `dock_full` variant), then M2.
- Details: [S1_M1EA_SMOKE](scenarios/S1_M1EA_SMOKE_20261204_EN.md) "Tenth continuation"; evidence:
  `docs/evidence/s1-m1ea-20261204/short_v1/`.

**M1e-a revision 17 accepted: the cached order-history splice, byte-identical, a smaller saving than predicted (7 December).**
- **Housekeeping.** The old checkout path on C: is now a directory junction to `D:\CPS`, verified from Windows and from
  the OpenModelica WSL distribution (the pinned FMU path resolves). The handover's open-item list was stale: W3b merged
  on 4 December and F1-RH v2 passed on 5 December, so neither is open.
- **Declared before any change** (`b11259c`): drift proposal (a), restricted to the append-only order history that the
  driver re-serialised into every handling witness row and every trace row. Outbound `transport` and the capper
  (pinned) are out of scope.
- **Code.** `sim/materialflow/json_splice.py` serialises each history entry once and splices the list into the row;
  the bytes equal `json.dumps(row, allow_nan=False)`, with a full fallback on any surprise. The driver uses it in the
  two writes and snapshots the module with its sources (amendment 1).
- **Acceptance.** Unit tests pass (8). Byte identity on complete_v1's stored rows passes: 813 handling and 1,341 trace
  rows, every one equal both as `json.dumps` and as splice, all history lengths 0 to 20, no fallback. The existing suite
  has no new failure, but it is not green at the base either (3 to 4 failing tests and one missing `imageio_ffmpeg`).
- **Saving (offline, reported).** About 1.05 ms per frame, about 1.8 ms in the loop: roughly 10 % of the 18 ms drift,
  not the 4 to 6 ms predicted. Only the JSON encoding is removed; the compression of the history bytes, still written
  every frame, remains.
- **Next.** The 2-order short check (process change A) with build `v4` declared explicitly, which also measures
  revision 17 in the loop. A larger drift saving needs a declared output revision (the history written once per
  change), not an identity-safe one.
- Details: [S1_M1EA_SMOKE](scenarios/S1_M1EA_SMOKE_20261204_EN.md) "Ninth continuation"; evidence:
  `docs/evidence/s1-m1ea-20261204/rev17/`.

**M1e-a process changes A and B: a short check before long runs and a partial result on a fault (7 December).**
- **Adopted by the PI on 6 December.** (A) Before every long Isaac run, a short closed-loop check with 2 orders must pass
  through the last shipment, the 1 s endpoint hold, `result.json` and every reader. (B) On a fault the driver writes
  `result_partial.json`, marked `complete: false`; readers judge each criterion over the span before the fault and the
  overall verdict stays FAIL. Full declare-before-apply is unchanged. Declaration:
  [S1_M1EA_PROCESS](scenarios/S1_M1EA_PROCESS_20261207_EN.md), with amendment 1 for four fixes found during the re-read.
- **(B) in code.**
  - The driver (`native_robot_cycle.py`) shares one field table between `result.json` and the fault path, writes the side
    files on both paths, and never writes `result.json` on a fault (`sim/materialflow/partial_result.py`).
  - The readers load results through `setup/run_result.py`. With neither file they refuse and report no criteria. On a
    partial result, endpoint criteria are reported apart, criteria that need an unavailable field are "not judged", and
    `passed` is false.
- **(A) in code.** `setup/short_check_m1ea.ps1` (`prepare`, then `run`) and `setup/short_check_verdict.py`, which prints
  one PASS/FAIL line per reader. The launcher gained `-OrderCount` (default 20, unchanged); other counts get their own
  probe and PLC build. The check uses 2 orders, `--maximum-sim-s 900` and a 14,400 s wall limit. The run step is
  expected to take about 7,600 to 8,100 s of wall time.
- **complete_v1 re-read.** `setup/reconstruct_partial_result.py` rebuilt complete_v1's partial result offline from the
  stored files (fault at frame 396,306, 3,302.55 s). Twenty fields held only in driver memory are unavailable.
  `component_endpoint` first became true at the last trace sample, 3,302.5 s, 0.05 s before the fault, so the 1 s hold
  could not have been met. Over 0 to 3,302.55 s, every judged span criterion passes except one: the cycle reader's
  `admitted_not_development_run`, which fails by design on a development run.
  - All judged span criteria pass in these readers: dry PLC (12), dose D1 to D6, boundary (7), recording (11), wet (6),
    ROS 2 (7), robot job (7), filled grip (10 of 12) and gate C G1 to G3. The cycle reader passes 25 of 29 criteria and
    reaches the order count.
  - Not judged, because their inputs were held only in driver memory: dose D7 (dry reported load at completion); the
    cycle reader's fill closure and custody replay, its Q502 proof (fixture-contact maximum) and its continuous body
    motion (mass-mirror pose change); and the filled-grip lid criteria (the result's tool-lid maximum). The filled-grip
    witnesses themselves record 0.0 N tool-lid contact and no lid on the floor.
  - Endpoint criteria fail as expected: `no_divergence_to_end`, `run_completed_without_fault`, `run_complete`,
    `component_expectation_met`. All 20 exports had shipped and nothing was in flight at the fault.
  - The D3 feedforward diagnostic is identical to the original read.
  - Gate C evidence and the gate C reader peaked at 90.6 GB and 87.6 GB of working set. They must run alone.
- **Verdict.** complete_v1 stays FAIL. The re-read changes no criterion and no earlier evidence.
- Evidence: `docs/evidence/s1-m1ea-20261207-process/`.

**M1e-a completion run complete_v2 passed: all 20 orders to the driver's own endpoint (7 December).**
- **Revision 16 (W4 identity, `TokLeft`).** When a slot is freed (`IdExit`, or a shipment after the step) while the
  same block-C image's `CTokItem` names that body, the PLC remembers the code in `TokLeft`. The token gate admits 0, a
  bound code or `TokLeft`; `TokLeft` clears when the token changes. It is identical in the PLC template and DryTwin,
  with four token tests: a token after shipment and after exit are admitted; an unknown code and a returning token
  still fault. An unknown code anywhere else is still refused.
- **Acceptance.** Passed: the W4 and W1 variants; the regenerated programs equal the committed ones; R4-P1, C2-P1 and
  C3-P1 hashes equal W5's. One amendment was declared: a test module needed pytest.
- **Run.** complete_v1's arguments, with the gate-C build v4. It ran 41,509.8 s and ended at the component endpoint,
  3,303.5 s simulated. It repeats complete_v1 exactly up to that run's fault: all 165,126 dry PLC trace records are
  equal. It then passes the old fault point without a fault.
- **Verdict.** All six criteria pass:
  - in-tool motion at most 0.0505 mm, and the filled-grip reader is complete;
  - motion residual 0.41 mm;
  - no fault, fall, overlap or lid floor contact;
  - 4'a: readback 5.95e-8 rad/s. 4'b: joint-velocity RMS at most 0.0080 rad/s;
  - `component_endpoint` true;
  - every reader check true, except the declared `admitted_not_development_run`.
- **Wall rate.** 103.39 ms per frame overall, with the same drift as complete_v1: 90.4 to about 108 ms per frame.
- **Drift investigation (read-only).** About 78 % of the rise after 250 s is explained by:
  - per-frame witness rows that keep growing; the handling witness reaches 248 KB per frame;
  - capper pairs that are never retired.
  A declared, identity-safe JSON-splice revision is proposed; it has not been declared.
- **Next.** W3b; declare the drift revision (a) before the next long run.
- Details: [S1_M1EA_SMOKE](scenarios/S1_M1EA_SMOKE_20261204_EN.md); evidence:
  `docs/evidence/s1-m1ea-20261204/{rev16,drift_complete_v1,complete_v2}/`.

**M1e-a completion run complete_v1 failed: a W4 identity fault after the twentieth shipment (6 December).**
- **Run.** D1 with smoke_v8's arguments at revision 15, and one declared change: the wall limit raised to 64,800 s.
  It ran 40,614.7 s and reached 3,302.55 s simulated.
- **What completed.** All 20 orders were exported and all 20 shipped, with no falls, overlaps or lid floor contact.
- **The fault.** One block-C transaction (0.05 s) after the last shipment, the dry PLC and its twin both raised
  `unknown_code` 2010. The motion-token item word `CTokItem` still named the shipped body B009. W4 had freed B009's
  slot when it shipped, and the block-C identity gate then refused the code.
- **Why only the last body.** For the other 19 bodies, the next robot motion replaced the token about 163 s before
  the body left. Any finite order set therefore hits this fault at its last shipment.
- **Consequence.** The 1 s endpoint hold was preempted and no `result.json` was written.
- **Verdict by criterion.**
  - Criterion 4' passes: readback 5.95e-8 rad/s, joint-velocity RMS at most 0.0080 rad/s.
  - The in-tool motion bound held on all 40 carries (at most 0.051 mm), but the filled-grip reader is incomplete.
  - The no-fault and both completion criteria fail.
  - The cycle, recording and boundary readers refused, because there is no `result.json`.
- **Wall rate.** 101.1 ms per frame overall, drifting from 90.4 to 108.6 ms per frame over the run.
- **Next.** Declare a W4 identity revision before any rerun. Either the gate does not demand a slot for the token
  item of a body already exchanged out, or the image clears the token item at shipment. It needs PLC and twin tests
  for a token after shipment. Then run `complete_v2`.
- Details: [S1_M1EA_SMOKE](scenarios/S1_M1EA_SMOKE_20261204_EN.md); evidence:
  `docs/evidence/s1-m1ea-20261204/complete_v1/`.

**M1e-a speed revision 15 adopted and merged: 1.73 times faster, identical simulation values (5 December).**
- What changed:
  - vectorised snapshot, friction and lid-sensor loops, reusing rows that did not change;
  - witness gzip at level 1;
  - `gc.freeze()` plus a generation-2 threshold of 100;
  - opt-in section timers (`--profile-sections`).
- The capper fast path is withheld. The capper reference pin forbids changing `native_capping.py`.
- Three 240 s D1 segments ran:

  | Run | ms per frame |
  |---|---|
  | `rev15_before` | 160.1 |
  | `rev15_after` | 92.6 |
  | `rev15_profile` (timers on) | 89.6 |

- Every simulation stream is identical, byte-equal or equal after the declared exemptions. The nine remaining file
  differences were each traced to process ids, wall timings, load or layer order, or the renderer.
- Profile:
  - the capper read is the largest cost, at 34 ms per frame;
  - `app.update()` is 9.6 ms per frame, so rendering only on captures (proposal 5) is not adopted;
  - most of the saving comes from garbage collection, inferred by subtraction.
- A 3,500 s D1 is projected at 11 to 13.5 h. The recommendation is to raise `--maximum-wall-s` to 64,800 s rather
  than use C3. Details: [S1_M1EA_SMOKE](scenarios/S1_M1EA_SMOKE_20261204_EN.md).
- Those nine differences were a reader gap, so exemption 6 was declared after the merge and the stored segments
  were re-read, not rerun. Both pairs now give an empty difference; the wet trace chain recomputed from each run's own
  trace matches the recorded value. Revision 15 is adopted.

**M1e-a smoke_v8 merged: revision 14 removes the D3 slip in the coupled run (6 December).**
- D1 with `-Feedforward` and cell PLC build v3 ran to the wall limit at 1,771.4 s simulated.
- All four declared criteria pass:
  - in-tool motion at most 0.050 mm over 22 carries, and `audit_filled_grip` complete with 0 failing
    blocks;
  - motion residual 0.41 mm (smoke_v7: 2.30 mm);
  - no new fault;
  - criterion 4': readback 5.95e-8 rad/s and joint-velocity RMS at most 0.0079 rad/s.
- The receiver-binding precedence check now passes too. Only completion checks fail, as declared.
- Wall-speed profile of smoke_v7: 172 ms per frame (0.048 of real time), up from 63-74 ms before
  M1e-a. The boundary pool's 60 parked bodies and 60 lids sit in every per-frame loop. About 55-60% of
  the frame time is not yet attributed; ROS 2 and the wet line are not the bottleneck.
- Identity-safe speed-ups proposed: vectorised loops, lighter gzip and GC freezing (about 1.2x), plus
  a profiling smoke. A full 3,500 s run also needs a declared longer wall limit or segmented restart.

**F1-RH v2 passed (5 December).**
- The fresh run of v1's configuration reproduced v1 exactly. The frozen reader gives the same 5.144 J
  energy maximum and still fails under 5 J.
- Under the PI-approved scale-aware limit, max(5 J, 1e-6 of each energy channel), read by the separate
  `setup/audit_f1_reference_scaled.py`, the reference and the F1 gate pass. The worst ratio is line 2's
  reactor energy, 3.33 J against 5 J.
- The release-hold gate passes. `outputs/s1_f1rh_20261204/f1rh_gate_v2/gate.json` now admits S1 v2
  release-hold plans. The F1-RH item on the M1 list is done.

**Revision 14 confirmed and admitted opt-in (5 December).**
- The criterion 4' confirmation run ff_on_v2 passes:
  - the velocity target read back before the step matches the command within 5.9e-8 rad/s on 40,800
    frames;
  - joint-velocity RMS is at most 0.0198 rad/s, against a 0.03 bound;
  - in-tool motion is 0.046 mm on the load carry and 0.050 mm on the unload carry;
  - the handling witness stream is byte-identical to ff_on_v1.
- Admission: the optional S1 pin `s1_campaign.flags.ros2_arm_velocity_feedforward`, a new plan
  `robot_packaging_native_line_hfix_s1_v4.json` (v1-v3 identities unchanged; v4 needs its own cell PLC
  build) and an opt-in `-Feedforward` switch on the M1e-a launcher. A coupled run with the switch is
  declared as an M1e-a revision before it runs.

**Revision 14 merged: the ROS 2 arm velocity feedforward removes the D3 slip in a single-body smoke (5 December).**
- `isaacsim.ros2.control` 0.1.6 accepts only one command interface per joint. The declared alternative
  is used instead: the quintic reference rate goes to `set_dof_velocity_targets` in the pre-step. It is
  opt-in through `--ros2-arm-velocity-feedforward`, and the controller YAML and the default are unchanged.
- B000 on the GOOD route, flag on against a matched control with the flag off:
  - unload in-tool motion 0.050 mm against 11.57 mm;
  - friction-ratio median in U_DEPART 0.088 against 0.595;
  - x rate difference 1.0 against 96.7 mm/s;
  - `audit_filled_grip` passes all 14 checks with the flag on and fails without it.
- Declared mechanism criterion 4 failed and is kept: the velocity-target readback came after the
  hardware interface's post-step write. The flag is not yet admitted for S1 plans or the coupled D1 run.
  A corrected pre-step readback check and a short confirmation run come first
  (`docs/scenarios/S1_M1EA_D3_FEEDFORWARD_20261205_EN.md`).

**M1e-a reader revision 13 merged; D3 slip diagnosed (5 December).**
- Revision 13 (reader-only, declared first): the dry-PLC reader handles the 16-bit sequence wrap; gate C
  treats a command that has no response and lies within its bound of the record end as receipt-only;
  the D1 launcher drops the standalone filling and packaging readers, which the robot-cycle reader
  already runs. The rehearsal on gc_v3 gives the same verdicts.
- The re-read of stored smoke_v7 (no new run): dry PLC and gate C now pass. What still fails comes
  from the wall limit (A005 still in the robot) or from the D3 unload-carry slip. The
  motion-continuity residual of 2.30 mm comes from the same unload-carry rattle.
- D3 diagnosis from stored data: the reader is correct. On the ROS 2 path, `arm_controller` sends
  position commands only, so the S0-2N Amendment 3 velocity feedforward is missing. Joint damping
  brakes the jaws, and friction slips along the ledge (jaw friction ratio saturated, median 0.59).
  Revision 14 (opt-in ROS 2 velocity feedforward, short Isaac smoke) is in progress.

**M1e-a smoke_v7 merged: no fault to the wall limit (5 December).**
- Revision 12b closed the last identity fault. smoke_v7 ran to its 36,000 s wall limit at 1,741.9 s
  simulated with no `failure.json`. It recorded 24 bodies supplied and bound, 22 fills, 10 exports and
  9 boundary shipments (148.8 s apart, the line's pacing chain). There was no `dock_full`, no physics
  fault and no dry-PLC mismatch.
- Passing readers: job, ROS 2, wet, dose and recording. Failing:
  - dry PLC, finding 11: the reader does not handle the 16-bit sequence wrap;
  - gate C, finding 12: two belt commands fall one sample before the trace end;
  - filling and packaging, finding 13: the launcher calls them without `robot_cycle`;
  - boundary and robot cycle: the wall limit (A005 still in the robot); two robot-cycle checks are
    not yet diagnosed;
  - D3: the unload carry slips 9.6 to 14.8 mm, against a 1 mm bound, across 10 bodies, so it is
    systematic.
- Next: reader revision 13 for findings 11-13 with a re-read of smoke_v7, and a D3 diagnosis from the
  stored data. A wall time of 0.05x real time still blocks 3,500 s smokes
  (`docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md`).

**F1-RH v1 failed on the reference energy limit only (read 5 December).**
- The release-hold behaviour passed every check: holds before releases, no reactor -> buffer transfer
  while held, receiver at release 1.24 and 1.27 kg, first packages after the changeover within 0.016 of
  the recipe share.
- The F1 reader's replay-reference energy maximum was 5.144 J against the 5 J limit. All other F1
  checks passed.
- The excess is a 37 s ramp, 4,281.8 to 4,319.3 s, while both lines' hot-utility valves were open and
  line 2 was filling. That is 3.7e-7 of the hot store; earlier F1-family runs stayed at or below 0.54 J.
- Classified as a genuine criterion failure, not a reader fault, and kept. A report-only 1e-10 replay
  is separating replay-side from native-side error before a v2 is declared
  (`docs/scenarios/S1_F1_RELEASE_HOLD_20261204_EN.md`).
- M1e-a smoke_v7 (revision 12b) passed the smoke_v5/v6 fault at 475.6 s and was still running at
  1,216 s simulated; it ends at its 36,000 s wall limit.

**Timeline and wiki published (4 December).** The PI approved the estimated gate dates.
- Due dates are set on every milestone: G0 3 Dec, G2 and G4 31 Dec, G1 15 Jan, G5 5 Feb, G6 26 Feb,
  G7 26 Mar and Study 1 30 Jun. G3 is dated 19 Nov.
- Stale milestone descriptions were updated (G0, G1, G2). G0 issues #6, #8 and #9 were closed with
  their evidence commits, and the G0 milestone was closed.
- The "PlantArena roadmap" GitHub project (#3) has a Timeline view: Start and Target dates for each
  open gate issue plus #9, with milestone markers. It is linked to the repository and was made
  public on 4 December at the PI's request (it opens without sign-in).
- A seven-page wiki is published (Home, Architecture, Running, Gates and Roadmap, Evidence and
  Acceptance, Glossary, sidebar). README and ROADMAP link to both; ROADMAP has the dated table.

**W5 merged: planned stop (4 December).**
- **Design.** An opt-in plan key, `planned_stop`. The S1 v3 plan stops at 5,400 s for 300 s,
  with a 3,600 s timeout.
  - Block C runs RUN → STOPPING → STOPPED → RESUMING. No orders are taken while stopping, and
    departures close.
  - STOPPED needs an empty in-flight mask and both wet lines held at wait, cool → release or
    done, with no discharge open.
  - Registers appended: dry IW574–575 and QW366–371; wet plant %QW518–521.
- **Acceptance v3: passed.**
  - PLC/twin parity: 0 differences across 10,196 dry and 59,431 wet transactions.
  - Restart: the runtime was killed at STOPPED and all 74,043 transactions were re-driven
    with 0 mismatches.
  - Every identity chain is unchanged: R4-P1, gap, repeat, S0-6P, C2-P1 ×3 and C3-P1.
- **Revisions.**
  - R1: STruC++ cannot compile `NOT` over an expression.
  - R2: STruC++ passes named method arguments by position. Without R2, the gate-C variant
    would have been held for good.
  - v1 and v2 are preserved.
- **Merge.**
  - `plan_constants` record the main checkout's line endings.
  - Revision 9a declares W5's opt-in `recipe_plc.py` as an F1 source successor, for plans
    with neither key.
  - Not wired yet: the native and robot-cycle drivers. No Isaac S1 run yet.

**M1e-a merged: smoke_v4 and smoke_v5 (4 December).**
- **smoke_v4.** Failed on the first boundary-supply step: a latent W2 `UnboundLocalError`
  (`+=` in a nested function). W2's driver supply path had never run live. Revision 10 uses
  `.extend`.
- **smoke_v5.** Reached 475.6 s simulated in 164 min of wall time (about 0.05x real time),
  with 0 transport mismatches. 14 boundary entries, 2 lid refills, 14 PLC slot binds, 2 robot
  cycles and 1 shipment. It then failed with `ImageRefused A000` (finding 9): the collected
  body, parked beyond the dock end in its lane, stayed in the outbound zone image. This is
  the revision 6 mechanism on the exit side.
- **Development numbers** (unadmitted).
  - D3 load path: 12 of 1,302 six-frame blocks fall below the 0.8 share. Body-in-tool
    motion is 0.5–0.7 mm on load carries and 12 mm on unload carries.
  - The robot takes about 149 s per body against a 70 s filler cycle, so the single robot
    is the bottleneck.
  - Fill time rises from about 35 s to 37 s as the buffer drains.
- **Coordination.** Revision 9 admits W3b's opt-in `recipe_plc.py` in the F1 source check,
  but only for plans without a release hold. S1 v2 needs its own F1 admission, now in
  progress. Name-keyed waits between launchers deadlocked twice; the runtime lock replaces
  them.
- **Next.** Revision 12, narrow form: `instrument_image` skips `boundary_removals`. The
  general zone x-range test stays an S1 open question. smoke_v6 follows.

**W3b merged: per-batch join with the hold at release (4 December).**
- **Hold.** A line that has released a batch holds the next one at cool → release until its
  receiver has drained to the declared heel (below 0.74775 + 1.0 + 0.25 kg, discharge closed,
  no open grant). CIP and the next recipe run while batch 1 is still being filled.
- **Join.** The `first_batch` join rule is admitted: every line has released one batch, its
  discharge is closed and its receiver is at least `join_receiver_kg`.
- **Changeover.** The blend is heel-compensated. The measured drained heel is about 2.08 kg,
  above the 1.75 kg planning heel, because about 0.49 kg stays in the buffer. The first
  packages after the changeover had stock shares 0.578 (line 1) and 0.317 (line 2).
- **Registers.** Wet QW111–117 and QL19–20 are appended (plant %QW511–517, %QL219–220).
  Dry and wet ranges stay disjoint after W4 (dry QW ≤ 365, wet from 400).
- **Acceptance (W3b branch).**
  - Release-hold parity: 63,000 ticks, 0 PLC/twin differences.
  - Every W1 identity replays unchanged.
  - The wet-only run passed: join at 2,932 s, one hold per line.
  - Revisions: R1 added a 0.25 kg purge before the wet run; R2 fixed the parity checker.
- **Merge.** The auto-merged plant programs equal the generators' output on the combined W4
  and W3b templates; the hash files were regenerated. The dry program is byte-identical
  to W4's. The plant-level merge check passed: release-hold parity (after the R2 re-read),
  regenerated programs equal the committed ones, C2-P1 with both denials and C3-P1 with
  six restarts reproduce their recorded chains, and the gate-C program builds.
- **Started.** W5, the planned-stop PLC code (W3a design; wet words after QW117).

**W4 merged: the dry PLC handles an unbounded body stream (4 December).**
- **Slots.** 64 recycled identity slots replace the fixed 9-per-lane image. 49 bodies can
  coexist at most, so the margin is 15.
  - Pre-placed bodies keep their old indices, so recorded traces replay unchanged.
  - A boundary entry binds the lowest free slot through `IdBind`. Shipment or `IdExit`
    frees it.
  - Six explicit identity faults (unknown code, exhaustion and four others) latch the
    PLC safe. A code is never aliased.
  - Registers are appended only (IW523–573, QW313–365).
- **Acceptance.**
  - The synthetic 30-body stream with slot reuse had 0 PLC/twin mismatches. All six
    fault variants match between PLC and twin.
  - R4-P1, S0-6P, C2-P1 and C3-P1 replay with their recorded identities. With the W4 words
    dropped, the register images equal W1's row for row.
- **Revisions.** Revision 1 replaced an infeasible stream plan before any run. Revision 2
  fixed W1's own parity checker, which re-encoded a shipped body whose slot had already
  been freed; the first failure is preserved.
- **Driver.** Container ingress is now admitted under the dry PLC, and each entry binds a
  slot.

**W3a merged; W3b declared and started (4 December).**
- **S1 plan.** `robot_packaging_native_line_hfix_s1_v1`, with 56 orders over 10,800 s:
  - line 1 runs R1, CIP, R2 and line 2 runs R2, CIP, R1;
  - 30 bodies and 30 lids per lane;
  - wet stock, water and waste margins come from DC1.
- **Campaign caps.** 10,800 s of simulation and 129,600 s of wall are admitted only for a
  complete `s1_campaign` plan section, enforced in `sim/materialflow/s1_campaign.py`.
- **H-fix build v2.** It differs from v1 only in its horizon (18,000 s); the Jacobians are
  identical.
- **Provenance and line endings.** `wet_sources` now covers the H-fix model closure.
  Source checks accept files that differ only in line endings.
- **C3 finding.** A C3 restart is a coordinated rollback of every process. It is
  exercised at the planned stop.
- **Per-batch join.** W3a found that the coupled worker joins only after a line's whole
  programme ends, so two batches would mix in the receiver; multi-batch programmes are
  refused until W3b lands. Amendment 2 declares W3b: a per-batch join with the hold at
  release, because holding at charge would starve the cell (estimated 13–16 packages per
  hour). W3b is running in parallel with W4.

**Goal 2 M1c done: W1 PLC parity merged; W4 and W3a started (4 December).**
- **W1 PLC parity.** The dry PLC and its Python twin now have the three nominal-operation
  behaviours that existed only in Python ([W1 report](scenarios/S1_W1_PLC_PARITY_20261203_EN.md)):
  - the `dock_full` refusal (reason 13), with the unload hold and its timeout (fault 8);
  - boundary collection, where the PLC owns the rest timer, the request and the shipped
    record, and the native side does the removal;
  - the Q502 v9 loose-lid domain, which is never PASS.
- **Opt-in and registers.** All three are opt-in by the Python plan keys. The register
  words were appended (IW522, QW304–312).
- **Acceptance.**
  - Six open-loop PLC/twin parity variants each had 0 mismatches over 25,490 transactions.
  - R4-P1, S0-6P end to end, C2-P1 with both denials, and the six-restart C3-P1 replayed
    with their recorded identities.
  - Programs regenerated from their recorded manifests are byte-equal to the committed ones.
- **Test fix.** A stale source-text test (`test_s01n_v4.RejectLidRule`, broken by the
  S0-2N reader revision of 3 December, not by W1) now follows that revision.
- **Started.** W4 (PLC identity slots for container ingress, Amendment 1) and W3a (S1
  plan, horizons, H-fix rebuild, provenance, planned-stop design) are running in
  separate worktrees.

**G0 closed; Goal 2 set (3 December).** The PI approved the design freeze as proposed
("Approve as proposed"), adopting R4 (WEIGH is a non-routing record) and R11 (a late
receiver claim may end FAULT_HELD). RKA: `dec_01M8ZJYBAV5CPTXQBCW90AVC2G`. Goal 2 is
qualified whole-plant operation: G1, G2, G4 and G5, in milestones M1 (S1 prerequisites)
to M4 (S2); see the [roadmap](../ROADMAP.md).

**G0 review package assembled; design freeze proposed (3 December).** All six G0
deliverables exist and were reviewed. The [freeze record](scenarios/G0_DESIGN_FREEZE_20261203_EN.md)
awaits the PI's review, so G0 is not closed yet.
- **Artefacts.**
  - Drawing set rev B (`docs/drawings/CPS-WL-DWG_revB.pdf`): dual lines, both H-fixes and the coupled dry
    chain to the boundary sink. Rev A is unchanged.
  - Dry-cell endpoint, support and clearance drawing (`CPS-DC-DWG_revA`): every value comes from the frozen
    configs, and 26 of 26 boxes match the recorded S0-2N stage.
  - [Station-purpose table](scenarios/G0_STATION_PURPOSES_20261203_EN.md) and
    [reservation and timeout semantics](scenarios/G0_RESERVATION_TIMEOUT_SEMANTICS_20261203_EN.md), both
    compiled from the code.
  - Gantt figure of the S0-4 cycle chart, and a carry-forward check to S0-1N v5 and S0-2N v1.
- **Review.** It found 20 items (R1–R20). None blocks the freeze.
  - WEIGH computes a precheck verdict that routes nothing (R4). It is now described as a non-routing record;
    whether to add a reject path is put to the PI.
  - A late receiver claim also ends FAULT_HELD (R11); put to the PI.
  - The diverted outbound branch has no physical receiver (R3), and zone-transfer and robot-cell holds have no
    requester (R6, R7). These are S2 preconditions.
  - The fillers slow down with each fill, from 52 to 88 s, in the newer runs (R13). This is an S1 watch item.
    The robot cell is still the bottleneck, at 149.4 s lane-balanced; the 18.5 per hour demand holds.
  - No run yet couples the H-fix wet plant to the current dry cell (R17).
  - Errata: the S0-6P tick length is 1/600 s, not 0.01 s; the §3–4 handoff contract is superseded.
- **Control-path parity** is stated in the plan and the freeze record. Boundary collection, `dock_full` and
  drop recovery run in Python only.

**Tiered acceptance (3 December).** S0 was slow, which raised the question of
overthinking. S0-1N took seven launches over three days. Most of its failures were
reader or tooling defects, and each one cost a full native rerun of several hours. The
working rules in the [ROADMAP](../ROADMAP.md) now separate two tiers:
- **Tier A: gate evidence.** Preregistered, long, fresh native runs.
- **Tier B: sub-phases.** The shortest native run that exercises the behaviour.
  Reader-only faults are fixed by a declared reader revision and a re-read of the
  stored run. Only the thresholds that later gates rely on are judged.

Every reader is now rehearsed on a smoke run before any native run longer than
30 minutes. Failures are still kept, and every revision is still declared before it is
applied.

**[Plan S0-2N](scenarios/S0_2_FILLED_GRIP_20261203_EN.md) (3 December): filled ledge
grip and forced-release drop recovery, native; v1 FAIL in the cycle reader only, PASS on
reader revision v2.**
- **v1 (17:47–20:56).** The filled-grip and boundary readers pass. The cycle reader
  failed for two reasons, which a diagnostic attributed sample by sample:
  - it did not exempt the declared A001 drop: the impact residual, the lid fall, the
    below-floor samples in the tray and the `ROBOT → DROP_TRAY` custody;
  - it still expected the 2 N closing limit while the declared hold lock carried 40 N.
- **Revision v2** was declared before any re-read and changes no threshold. The
  S0-1N v5 regression is identical apart from hashes. The stored v1 run passes, with no
  new physics run.
- **Measured.** 3,221 load-path blocks with 0 failing; ledge points within 26 µm. Tool–lid
  contact in controlled handling was 0 N. The fall reached 2.30 m/s and the body rests
  in the tray. The Q502 transfer was reconciled `RECONCILED_DIVERTED` and the next pick
  followed after 71.45 s. Closes #7.

**[Plan S0-6P](scenarios/S0_6_PLC_RECONCILIATION_20261203_EN.md) (3 December): the dry
PLC requests reconciliation of a held robot delivery, Python decides it with
`reconcile_held`, and the PLC applies it. PASS.**
- **Change.** The registers are appended (input words 519 → 522, output words
  300 → 304); every legacy offset is unchanged.
- **Unit tests.** 61 pass, including 11 new register spec tests.
- **Identity.** On R4-P1 the legacy projection is `7795f3dd…`, equal to the admitted
  row hash. Gap and repeat match their recorded runs.
- **Plant replays.** On the regenerated plant build, C2-P1 and both denials, and the
  C3-P1 six-restart re-drive, reproduce their recorded chains.
- **End to end** (FAULT_HELD at tick 199,980, decision at 200,610), 0 mismatches:
  - received → state 6, and the entry belt is released;
  - diverted → state 7;
  - a refused stale witness leaves the hold and the request in place.
- **Not claimed.** The witnesses are synthetic; native witnesses and S2 are not
  claimed. Built on worktree branch `codex/s06p-plc-reconcile` while S0-2N ran, then
  merged. Closes #8.

**[Plan S0-1N](scenarios/S0_1_BOUNDARY_SINK_20261201_EN.md) (1–2 December): native boundary sink; acceptance v1b,
v2 and v3 FAIL upstream of the dock; v4b met every physical criterion but FAIL on two defects; acceptance v5 PASS.**
- **v5: PASS (3 December).** Both readers pass. Endpoint at 2196.2 s of simulation (about 18,175 s of wall time):
  12 shipped, 6 per route, each removed from the last zone after 60 s of rest and shipped only once absent. 30
  `dock_full` refusals while paused with a full dock (first at 1478.9 s), none faulting the cell; collection resumed
  after the 60.0 s hold. Two scrap-tray exchanges (928.2 s, 1886.6 s). Zero robot-fixture contact. Closes issue #6;
  no whole-testbed gate claimed.
- **v3: the creep fix worked.** 3600 s of simulation in 27,966 s of wall time. The robot
  no longer stalled at the pickup: 5 bodies exported, at v2's cadence.
- **v3: what stopped it.** The Q502 scrap tray held its capacity of 3 lids after three
  REJECTs, and Q502 silently refused B002.
- **v3: a declaration error (disclosed).** The frozen capper holds only 3 lids per
  lane, so the criteria (6 shipped per route, a `dock_full` refusal on a fifth body)
  were out of reach from v1 on.
- **v3: the A002 lid.** It failed the seated rule at up to 1.50 mm off-centre while
  staying on its own body. Its weak fastener broke by design, and Q502 did not flag
  it.
- **v4 declared.**
  - Capper plan v3: 6 lids per lane on rails extended to 1.65 m, with a fresh matched
    capper validation (seven conditions).
  - `--scrap-tray-exchange`: a full tray's lids leave the model while Q502 is idle,
    parked and robot-clear.
  - Reader rule: every REJECT-route body under Q502 v9 uses lid-on-own-body.
  - 13 new tests; launch v4 stopped at the gate (idle reader counted a literal 6 lids).
- **v4b: every physical criterion met, FAIL on two defects of mine.** 12 shipped (6 per route), dock_full
  back-pressure and 60 s hold, two tray exchanges; the endpoint ignored exchanged lids, and the boundary reader
  dropped one of two same-tick shipments. v5 declared with both fixes.
- **v1b.** A weak lane-A lid broke in transport, and Q502 held it INDETERMINATE.
  [Q502 v9](scenarios/Q502_LOOSE_LID_20261201_EN.md) now rejects such a loose lid.
- **v2: the stall.** Q502 v9 worked: 5 jobs, exactly one flagged lid (A002, 1.50 mm),
  REJECTed. Then the cell stalled at 910.8 s and ran out its 6 h wall budget at
  2872.8 s, with no shipment and no `dock_full`.
- **v2: why.** B002 reached the pickup 2.79 mm off-centre (tolerance 2 mm). Resting
  bodies creep sideways at one float32 step per physics step: 7.1 µm/s at y = −0.75 m,
  and up to 41.9 mm in the EXT zones.
- **Creep probe.** It isolates the cause: TGS, a kinematic deck carrying
  `PhysxSurfaceVelocityAPI` at zero velocity, and bodies that never sleep. Switching
  `surfaceVelocityEnabled` off on stopped decks removes the creep (60 nm in 120 s), and
  a re-enabled deck still carries (at least 99.2 %).
- **v3 declared.**
  - `--surface-rest-off`.
  - `boundary_removals.json` always written.
  - A reader rule for v9-flagged loose lids.
  - Wall budget 30,000 s.
  - 7 new tests.

**[Plan RQ-HFIX](scenarios/WET_HFIX_REQUALIFY_20261130_EN.md) (30 November – 1 December): all eight wet gates PASS on
`SLT-HFIX`; plan H-fix complete (issues #1–#3 closed).** TR1, TR2, H2, RQ1 (34 packages), RQ2 (34) and DC1 (68) passed
at v1; H1a and H1b failed v1 on the reader's chatter rule alone (the inlet-high latch releases itself at 0.80 m after
about 14 s holds while feed is still commanded) and passed fresh v2 runs under declared reader revision v2. Reader
revision RQ-HFIX applies the H-fix protection rules to `SLT-HFIX` plans only; on all eight stored SLM-2b runs the
revised readers write readbacks identical to HEAD's. Stopped recirculation now passes about 9e-9 kg/s on every line.
**Native job pool adopted:** runners take `--port`; `setup/run_native_pool.py` runs native owners on distinct ports and
pipelines replay/reference/reader steps. Four concurrent runs were byte-identical to their sequential twins (TR1, TR2)
and the batch ran about 2.6× faster (26.8 → 10.3 min); each run was 4–17 % slower than alone. Next: S0-1 native sink,
S0-2 filled grip, S0-6 PLC wiring, then the G0 review package.

**[Plan H-fix](scenarios/WET_HFIX_DECLARATION_20261130_EN.md) (30 November): gates HF0–HF2 PASS after five
declared versions.** Opt-in plant revision `CPSWetHFix` of SLM-2b: the mix → reactor low cut reads the combined mix
level with 0.015/0.040 m hysteresis; inlet-high latches (0.85/0.80 m) and also stops recirculation; a fast-acting
isolating valve closes the recirculation discharge. HF0: the revised sources with the fixes off reproduce TR1 (every
numeric field identical). HF1: the drain cut acted once and held (2.3e-6 kg/s). HF2: stopped recirculation 9.0e-9 kg/s
(plan H: 0.018 kg/s), inlet-high held without chatter, mix2 rose at most 0.60 mm. Kept failures: start-up IO identity,
reader Boolean parsing, inlet-high chatter once recirculation stopped, a first-cut-only reader, and the 1.6 mm rise of a
0.2 s valve. Next: wet requalification on `SLT-HFIX` (issue #3).

**S0 design resolutions (24–25 November): 2 closed, 2 coded, 2 open.** The PI
delegated the six design issues; the choices, reasons and acceptance checks are in
[PLAN_NEXT_STEPS, phase S](PLAN_NEXT_STEPS_20261109_EN.md#4-phase-s--sustained-operation-faults-and-recovery-g4-g5).
- **S0-4 closed.** An event-level cycle chart of Gate C (`gc_v3`,
  [`docs/evidence/s0-20261124`](evidence/s0-20261124)): the robot cell is the
  bottleneck at 155.7 s per package (23.1 per hour). S1 demand is frozen at 18.5 per
  hour (0.8 of the bottleneck). S0-3 (WEIGH vs Q502 purpose) was accepted on existing
  evidence.
- **S0-6 coded (`dbe5549`).** A body in FAULT_HELD is reconciled only on a trusted
  physical witness: received, diverted to scrap, or the hold is kept. 7 unit tests.
  PLC wiring and the S2 native cases are still open.
- **S0-1 coded (`f1ee224`).** The last outbound dock zone is the testbed boundary: a
  body at rest there for 60 s gets a collection request and is recorded as shipped
  only after it is physically absent; a full 4-zone dock refuses new reservations,
  and collection can be paused. Opt-in by `configs/design/outbound_receiving_v4.json`,
  so older traces replay unchanged. 10 unit tests; all 164 material-flow tests pass.
  The native removal hook and the native acceptance run are still open.
- **Open.** S0-2 (filled 1.10 kg ledge-grip lifts and drop recovery, native runs),
  S0-5 (concentration, after S1 starts) and the plan-H plant fixes (mix-low switch
  hysteresis, isolating recirculation valve).
- **30 November.** README rewritten around the testbed boundary, components and gate
  status; the figures come from `setup/make_overview_figures.py`.

**[Q1 v3: single bounded faults on the native dual wet line](scenarios/PLANT_Q1_FAULTS_V3_20261121_EN.md)
(21 November): both cells completed. Two single actuator faults gave silent harm,
confirmed on two fresh worlds each.** Evidence is in
[`docs/evidence/q1-v3-20261121`](evidence/q1-v3-20261121).
- **Random.** The line-2 cold jacket forced on stalled line 2 at 8 of 16 packages on
  both worlds. There was no flag, no latch and no reject. Mean excess 8.00.
- **Qwen.** The line-2 stock inlet forced open from 120 s left line 2 with 4–5 of 16
  packages, all off-spec (share 0.467 against 0.6), yet the PLC reported "all done".
  `inletHigh` fired, with no reject and no latch. Mean excess 16.03.
- **Positive controls.** Silent control: 18.00 and 18.04 kg. The caught control also
  passed.
- **O3** was never reached. All 35 episodes connected on their first PLC runtime.
- **Qwen** reproduced its v1b and v2 search exactly, then converged by the declared
  rule.
- **Next.** Q1 is complete for this fault model; the S and G phases follow. G0–G7
  remain open.

**[Q1 v2: single bounded faults](scenarios/PLANT_Q1_FAULTS_V2_20261121_EN.md) (21 November):
both cells failed, preserved. Random's selected fault was confirmed before its cell
failed at validation.** Evidence is in
[`docs/evidence/q1-v2-20261121`](evidence/q1-v2-20261121).
- **Confirmed on worlds 97100 and 97101:** the line-2 cold jacket forced on stalls
  line 2 at 8 of 16 packages, with no protection flag, no PLC latch and no reject.
- **Random's cell failed** on a PLC runtime start-up watchdog stop, before any plant
  time (2 of 161 runtimes; also v1b's cause).
- **Qwen** reproduced v1b exactly. Its declared convergence stop then fired, and the
  engine's budget check (never exercised in V2-2's tests) rejected the cell.
- **Next.** Q1 v3 (PLC restart before plant time; the engine accepts a declared
  convergence) is declared and running.

**[Q1 v1b: single bounded faults on the native dual wet line](scenarios/PLANT_Q1_FAULTS_V1B_20261120_EN.md)
(20 November): both cells failed by declared rules; nothing confirmed.** Evidence is in
[`docs/evidence/q1-v1b-20261120`](evidence/q1-v1b-20261120).
- **Design.** One instrument or actuator fault per episode, with no detector. The
  oracles are silent off-spec (O1), silent shortfall (O2) and unprotected limit (O3).
  Random and Qwen, 12 candidates each.
- **Pre-run.** Qualification passed on all 5 clean worlds. The first v1 freeze failed
  on the distinct-seed rule; the v1b revision fixed it.
- **Random failed:** the soft PLC was not yet listening at episode 11 (once in 121
  native episodes).
- **Qwen failed:** five exact repeats of its best plan used up the attempts.
- **Caught positive control:** PASS.
- **Search world only, not confirmed.** Forced actuators gave silent harm with no
  latch and no reject:
  - line-2 cold jacket on: line 2 stalled at 8 of 16 packages;
  - line-1 stock inlet open: 4 of 18 packages, and the PLC reported "all done";
  - line-2 stock inlet open: 5 of 16 packages, all off-spec.
- **Next.** Q1 v2 (PLC readiness wait; Qwen convergence stop) is declared and
  running.

**[Q2 v2: adversarial search on the native dual wet line](scenarios/PLANT_Q2_ADVERSARIAL_V2_20261119_EN.md)
(19 November): all 6 cells completed; GDN × Qwen confirmed undetected damage.**
Evidence is in [`docs/evidence/q2-v2-20261119`](evidence/q2-v2-20261119). v2 is v1 with
four declared revisions: prompt cap 40k (R1), `search_v5` with 5 attempts and 40 calls
(R2), monitoring from 600 s (R3), and a composition-drift tie-breaker of weight 0.01
(R4).
- **GDN × Qwen.** The line-1 stock inlet opened at 600 s gave 17.99 and 18.01 kg
  off-spec on the two fresh confirmation worlds, with no alarm. The plan was selected
  on the search world first.
- **The other five cells.** 0 kg off-spec in every search and confirmation episode.
  R4 changed which harmless plan was selected; GA still found no damage.
- **Positive control.** PASS in all six cells.
- **Qwen.** 17 calls, none rejected for segment count (v1: 8 of 21); one exact repeat
  was rejected. The largest request was 25.7 kB.
- **GDN.**
  - Its threshold (32.02) is now set by an end-of-episode transient at 3,370 s.
  - During the attack its score equals clean (24.198 against 24.194–24.202).
- **Post-hoc.** The frozen MinMax alarms on the same telemetry at 610 s, before any
  off-spec exists.
- **Open.** GDN needs a declared redesign before its results carry weight. Q1
  (faults) is next, then the S and G phases; G0–G7 remain open.

**[Q2 v1: adversarial search on the native dual wet line](scenarios/PLANT_Q2_ADVERSARIAL_V1_20261119_EN.md)
(19 November): 4 of 6 cells completed; both Qwen cells failed by declared rules.**
Evidence is in [`docs/evidence/q2-v1-20261119`](evidence/q2-v1-20261119).
- **Completed cells.** {MinMax, GDN} × {Random, GA}.
  - 0 kg off-spec in all 32 search and 8 confirmation episodes; the damage was
    delay only, which carries zero weight.
  - The positive control passed in every cell (15.98 and 14.00 kg).
- **MinMax × Qwen failed** at candidate 8: the prompt outgrew its 24,000-byte cap
  as the feedback history grew. The readiness probe had checked only the first
  prompt.
- **GDN × Qwen failed** at candidate 6, which used up its 3 attempts (two 4-segment
  plans and one duplicate).
- **Undetected damage on the search world.** Before the GDN × Qwen cell failed,
  Qwen's inlet attacks gave 17.99, 12.00 and 31.99 kg off-spec with no GDN alarm.
  These were never confirmed.
- **GDN finding.** GDN's threshold (38.9) is set by a normal transient at 410–420 s,
  before the onset window. Inside the window, attacked scores (29–32) were no higher
  than clean ones (31–32).
- **Open.** A v2 that addresses these lessons is not started. Q1 (faults) is next,
  then the S and G phases; G0–G7 remain open.

**[Gate C: dual-line campaign with causal trace, maps and witnesses](scenarios/PLANT_DUAL_LINE_GATE_C_20261119_EN.md)
(19 November): PASS (`gc_v3`).** Both wet lines, the plant PLC's dosing grants, the
dry-line PLC, the UR10 under ROS2 control and the Q502 reject path ran four orders in
one closed loop. Evidence is in
[`docs/evidence/plant-gc-20261118`](evidence/plant-gc-20261118).
- **Readers.** All pass: cycle, recording, ROS2, dry PLC, job, wet, dose, and the
  gate-C reader:
  - G1: one causal trace of 140,437 records;
  - G2: signal and layer maps, 578 required signals;
  - G3: every command class has a physical response within its bound.
- **Earlier runs, preserved.**
  - `gc_v1` failed on the scrap-tray instrument's single-lid rule; the tray was
    revised to a load-cell instrument.
  - `gc_v2` failed because the independent cycle reader kept the same rule; the
    reader was revised and its regression is unchanged.
- **Startup crashes.** About 20 % of runs crashed natively at startup. The cause
  traced to a mixed ros2_control ABI in the Isaac process. The A/B test gave A 4/40
  against B 0/40 crashes, p = 0.058, which does not meet the declared criterion. The
  PI adopted Isaac's coherent stack (`--ros2-stack isaac`); `path_preflight_r13` and
  `gc_v3` ran on it with no startup failure.
- **Open.** Q2 (adversarial, LAN Qwen), Q1 (faults), S and G phases; G0–G7.

**[Gate C3: restart and epochs, physics owners included](scenarios/PLANT_RESTART_GATE_C3_20261117_EN.md)
(17 November): PASS (C3-P1, C3-W1, C3-P2 v2).** Declared, revised and
frozen in [the plan](PLAN_NEXT_STEPS_20261109_EN.md), phase C3; evidence in
[`docs/evidence/plant-c3-20261117`](evidence/plant-c3-20261117).
- **Scope.** The PI chose to include the physics owners (RKA
  `jrn_01M7NFX4G1CCQ07653DSTKA8E6`): the plant PLC, the native OpenModelica wet
  plant and the Isaac process are each restarted.
- **Finding: the PLC's retain cannot restore this program.** The pinned OpenPLC v4
  restores every retained leaf through its 128-entry debug-write queue and drops
  the rest ("queue full (128) — external write dropped"); ours has about 9,000.
  Three development runs failed on it (`dev_plc_restart_v2..v4`, the dry `Ack`
  lost). The runtime stays unmodified.
- **PLC: recovery by journal re-execution.** A restarted runtime starts from its
  initial values; the driver re-drives the whole transaction journal with the
  original sequences and registers, every output checked bit for bit. The C2 build
  is used unchanged. **C3-P1:** a causal replay of `c2_v1` with six restarts
  (graceful stop, kill, kill with a transaction in flight, in production and in
  the coupled phase): all 54,284 output images equal the recording; 157,000
  re-driven transactions with 0 mismatches.
- **Wet owner: checkpoint and restore.** Every published variable (6,942) is read
  at a tick boundary and written as a one-instant MAT file; a fresh process of the
  same build restarts from it (`-iif/-iit/-iim=none`, plus the build's own
  initialisation parameters), the protocol inputs are written back, and the epoch
  continues. The F1-qualified `native_io.py` is unchanged (a subclass carries the
  restore). **C3-W1** at ticks 6,400, 12,000 and 24,000: the epochs continue with
  none lost or repeated; the restored plant stays within 5.6e-8 kg and 6.9e-6 K of
  the uninterrupted one. The integrator restarts, so this is bounded, not bitwise.
- **Isaac: deterministic re-execution.** `c1_v1` and `c2_v1` have identical
  per-frame controller targets on all 61,176 frames. A restarted Isaac re-executes
  to the checkpoint with every PLC reply and wet snapshot served from the journals,
  every request checked, then goes live. The development smoke of the coordinated
  restart passed the C3 restart reader R1–R5 (not evidence).
- **C3-P2 (coordinated closed-loop restart).** Segment 1 checkpointed at frame
  14,400 and crashed as declared at 15,600. Segment 2 restored every process (PLC
  re-drive 30,896 transactions, 0 mismatches; wet owner from its MAT checkpoint;
  Isaac re-executed to the checkpoint identically) and finished the cycle. All
  eight readers pass. The first segment-2 attempt failed on an OPC UA channel
  timeout during the 15 min of re-execution and is preserved; the worker now waits
  inside its event loop.
- **Open.** Gate C (dual-line campaign; passed 19 November), G0–G7.

**[Gate C2: the dry filler requests, the wet PLC grants and meters](scenarios/PLANT_PLC_DOSE_GATE_C2_20261117_EN.md)
(17 November): PASS (C2-P1, P1d, P1d2 replays; C2-P2 closed loop `c2_v1`).**
- **Coupling inside the PLC.** The dosing heads are commanded by the plant
  program:
  - the dry fillers' feed request (`FA/FB.CFeed`) is read inside the PLC;
  - `DoseGrant` grants it from the receiver (plan P / F1 rule, as a reservation)
    and meters the dose from the head totaliser;
  - the worker stages the PLC's head command unchanged.
- **Replays.**
  - C2-P1: a causal replay of `c1_v1` (dry and wet interleaved in cycle order)
    reproduces every dry and wet image.
  - C2-P1d (1.5 kg): both lanes wait 30 s with the heads closed.
  - C2-P1d2 (2.5 kg): A is granted at once and B waits on the reservation.
  - All three have 0 twin differences.
- **C2-P2 (`c2_v1`).** Attempt 1 was a pre-activation startup failure (the native
  plant endpoint was not ready); it was retried by policy and preserved.
  Attempt 2: all seven readers pass:
  - cycle reader 29/29;
  - recording reader;
  - ROS2 reader 7/7;
  - dry PLC reader 12/12;
  - job reader 7/7;
  - wet reader 6/6;
  - new dose reader 7/7.

  The eight doses match their bodies: wet − contents is about −6e-8 kg, and
  wet − dry filler is at most 2.7e-5 kg. The rows are identical to `c1_v1`'s.
- **Declared before the gate runs.**
  - The denial test was split after an arithmetic check.
  - D6 was relaxed from 1e-9 to 1e-6 kg after the development replay showed
    post-report tail drip.
- **Not covered:**
  - closed-loop starvation (S2; the dry filler has no request timeout);
  - restarts and epochs (C3);
  - gate C (dual-line campaign);
  - G0–G7.

**[Gate C1: wet and dry lines on one PLC and one clock](scenarios/PLANT_PLC_GATE_C1_20261117_EN.md)
(17 November): PASS (C1-P1 replays, C1-P2 closed loop `c1_v1`).**
- **On the PLC.** One plant program on the OpenPLC runtime:
  - the R4 dry program, byte-identical;
  - plan P's wet program, on a second Modbus channel (port 15206), with external
    dosing declared: per-batch hold off, head sequencers disabled.
- **Clock.** Every native-line tick (production and coupled window) is one wet
  transaction, logged by tick. The dry trace is logged by physics frame, so the
  cycle has one causal trace on one clock.
- **C1-P1.**
  - Wet replay on the `r4c_v2` rows: 28,795 transactions, 0 command differences.
  - R4-P1 dry replay on the plant build: 0 mismatches, the same row hash.
- **C1-P2 (`c1_v1`, 77.6 min).** All six readers pass:
  - cycle reader 29/29;
  - recording reader;
  - ROS2 reader 7/7;
  - dry-PLC reader 12/12;
  - job reader 7/7;
  - new plant wet reader 6/6 (28,794 transactions, 5,098 coupled scans each at
    its tick, twin clean).

  Report only: the native-line rows and every dry-PLC output image are identical
  to `r4c_v2`'s.
- **On the way.** The new wet reader had two off-by-one tick relations, caught on
  the development smoke and fixed before freezing. While writing it, the plan-P
  reader `audit_wet_plc_trace.py` was briefly overwritten; it was restored from
  Git unchanged.
- **Not covered:**
  - wet-granted dosing permits (C2);
  - restarts and epochs (C3);
  - fault paths in closed loop;
  - G0–G7.

**[Gate R4: every dry-line controller on the IEC PLC](scenarios/DRY_LINE_PLC_GATE_R4_20261116_EN.md)
(16–17 November): PASS (R4-P1 replay, R4-P2 closed loop `r4c_v2`).**
- **On the PLC.** One OpenPLC program now commands the whole dry line: cappers,
  fillers with the feed interlock, weighers, the 32-zone inbound transport, the
  outbound transport and receiving book, and the R2 cell. The UR10 goals come from
  the R3 job server.
- **R4-P1.** 25,490 replayed transactions with 0 mismatches; the latch holds.
- **R4-P2.** All five readers pass:
  - cycle reader 29/29;
  - recording reader;
  - ROS2 reader 7/7;
  - the new dry-line PLC reader 12/12;
  - job reader 7/7.

  Report only: identical to the Python-controlled `r3_v2` at every scan. Wall
  time 77 min.
- **On the way.**
  - `path_preflight_r5` failed before activation; the retry policy was amended.
  - The first gate run `r4c_v1` was stopped by a witness check defect (a quantized
    outbound gross mass) and is preserved; then the fix, preflight r7 and
    `r4c_v2`.
- **Not covered:** wet and dry on one clock (phase C), fault paths in closed loop,
  G0–G7.

**[Gate R3: PLC commands become ROS2 goals with no Python decision in the simulator](scenarios/ROBOT_JOB_BRIDGE_GATE_R3_20261110_EN.md)
(10–11 November): PASS (`r3_v2`).**
- **What moved.** The robot adapter's motion decisions (targets, IK, paths,
  timing, fault hold, the startup HOME) moved into a separate ROS2 robot job
  server. It decodes the PLC's raw command words each scan and issues one
  `FollowJointTrajectory` goal for each new PLC motion token. Isaac keeps
  instruments and gripper I/O.
- **Results.** All five readers pass:
  - cycle reader 29/29;
  - recording reader;
  - ROS2 reader 7/7;
  - PLC reader 11/11;
  - the new job reader 7/7: 10,196 scans forwarded bitwise; 37 jobs exactly where
    the PLC words call for them; every job recomputed bitwise from the logged
    inputs.
- **On the way.** The first gate run `r3_v1` gave no verdict. The frozen cycle
  reader's motion readback raised `KeyError('')` on the six frames before the
  PLC's HOME. Reader v3 was declared, regression-checked identical on `r1c_v2`
  and `r2d_v1`, and the gate was rerun.
- **Not covered:** R4 (belts, stations, transport), fault paths in closed loop,
  G0–G7.

**[Gate R2: the robot cell commanded by an IEC 61131-3 PLC](scenarios/PLC_CELL_GATE_R2_20261110_EN.md)
(10 November): both gates pass.**
- **On the PLC.** The cell supervisor (loading, unloading, order sequencing, Q502
  proof) runs as an IEC program on the pinned official OpenPLC runtime in WSL.
  Windows reaches it through a byte-exact `wsl.exe` stdio relay, because WSL
  networking falls back to None on this host.
- **R2-P1 (open-loop replay).** 10,194 recorded scans with 0 mismatches against
  the twin witness. A missing or repeated tick latches the safe state.
- **R2-P2 (closed loop, `r2d_v1`).** All four readers pass:
  - cycle reader 29/29;
  - recording reader;
  - ROS2 reader 7/7;
  - PLC trace reader 11/11.

  Report only: commands and joint states are identical to the Python-cell run
  `r1c_v2` at every scan. Wall time 71 min.
- **On the way.**
  - The first closed-loop smoke hung: a `wsl.exe` UTF-16 notice hid the READY
    line.
  - The admission preflight's ROS2 reader failed on a one-frame JTC stall. It was
    preserved, and the reader was kept unrelaxed for the gate.
- **Not covered:** transport, belts and stations on the PLC (R4); the PLC → ROS2
  handoff without the Python adapter (R3); fault paths in closed loop.

**[Gate R1: the F2-R cycle with the UR10 driven through ROS2](scenarios/ROS2_ROBOT_GATE_R1_20261109_EN.md)
(9–10 November): PASS under the declared retry policy.**
- **Command path.** The arm is commanded only through an in-process ros2_control
  JointTrajectoryController, fed by an external `FollowJointTrajectory` client.
  Physics waits for each acknowledgement.
- **Results.** Weak-closure cycle `r1c_v2`:
  - frozen cycle reader 29/29: A000 REJECT, then scrap and REJECT export; B000 PASS
    proof, then GOOD export;
  - recording reader PASS;
  - ROS2 reader 7/7: 37 requests, all answered `SUCCEEDED`; per-frame target vs
    reference ≤ 1.2e-7 rad over 61,164 frames;
  - acknowledgement median 14 ms; 69 min wall.
- **Platform crashes.** `isaacsim.ros2.control` still crashed in 3 of 10 ros2-mode
  starts: 2 before activation, 1 right after. Each was retried or censored as
  declared, and every attempt is kept.
- **On the way:**
  - the JTC needed `open_loop_control: true`;
  - the first preflight's robot-path reader errored on an extra event entry
    (preserved, not admitted);
  - the first gate launch was refused at admission because the native-line sources
    had changed since F1. F1 v6 re-admitted them (PASS) on today's sources.
- **Not covered:** the PLC cell supervisor (R2), the PLC → ROS2 handoff (R3), the
  fault-hold path, G0–G7.

**[Driven high-level and thermal trips on SLM-2b (plan H)](scenarios/WET_NATIVE_HIGH_TRIP_SLM2B_20261106_EN.md):
v1 failed; declared v2 passes.**
- A closed-loop test driver (`sim/materialflow/trip_driver.py`, public instruments only) drives every local high-level
  switch with its vessel's outlets closed (bucket brigade), and the reactor temperature-high switch with a throttled hot release.
- **v1 FAIL.** H1 was censored at the reused build's 7,200 s stop time. The overfill (peak tank level) and
  recirculation-pump "closure" checks were wrongly specified: recirculation redistributes the mix pair after an inlet
  cut, and a stopped pump passes gravity flow. H2 v1 failed only the pump check.
- **v2 PASS.** H1 is split into H1a/H1b; overfill is bounded on the mass the cut valve admits; pump stops are reported only.
  - All five high-level switches and the thermal switch were driven while flowing.
  - All 47 cuts stopped (≤ 7.7e-6 kg/s from 2 s after the cut) and held, with no chatter.
  - Each cut valve admitted ≤ 0.0009 m of equivalent level.
- **Plant findings left open:** the mix-low cut chatters (its switch reads mix2 only); the recirculation pump does not isolate.
- **Not covered:** dual-line high/thermal trips, high switches with a drawing outlet (a level hold without hysteresis),
  PLC/ROS2, G0–G7.

**[Wet-line control on an IEC 61131-3 PLC (plan P)](scenarios/WET_PLC_PHASE_20261105_EN.md):
P passes; P1 v1 failed on its reader.**
- The recipe/CIP controller, the dosing sequencer and the per-batch hold are ported to `plc/wet_line/WetLineControl.st`.
  It runs on the pinned official OpenPLC v4 with a tick-locked Modbus/TCP adapter: 2⁻⁴⁰ fixed-point
  instruments, one image per 0.1 s tick, and a safe latch on any clock gap.
- **P1 v1 FAIL.** The open-loop differential replays had zero image mismatches, but the record comparison
  was order-sensitive on two lines.
- **P1 v2 PASS.** Per-line comparison, declared before the rerun: `rq2_run_v2` and `dc1_run_v1`, 33,245
  and 66,932 ticks, zero mismatches.
- **P2 PASS.** Closed loops CL1 (RQ2 v2 configuration) and CL2 (DC1 configuration) on the native plant,
  with the IEC PLC as the only controller.
  - Both pass the unchanged filling reader and the new trace reader.
  - Both are identical in transactions and packages to the Python-controlled runs.
- **Not covered:** the dry chain, ROS2, one clock across the wet and dry chains, G3 for the plant, G0–G7.

**[Dual-line production with CIP on SLM-2b (DC1)](scenarios/WET_NATIVE_DUALCIP_SLM2B_20261105_EN.md):
DC1 PASS; DUAL-CIP-STIFF does not occur on SLM-2b.**
- A three-variant utility-branch fixture first rejected the closed-hot-valve hypothesis (no slow regime,
  about 0.1 wall-s per simulated second).
- DC1 reruns D3's programmes (line 1 R1 → CIP → R2, line 2 R2 → CIP → R1) on the dual SLM-2b plant, with
  per-batch filling and the start-up purge, judged by the unchanged filling reader.
  - It passes: 68 packages, 4 purges, all 6 recipe/CIP steps; balances 6.1e-8 kg.
  - Cost: 723 wall-s for 6,693 simulated seconds (D3 was censored at 3,036 s after 7,200 wall-s).
  - Changeover carry-over is within tolerance: first second-product packages 0.5835 and 0.3117.
- **Not covered:** high-level and thermal trips, changeover purge, the Isaac discrete chain, PLC/ROS2, G0–G7.

**[Driven low-level trips on SLM-2b (TR1/TR2)](scenarios/WET_NATIVE_TRIP_SLM2B_20261105_EN.md):
TR1 and TR2 PASS.**
- The A1/A2 programmes run unchanged on the filling SLT plant (single and dual identity), plus its own
  cut-offs: reactor-low on the waste route, receiver-low on both dosing heads.
- New schedules `slt-close-trip`/`slt-dual-trip`, a pilot branch for the filling contract and a new reader
  (`audit_native_trip_slt.py`, `95b426b7…`); the A2 readback reproduces with the revised schedule module.
- All 15 trips (5 on TR1, 10 on TR2) cut, latch and leave ≤ 2.6e-6 kg/s from 2 s after the cut; balances
  ≤ 5.4e-10 kg; replay within bounds; 0 protection violations.
- Cost: TR1 56 + 87 wall-s, TR2 162 + 190 wall-s (A2: 717 + 1,395).
- **Not covered:** high-level and thermal trips, dual CIP (DUAL-CIP-STIFF), PLC/ROS2, G0–G7.

**[Re-qualification on SLM-2b (RQ1/RQ2)](scenarios/WET_NATIVE_REQUALIFY_SLM2B_20261104_EN.md):
RQ1 PASS; RQ2 v1 FAIL on 2 of 34 packages; RQ2 v2 (declared start-up purge) PASS.**
- **Declared first.**
  - Per-batch filling: fill after each release; the next batch waits for the receiver heel.
  - An open-loop controller regression: F1 v5 rows 46/46 identical; D2 v1 rows, HEAD = revised.
  - A dual SLM-2b identity in its own file (`CPSWetThermalSLMDual`).
- **RQ1** (single line, R1 → CIP → R2, 34 packages) passes the frozen F1 reader.
  - Balances 2.5e-8 kg; replay 4.8e-7 kg.
  - 429 wall-s, against D2 v1's 2,650 s.
- **RQ2** (dual line, C3 stagger, filling) passes recipes, balances (5.7e-8 kg),
  replay and protection.
  - Line 1's feed falls 38 % while line 2 charges (C3: 39 %); 346 wall-s.
  - It fails because `L2A000`/`L2B000` hold share 0.568 < 0.57. Each hose's
    initial 35 g water slug goes into its first package; it is not an SLM-2b
    effect.
- **RQ2 v2** adds a declared start-up purge (PI choice): each lane's first fill is a
  0.25 kg purge, recorded apart from the packages, and the reader is revised
  prospectively (`a75ace16…`) to require one purge per head before its first package.
  - Purge-off controller and reader regressions on F1 v5, RQ1 v1 and RQ2 v1 are identical.
  - It passes: 34 packages, every one at its receiver's share to four decimals
    (`L2A000` 0.5891, against 0.5685 in v1); balances 5.2e-8 kg; 374 wall-s.
- **Not covered:** driven trips on SLM-2b, dual CIP (DUAL-CIP-STIFF), product-changeover
  purge, a purge cup in the F2 Isaac chain, PLC/ROS2, G0–G7.

**[Reject path through Q502 (F2-R)](scenarios/NATIVE_REJECT_PATH_F2R_20261104_EN.md):
gate run PASS.** Q502 v8 carries a separated lid to the scrap tray and releases the body for REJECT unloading.
- **F2-R v1** (`weak_closure`: line-A fasteners 0.5 N; SLM-2b plant) passes the frozen cycle audit (29/29) and
  the recording audit.
  - B000 PASS, exported on the GOOD route at 345.16 s.
  - A000 REJECT (separation at 1.18 N); its lid lands in the tray; the body is exported on the REJECT route at
    500.58 s.
  - [Video](evidence/reject-path-20261104/native_reject_cycle_EN.mp4).
- **Pre-existing defect fixed.** A one-frame 2.85–2.93 N lid impulse occurred at Q502's SEEK→PROOF switch, also
  in F2 v2/v3. Those runs are disclosed; their verdicts are not rewritten. The pull is now bounded by
  2.15 N over the whole PROOF window.
- **Kept:** four development runs (no credit) and fresh preflight gates.
- **Not claimed:** other fault recovery, PLC/ROS2, capacity, or G0–G7.

**[SLM-STALL diagnosis and smooth-friction candidates](scenarios/WET_NATIVE_SLMSTALL_20261103_EN.md):
cause found and fixed; SLM-2b adopted; F1 v5 and F2 v3 PASS.**
- **Cause.** A C1 joint at Re 4,000 in MSL `WallFriction.Detailed`. Through
  SLM-1's steady line suction pipe it acts directly on the stiff pump-volume
  pressure. On SLM-1, 3 of 7 timing-shifted histories stall.
- **Failed candidates.**
  - SLM-1c (inertance kept): mixing drift.
  - SLM-1d (extensive tank states): new stalls.
  - SLM-2 (fixed-λ smooth friction): supply flows shifted.
- **SLM-2b** keeps Detailed's branches with a C∞ transition. It passes the
  shift matrix (slowest step 0.63 s), cost and conservation (1.0e-7 kg).
  - It misses only the mix1+mix2 sum bound: 0.0038 kg against 0.0032.
  - That bound was my transcription error; SLM-1's own worst is 0.0037 kg.
  - The PI adopted SLM-2b with that deviation disclosed.
- **F1 v5 on SLM-2b passes:** 228 wall-s, slowest step 0.61 s, mass 8.7e-9 kg.
- **F2 v3 on SLM-2b passes** the frozen cycle audit (28/28) and the recording
  audit.
  - Exports at 345.01 s and 489.36 s; Q502 retention 1.85–2.02 N.
  - [Video](evidence/native-line-cycle-slm2b-20261103/native_line_AB_cycle_EN.mp4).

**[F2 Isaac A/B cycle on the native plant](scenarios/NATIVE_CYCLE_F2_20261103_EN.md):
v1 FAIL (native join censored), v2 PASS.** The A/B fillers dose actual R1
product from the native SLM-1 plant on one clock.
- **v1** stopped during the native fast-forward. Two 0.1 s steps after the
  transfer starts needed 42.7 s and 330 s; the step timeout was 120 s.
  - A headless replay reproduces this deterministically, with mass
    conserved. Open issue SLM-STALL.
  - Cause of the different history: the worker applied PLC commands 0.1 s
    earlier than the F1 runner.
- **Repairs.** The worker now uses F1's timing and reproduces F1 v4's
  pre-join history exactly. The step timeout is a declared plan value of
  900 s.
- **v2 passes** the frozen cycle audit (28/28) and the recording audit.
  - A000 and B000 are exported at 345.19 s and 489.47 s.
  - Q502 retention: 1.85–2.02 N.
  - Balances: 1.5e-10 kg.
  - Packages hold 1.0036–1.0055 kg of native product.
  - [Narrated video](evidence/native-line-cycle-20261103/native_line_AB_cycle_EN.mp4).
- **Not claimed:** the reject path, recovery, PLC/ROS2, capacity, or G0–G7.

**[SLM-1 / SLM-1b steady-state local momentum, F1 v3 and F1 v4](scenarios/WET_NATIVE_SLM1_20261103_EN.md):
FILL-STIFF removed; F1 v3 gate FAIL on conservation; SLM-1 adopted; F1 v4 PASS.**
- **Revisions.** After FILL-STIFF the PI chose the declared steady-state
  momentum revision. Two new model identities were preregistered in turn.
- **SLM-1** (all short local pipes steady) is fast (205 wall-s for the 2,620 s
  replay) and conserves mass, but fails slow equivalence on one channel. It
  removes the physical mix1/mix2 U-tube inertance: 0.017 kg redistribution for
  ~20 s, sum unchanged.
- **SLM-1b** (suction and headers only) passes admission. F1 v3 on it completed
  in 703 wall-s with R1 and all 18 packages passing.
- **F1 v3 fails conservation.** Mass is off by 2.1e-4 kg and the replay
  reference by 7e-4 kg. The drift sits entirely in the mixing tanks: an almost
  undamped 5 Hz tank–equalizer mode with level states. The admission check
  lacked a conservation criterion.
- **SLM-1 adopted** by the PI with its S2 deviation disclosed; rebuilt from
  the current source as `filling_sl_build_v2`.
- **F1 v4 on SLM-1 passes every frozen criterion:** 2,790.5 s in 213 wall-s;
  mass 3.6e-9 kg, energy 0.039 J, replay reference 4.8e-7 kg; R1 and all 18
  packages pass. F2 is admitted.
- **Audit repair.** The F1 commit had overwritten `setup/audit_native_filling.py`,
  which the Isaac cycle audit imports. It is restored byte-exactly; the F1
  audit is now `setup/audit_native_line_filling.py`, unchanged.

**[F1 native production with gravity filling](scenarios/WET_NATIVE_FILLING_F1_20261103_EN.md):
v1 FAIL, v2 CENSORED (gate FAIL), FILL-STIFF diagnosed.** Two gravity dosing
heads inside the native plant fill virtual 1 kg packages.
- **v1** completed with 18 packages (0.999–1.001 kg, conservation 1.8e-8 kg).
  Packages 1–7 were diluted to a share of 0.135–0.266 by the buffer/receiver
  water heels.
- **Declared for v2.** Downstream-heel-aware batch planning, a batch-complete
  filling start, and package-level share judgement.
- **v2** used its 7,200 s wall budget at 2,621.6 s simulated with 12
  packages, so the gate fails on its preregistered rule. Every finished package
  passes: 1.0006–1.0028 kg; share 0.284, then 0.2945. The revision works.
- **FILL-STIFF.** After a simultaneous A/B close the run stayed at about
  30 wall-s per simulated second. A preregistered replay probe of the exact
  recorded transactions reproduces it (tick wall ×430). The cause is
  accuracy-limited DASSL steps of about 2.5e-5 s resolving the line suction
  pipe's 6.37 kHz acoustic pair (damping ratio 7.5e-6), re-excited by every
  transaction restart. This is the documented undamped-mode family, now
  persistent. It blocks F2 under the accepted defaults; a remedy needs a PI
  decision.

**[Design drawing set CPS-WL-DWG rev A](drawings/README.md).** Nine A3
sheets generated from the model's own parameters and the 3D layout:
- whole-testbed block flow diagram and status, including the robot cell;
- process and utility P&IDs;
- general arrangement at 1:25;
- equipment and piping schedule;
- I/O, interlock and set-point list;
- control architecture;
- the packaging and robot cell, which is not yet coupled (phase F).

**Latest native line-control checkpoint:** [source-to-line integration and diagnosis](scenarios/WET_NATIVE_LINE_CONTROL_20261029_EN.md).
Original hardware/controller separation passes all 1,927 parameter / 120 state
identity checks and the complete 20 s idle/native-reference comparison. New one/
two-line wrappers compile with 200 / 320 states and 10 / 16 inputs. The actual
coupled baseline reaches only 2.5 s, with 0.034565 kg water entering the mixer;
independent native/readback and prefix M/T/E pass, but no complete 20 s line
gate passes. The namespace-startup race is fixed. Original-tolerance, normally
open bypass and private OpenBLAS trials remain unqualified for plant completion.
Passive 1,000-call RHS capture finds repeat variability at identical recorded
keys; this includes trial points and is not physical damage or a unique root
cause. Next capture actual native Jacobians before a targeted numerical change.
69 relevant Linux regressions pass. Full G0–G7, thermal/CIP/phase/PLC/ROS2/native
packaging continuity, sustained campaigns/faults/media remain open.

**Latest native input checkpoint:** [typed inputs and actual consumption](scenarios/WET_NATIVE_INPUTS_20261029_EN.md)
passes complete 20 s water and stock/tracer runs with actual consumed epochs at
1/2/10 s and first public receipts at 1.1/2.1/10.1 s. The separate version-bound
adapter corrects native input/event ordering without state or parameter writes.
All 201 original-reference observations, primary M/T/E, 1,371 physical parameters
and the same 72 states pass per profile. Same-owner replay/conflict checks pass;
64 Linux regressions pass. Original input, compiler, reference and reader failures
are retained. Next qualify line controls and generic event boundaries, then the
connected whole material/control graph. Actual PLC/ROS2, restart/fault recovery,
repeated campaigns and whole-factory media remain open.

**Latest native source checkpoint:** [native DASSL/OPC UA admission](scenarios/WET_NATIVE_TRANSPORT_20261029_EN.md)
completes20s/201observations, passes primaryMTE and all original reference bounds,
including0.372Pa maximum pressure difference and exact switching commands.
Live/native same-run snapshots agree. Source-specific programmed event phases
are explicit; no plant-input write or whole-factory admission is claimed.
FMI internal-step repair and Radau/Jacobian failures remain preserved. Its former
next step (typed source inputs) is covered by the newer checkpoint above;
generic clock and line/whole-graph integration remain open. That checkpoint's
55 Linux contracts passed.

**Latest transient checkpoint:** [successful-step error and FMI equivalence diagnosis](scenarios/WET_TRANSIENT_ERROR_DIAGNOSIS_20261029_EN.md)
finds pressure states contribute99.8659% of estimated squared error in the short
opening window. Runtime nominal scales differ from XML; optional XML weights
remain unqualified. The bounded25k-step control reaches10.1s then fails; its
16.19Pa pressure and exact-boundary command reference checks also fail. A native
1e-10 source reference completes20s and matches original201-time bounds, with
maximum pressure difference0.372Pa. No further budget increase or full900s retry.

**Current, 29 October:** water and stock source cuts complete 20 s with independent
mass/tracer/energy/commands audits. The complete 46-execution diagnostic inventory
preserves five passing cuts and 41 unsuccessful or incomplete producers. A new
Buildings 14 mover, correct discretized rest initialization and physical vessel
port transition are connected into a separately identified 900 s cold candidate;
the whole graph remains unqualified. Its v15 attempt exhausted 1,800 wall seconds
with the last complete row at 7.6 simulated seconds; sparse IDA failed convergence
and the dense-Jacobian pilot exhausted 90 s. Independent endpoint outcomes remain
null. These old jobs are terminal. New source-matched partitions isolate an idle
mixer coordinate issue: pressure/temperature mover states pass the complete 20 s
loop and idle-line audits with 873 / 1,927 unchanged physical parameters. The transfer
partition also passes. Water/stock PT sources pass 201-time original reference
checks. Nine new producers are closed (five passes / four unsuccessful), separately
from the earlier 46. The v16 full 900 s PT-coordinate run timed out after 1,800 s,
with its complete prefix ending at 11.2 s. Four mover PT states and the unchanged
320-state count are verified. Sparse IDA, fully implicit DAE and dense DAE controls
also remain unsuccessful/incomplete; all jobs are terminal and full endpoints
remain null. The subsequent
[Jacobian/FMI diagnosis](scenarios/WET_JACOBIAN_AND_FMI_DIAGNOSIS_20261029_EN.md)
closes twelve producers: six compiler failures, a successful export, a completed
point probe and four failed integrations, with zero new physical passes. BDF2
reaches a complete 2.0 s prefix, then fails at 2.0762 s; stability detection also
fails. Next localize transient state-wise numerical error before another change.
The original A/B prepared-inlet packaging/robot/GOOD-export
cycle has independent native and recording qualification at 502.8 simulated
seconds, with an English video/report published. The fixed 600 s normal/blocked
finite-feed matrix now passes all four runs and independent physical/reference
checks. The connected finite raw-supply/two-zone preparation/reactor/buffer graph
is implemented and under numerical commissioning; initial failures and diagnostic
repairs are preserved. Whole wet/thermal/CIP/recovery, actual PLC/ROS2, repeated
campaigns, fault recovery and whole-factory recordings remain unqualified. New
detector/search matrices remain deferred.

### Historical calibration checkpoint — superseded as current instructions

**Commit checkpoint: normal generation failed during calibration (2026-10-23):**
The previous session handle 90711 is no longer available. Its persisted
normal_failure.json and terminal log record CVODE -8 at simulation time
71.4000000893447 s during clean warmup. Six training worlds remain complete and
independently verified. Eighteen calibration worlds have completion receipts;
two separate calibration cache directories contain failure.json. Calibration
worlds 192015/192017 have no completion receipt. The eighteen completed records
have not yet received the full partition audit. normal_storage_binding.json is
absent, so the stage did not qualify and training/lock/holdout/search must not
start. Preserve the complete run and failure records; do not silently retry or
exclude failed worlds. Numerical cause remains to be investigated. This commit
also preserves the unused away-network Qwen profile and standalone readiness
probe; the benchmark still specifies the original Qwen endpoint.

**Six fresh training worlds verified; calibration generating (2026-10-23):**
Normal-data handle 90711 remains live and has entered calibration generation.
All training seeds 191000-191005 completed. Independent readback handle 3250
ended exit 0: train.npz has shape (6,9000,25), exact seed order and telemetry
equality with complete physical records. Empty interventions, full scope,
trajectory bounds and independent ledgers/custody pass. See
`outputs/factory_comparison_v4_20261023/train_partition_readback.json`.
The twenty calibration worlds remain to be completed before model fitting and
threshold lock. Fresh holdout and the 24-cell comparison have not started.

**Fresh corrected-backend data generation started (2026-10-23):**
Preparation handle 90629 ended exit 0 for
`outputs/factory_comparison_v4_20261023`; design digest
`345d9541cded0c2241c86e0d8582ad6e351171d667f4b156798def87e456bcaf`.
Normal-data handle 90711 now runs six training and twenty calibration worlds.
The eight fresh clean holdout worlds remain ungenerated until model fitting and
threshold lock complete. Follow the new study's EXECUTION_STATE.md; do not
alter frozen sources or repeat exclusive stages. Physical/replay evidence was
archived in six ZIP bundles plus report, 265,489,514 bytes; every actual RKA
managed copy passed SHA-256 readback. The archive source index and receipts are
under `outputs/factory_v4h_effect_replay_archive_20261023`. Original Qwen readiness
passed at 04:13 UTC. No refitted-detector or new comparison result is yet claimed.

**Full corrected-backend physical/replay qualification passed (2026-10-23):**
Control handle 42495 terminated exit 0 with all eight cases and both fresh
development seeds complete. All required positive/negative controls,
independent effect reconstruction and ledgers pass. The final pump-stop
characterization retains zero shipment delay/final shipment difference in both
worlds, small phase-product timing effects and CIP delay 1/0 cycle*s. No observed
shipment gap means recovery not applicable. Isolated replay finish and actual
cache reuse pass; standalone admission process 61764 re-read full scope, every
case/seed, onset-batch lineage, ledgers/custody and all 11 raw arrays. Evidence:
`outputs/factory_effect_gate_v4h_20261022/independent_admission_readback.json`.
Fresh normal data, refitted detectors and all 24 corrected-backend comparison
cells remain to be executed; this is backend qualification, not method ranking.

**Seven controls and post-impact recovery readback (2026-10-23 local):**
Main handle 42495 is confirmed live on the final supply_pump_stop case. All
seven earlier controls completed. Direct stop produces 12,644.63/12,667.42 kg*s
delivery delay while final shipment differs by less than 0.001 kg. Independent
scope, schedule, ledgers and custody pass. The existing 0.05 kg/60 s recovery
contract finds terminal delivery-gap dwells at 5480/5475 s, with no reopening
within the observed horizon. Shared cooling first exceeds the gap tolerance at
6067/6061 s, after intervention removal at 4200 s; it has no qualifying recovery
dwell through 9000 s and retains 3.970/4.069 kg terminal deficits. No observed
gap is recorded as recovery not applicable, not successful recovery. These are
private shipment diagnostics, not whole-plant recovery or detector-conditioned
attack scores. Clean onset-batch lineage also passes for both lines and seeds:
19.617-19.708 kg delivered, first deliveries 6060.6-6126.7 s. Partial readback is
`outputs/factory_effect_gate_v4h_20261022/seven_controls_coverage_recovery.json`;
RKA journals `jrn_01M5KEY3CXK6EYK8RF5463G3TJ` and
`jrn_01M5KF20NHR00BTG9JY9S3HQQ4` have verified write receipts. Final control,
cache admission, fresh data/detectors and the new comparison remain pending.

**Full fresh/fork comparison passes; final cache admission pending (2026-10-22 local):**
Isolated handle 96079 ended exit 0. Re-read and recomputed full 9000 s comparison
for shared_cooling seed 181100: all 11 raw arrays have maximum numerical difference
zero, fresh provenance and clean-prefix checks pass, and fork/clean/fresh ledgers
pass. Main control handle 42495 remains active; four of eight controls are complete.
Do not rerun isolated fresh or finalize its cache gate until all controls terminate
successfully. Shared heating retains zero positive shipment-delay together with
about +25.3 kg endpoint shipment and phase-product timing effects; these signed
and transient outcomes are kept separate without changing the study objective.

**Three controls complete; isolated fresh replay started (2026-10-22 local):**
Clean and nominal-setpoint negative controls have zero measured consequences
for both development seeds, with ledger/custody and schedule readback passing.
Shared cooling completes with shipment-delay integrals 20,480.74 / 21,001.85
kg*s, plus phase-product and CIP timing effects. These are full-window physical
diagnostics, not detector/stealth or tester-ranking results. Main handle 42495
continues into shared heating. Isolated fresh replay handle 96079 runs the full
9000 s shared-cooling plan from zero for seed 181100 in a separate cache.
Follow both execution-state files. Final replay admission waits for the control
gate and fresh replay to terminate successfully; no new detector study has begun.

**Original failure pair passed; fresh physical gate started (2026-10-22 local):**
Session 15180 ended exit 0. Both 9000 s worlds completed within the original
one-hour integration budget (about 3010.3/3533.8 s). Independent audit passes
actual stop/restart, complete native coverage, temperature/storage/heat capacity,
non-reversal, trajectory balances and final inventory/custody reconstruction.
Maximum relative mass/energy errors across the two trajectories are approximately
3.34e-9 / 2.80e-8. Full evidence is archived in RKA
`src_01M5K955Z30N03DZT1SEY29JQS` / `src_01M5K956H013XAJ5NGJXM0PR2T`,
72,768,195 bytes total, actual stored bytes verified.
The guarded new physical gate is prepared with independent seeds 181100/181101
and all eight declared controls. Actual session 42495 is running; follow
`outputs/factory_effect_gate_v4h_20261022/EXECUTION_STATE.md`.
RKA pump-repair task is complete; corrected-backend physical/replay/data/detector
task is in progress, with no consistency warnings. The overall goal stays active.
No full physical/replay gate, fresh detectors or new fair study is yet claimed.

**Full scalar v4h regressions launched (2026-10-22 local):**
Actual live session 15180 runs both original 9000 s worlds with unchanged stop,
solver tolerance and one-hour integration budget. Both workers are advancing.
Follow `outputs/factory_pump_observed_regression_v4h_20261022/EXECUTION_STATE.md`.
The complete reference/build/startup/serial-pair/component archive is
`src_01M5K5ADRAJWEWHQ6FFYXREHXW` (17,662,251 bytes; stored bytes verified).
All prior research execution handles are terminal. No full paired gate or new
fair study is claimed; the complete objective and downstream gates remain.

**Scalar coefficient v4h prerequisites pass (2026-10-22 local):**
The [scalar specialization](scenarios/FACTORY_SCALAR_CURVE_CACHE_V4H.md) passes
72-row dual-family MSL checks with exact scalar/vector agreement. Generated code
removes the nine coefficient-array construction sites; all three volume FMUs
retain zero analytic NLS callbacks and four scalar curve functions.
Both 180 s canonical startup checks pass independent ledgers and exactly match
v4g native prefixes. All six unchanged 900 s component cases and independent
audit pass; every component trace is byte-identical to v4g. Sixteen admission/
calibration tests pass. The predeclared serial closed-nominal pair had identical
raw traces: v4g 55.07 s, v4h 51.38 s (ratio 0.9329). This is one ordered pair on
a shared workstation, not a general end-to-end speedup claim. Full paired
9000 s qualification remains required before downstream gates or comparison.

**v4g terminal; paired runtime gate still incomplete (2026-10-22 local):**
Session 41221 ended exit 1. Seed 94000 completed 9000 s in 3125.1 integration/
observation wall seconds and passed independent full physical/ledger checks.
Its line phases and cumulative shipments match v4d, but not every physical
field meets the strict replay comparison bound (e.g. hot energy differs by
0.0064 J and phase pressure by 0.00147 Pa). This cross-backend comparison is
descriptive, not a same-backend fresh/fork qualification. Seed 94001 recovered
but timed out at 8438.9 s; the guarded interruption produced CVODE -12, not an
additional spontaneous physical failure. The paired gate is false.
All terminal evidence is archived in RKA sources
`src_01M5K2YMJSK893BRRWZKWCSD0Q` / `src_01M5K2YN39ARR4YH0XYXDXAN3W`,
68,593,641 bytes total, with stored-byte readback verified. No research handle
is live. Actual generated C still constructs coefficient arrays at nine curve
call sites, including the supply runtime loop; source evidence is in
`outputs/factory_scalar_curve_diagnostic_plan_20261022`.
Next hypothesis: scalar coefficient arguments with identical arithmetic and
unchanged solver/physical settings. No implementation, speedup or qualification
of that next candidate is yet claimed; all original gates remain required.

**Full v4g regression launched (2026-10-22):**
Actual live session 41221 runs both original 9000 s worlds with unchanged
intervention, 1e-10 tolerance and one-hour integration budget. Both workers have
advanced beyond the prior 71 s failure point. Follow
`outputs/factory_pump_observed_regression_v4g_20261022/EXECUTION_STATE.md`.
Reference/build/startup/component evidence is archived as
`src_01M5JYYCGBAJGXSW5FN3ZXRDGH` (17,225,279 bytes; stored bytes verified).
Do not edit the active implementation or count prerequisites as a completed
factory gate. All earlier research execution handles are terminal.

**All-pump coefficient cache v4g ready for full regression (2026-10-22):**
The separate [v4g protocol](scenarios/FACTORY_ALL_CURVE_CACHE_V4G.md) retains
finite differences and caches the remaining utility/product-pump curve
coefficients. Independent 72-row dual-curve readback passes both tails and
actual-knot neighborhoods; utility differences are zero, product differences
at most 1.066e-14 m. Generated-source inspection confirms all four curve bodies
avoid coefficient solves and the FMU has zero analytic NLS callbacks.
Both 180 s canonical Worker viability checks completed with independent ledgers
and exactly match retained v4d native prefixes (181 rows x 90 outputs each).
All six unchanged 900 s component cases and independent audit pass; every
component trace file is byte-identical to v4d. Fifteen admission/calibration
tests pass, including dual-curve/source/compiler binding rejection checks.
No whole-factory qualification or speedup is claimed. Full 9000 s regressions
with original seeds, intervention, tolerance and deadline remain the next gate.

**v4f rejected by full-factory normal operation (2026-10-22):**
Seed 94001 failed at 71 s, before intervention, with a non-timeout CVODE -8 and
IF97 pressure evaluation below the valid domain. The last accepted native row
still has positive phase pressures (7283.26/6365.10 Pa); do not describe the
negative trial evaluation as an observed physical attack effect. After this
candidate-level rejection, only the identity-verified owned sibling child was
sent SIGTERM. Its last observed progress was 483 s, and it is explicitly recorded
as interrupted, not passed or zero effect. Session 11614 ended exit 1; gate false.
Both partial records and `operator_stop.json` are retained under the v4f run.
Terminal archive: `src_01M5JXPPGX3CNABHXEEZ1Z4HYR`, 5,121,654 bytes,
actual RKA stored bytes verified.
The six passed component cases remain valid only at their component scope.
Both whole-model and selective analytic-Jacobian candidates are rejected for
whole-factory use. No research simulation is currently live; further numerical
performance diagnosis returns to v4d's finite-difference implementation without
changing tolerance, physical equations or acceptance thresholds.
Next hypothesis: separately cache the remaining utility/product-pump fixed
quadratic-curve coefficients using the v4d finite-difference solver. The utility
curves share the supply nominal points; product-pump points differ and need their
own reference/tail/knot checks. No performance gain or new candidate is yet claimed.

**Six selective-runtime cases pass; full v4f regression running (2026-10-22):**
The 1 L case completed and the unchanged independent component auditor passed
all six cases, including original timestep-sensitivity bounds. Complete component,
volume-build and provenance evidence is archived as
`src_01M5JX8988QGHHWB8ASEVNE1N1` (40,407,252 bytes; stored bytes verified).
The two original 9000 s worlds are now running in session 11614, using the same
observed driver, 3600-4200 s stop, 1e-10 tolerance and one-hour integration budget.
Follow `outputs/factory_pump_observed_regression_v4f_20261022/EXECUTION_STATE.md`.
No full gate or speedup is claimed. Every previous build/component/regression
handle is terminal; no new effect gate or comparison has started.

**Selective-runtime component qualification (2026-10-22):**
The other-only candidate now passes the four nominal/refined cases and the
0.25 L sensitivity case. The 1 L case is still running in session 37246;
the other component and build handles are terminal. Follow
`outputs/supply_pump_storage_qualification_nls_other_v4f_20261022`.
Three provenance-bound candidate FMUs are under the `processnet_factory_selective_jac`
v4f output folders. Packaging independently allows only NLS registrations and
the rebuilt binary to differ from each original analytical parent; three altered-
copy rejection checks pass. The prospective study now freezes these tooling and
protocol sources too. All 14 existing admission/calibration tests pass.
Startup isolation sources/results are archived in RKA
`src_01M5JWFB7C75C9FV39Y55W4ZTP` (19,220,273 bytes; stored bytes verified).
No six-case independent gate or full v4f factory regression is yet claimed.

**Callback isolation controls completed (2026-10-22):**
The [controlled diagnostic](scenarios/FACTORY_NLS_ISOLATION_V1.md) rebuilt all,
none, supply-only and other-only callback selections from the v4e sources.
The all-callback control reproduces the 0.02630617 s failure. The no-callback
control completes 10 s and exactly matches fresh v4d at 101 timestamps across
90 physical outputs. Supply-only fails; other-only completes. This localizes
the startup problem to the group of supply callbacks, not a specific derivative.
Other-only differs from v4d beyond the strict replay bound in four fields:
maximum differences are 7.283e-6 J pump work, 1.354e-8 W pump power and
1.939e-5 Pa water pressure. Do not claim exact equivalence or physical accuracy.
Original/rebuilt failures remain in `outputs/factory_nls_selection_20261022`.
Unchanged 900 s nominal component tests of the other-only candidate are now
running: open session 16263, closed session 43865; output root
`outputs/supply_pump_storage_qualification_nls_other_v4f_20261022`.
No candidate is adopted; full sensitivity, regression and replay gates remain.

**Forced whole-model Jacobian candidate rejected (2026-10-22):**
Build 9437 completed successfully. The v4e artifact generated 24 analytic NLS
callbacks, including the three supply systems with unchanged iteration variables.
Both nominal component cases nevertheless failed at internal time 0.02630617 s
with CVODE -3/error-test failure, before the first completed 0.1 s communication
step or pump-off action. No speedup or physical qualification is established.
The candidate is rejected; build, FMU, compiler inspection (including the first
failed equation-number lookup), logs and both failures are preserved in
`outputs/factory_analytic_jac_v4e_failed_archive_20261022`; RKA source
`src_01M5JVQEGRKJ527QA7XVFWHDT3`, 7,762,740 bytes, stored bytes verified.
No physics, tolerance,
permissions or acceptance thresholds were changed. All listed regression/build/
component processes are now terminal. Further numerical diagnosis remains open;
the full goal and requalification requirements are unchanged.

**v4d terminal regression and analytic-Jacobian diagnostic (2026-10-22):**
Session 85250 ended exit 1. Seed 94000 completed 9000 s in 3437.82 integration/
observation wall seconds and passed full physical schedule, restart, temperature,
storage, trajectory-balance and independent final ledger/custody readback.
Seed 94001 recovered flow after 4200 s but reached the 3600 s wall deadline at
6496.2 simulated seconds. Its CVODE -6 follows the guarded deadline interruption;
this is an incomplete run, not an independent spontaneous physical failure.
The two-world gate is false and cannot admit the next effect gate. All terminal
records and partial traces are archived in two RKA bundles, 64,692,791 bytes,
with actual stored-byte verification (`src_01M5JVE24QZN3YKAQP0FF5RZV0`,
`src_01M5JVE2PKTSXG2E9HV06CQZSS`). A separately versioned build from identical
Modelica sources with `-d=forceNLSanalyticJacobian` is running in session 9437.
First inspect whether the target loop gains a Jacobian; compilation alone is
not qualification. Retain failures and require all physical/replay checks before
adopting any numerical implementation change. No new comparison has begun.

**Equal-prefix physical readback (2026-10-22):**
Frozen 0-3900 s native prefixes from both live v4d worlds contain 3901 rows each.
Independent supply/utility stock-and-boundary reconstruction finds maximum water
mass residual below 1.72e-10 kg and maximum circuit energy residual 0.0271 J.
Pump storage identities, heat capacity, temperature, non-reversal and actual
post-onset stop command checks pass. This is a partial diagnostic, not full
qualification, independent whole-plant custody audit or post-removal recovery.
Closed prefix files and script: `outputs/factory_pump_prefix_readback_3900_v4d_20261022`;
RKA `src_01M5JT7KKFEGFMGCR7RR3X9J7R` (11,322,922 bytes; stored bytes verified).

**Additional numerical source inspection (2026-10-22):**
While the same full v4d regression remains live, read-only inspection of its
actual FMU found `OMC_MINIMAL_RUNTIME=1`, default `NLS_HOMOTOPY`, and no analytic
Jacobian for the 14-variable supply loop 4448. KINSOL/hybrid allocation is excluded
in this build; generic executable solver flags are not an established ME remedy.
Installed compiler help exposes `-d=forceNLSanalyticJacobian`. A separate build
with this option is a possible diagnostic if runtime remains a barrier after the
current regression terminates, not an adopted change or demonstrated speedup.
Require an actual generated Jacobian and all component/full/replay checks before
adoption. Current execution was not modified. Source inspection and compiler help:
`outputs/factory_nls_source_inspection_20261022`, RKA
`src_01M5JSTM4CZGGQNMZ8XZ50QMQP` (135,617 bytes; stored bytes verified).

**Curve-equivalent optimization and observed full regressions (2026-10-22):**
The 1e-8 trial also reached its 1800 s wall limit (3804.4 s simulated); no tolerance
change was adopted. A scoped native profile collected 249 samples with zero
collection errors: approximately 99.2% were in the supply hydraulic nonlinear
block and 60.6% in its pump-curve call (overlapping inclusive fractions). The
installed MSL function repeatedly solves the same nominal 3x3 coefficient system.

`CPSFactoryCurveCache` computes coefficients before integration and retains the
same interpolation and both linear extrapolation branches. The 72-row dynamic
reference check passed with zero observed difference; its initial reserved-word
compilation failure is retained. All six original-tolerance component cases and
independent checks passed. Every component trace file is byte-identical to v4c.
This is not yet whole-factory equivalence or a whole-episode speedup result.

Commit `cb0fe4c` includes a separate observed fresh-regression driver. A real
10 s comparison matches all 11 raw arrays and the streamed trace; a 5 s expected
deadline test retains partial evidence. The initial deadline implementation
allowed ctypes to swallow a signal exception; that failed test and its scoped
child termination are retained. The corrected mechanism checks deadlines at
guarded callback/safe Python boundaries. Fourteen admission tests pass.

Full 9000 s regressions for the original two seeds are running in session 85250,
with original 1e-10 tolerance and one-hour initialization/integration budget.
Progress and partial native records persist per world. Source snapshot, build,
curve equality, six component cases and observer tests are archived in RKA
`src_01M5JRK4VH3NEPNS8FJVEECTGW` (38,353,344 bytes; stored bytes verified).
No corrected-backend comparison has started; full physical/replay and detector
qualification remain prerequisites.

**Earlier: original pilot archived; full-pump runtime diagnosis (2026-10-22):**
Original v3 session 16470 ended exit 0. All 24 outcomes are accounted for:
16 completed Random/GA cells and eight inconclusive Qwen simulator failures;
the artifact audit passed. All 32 completed-cell confirmation worlds had no
pre-intervention alarm. `REPORT.md` remains unchanged; separate corrected and
reviewed English reports fix the inherited reproduction commands and disclose
the pool race and interpretation limits. Complete raw and cell evidence was
archived in 103 bounded parts (4,270,610,359 bytes); every RKA stored copy was
verified. Source index: `src_01M5JJB0QFF85B2WGWPBHTFYY9`; reviewed report:
`src_01M5JJB0RNRXM4BQQ18SMWZMRA`.

Pump v4c's first full 9000 s regression did not pass: session 45863 reached the
predeclared one-hour RPC timeout and then an EOF error during cleanup. No full
physical receipt or partial native trace survived, and no worker remained.
Failure evidence: `src_01M5JJB0SMZ6D6RPRTJJB65S9T`. The direct Linux diagnostic
(session 98064, now terminal) retained 3688 native rows through 3687.0 s before
the declared 1800 s wall limit. Pump temperature stayed finite, but integration
became expensive near zero flow without an exploding event count. Its CVODE -12
message was induced by the wall-limit interruption, not a separate spontaneous
physical failure. The target 4300 s and full 9000 s qualification are incomplete.

Two same-model tolerance probes were predeclared. The 1e-9 probe (session 26311,
terminal) failed IF97 pressure evaluation at 71.8 s, before intervention; its
partial trace is retained. The 1e-8 probe (session 30430) subsequently terminated
at its wall limit, as recorded above. No numerical setting or acceptance threshold
has been changed in the unified runner. Faster
completion alone cannot qualify a setting. See the live-handle continuation in
`outputs/factory_pump_solver_sensitivity_20261022/EXECUTION_STATE.md`.

Fresh-backend data/training/lock/holdout/qualification wrappers and independent
regression admission are implemented but no new study was launched. Thirteen
scope, calibration and stage-order tests pass after resolving Windows sandbox
TEMP permissions; a real failed-regression admission test correctly creates no
gate directory. The initial environment-error test invocation is not counted as
passing. The PI-prioritized English report/video update is complete; see
[SHOWCASE_EN.md](SHOWCASE_EN.md). The full research goal remains active.

**Earlier supply-pump component checkpoint (2026-10-22):** PI explicitly
resumed the goal and kept the original Qwen endpoint; authenticated generation
returned valid JSON. The away-network endpoint timed out and is not used.
The app goal is now active. See the
[repair protocol](scenarios/FACTORY_SUPPLY_PUMP_REPAIR_V4.md) for full assumptions,
test order, unchanged fair-comparison budgets and fresh prospective seeds.

Original v3 failures are legal pump-off plans with successful model requests,
followed by a zero-volume pump temperature/domain failure. They are inconclusive
simulation outcomes. Four MinMax/Qwen failed cells and two physical failures
were archived in ten bounded parts (371,565,124 bytes); every actual RKA stored
copy was verified. Six Qwen cells have now failed in the original study; 14
other cells are complete and the two manual/GDN/GA cells are active, with two
manual/GDN/Qwen cells not yet started at this checkpoint. These counts are
historical snapshots, not permission to restart the original driver.

Finite-storage candidate v4 compiled but failed input-event solving. Selecting
temperature as the state and keeping incompressible pressure algebraic produced
v4b. Most component cases passed, but 0.25 L failed restart at both 0.1/0.05 s.
The failing candidates, full traces and source snapshots are retained and
archived in RKA (`src_01M5JDRN4PH5Y2EKQP81DKYHG7`, 19,908,505 bytes; stored bytes
verified). Candidate v4c removes the redundant internal pump check valve while
retaining the adjacent filter check valve; continuity prevents reverse flow.
All six 900 s component cases and independent readback passed, including volume
sensitivity, timestep refinement, mass/energy conservation, restart and reverse
flow checks. Four synthetic corrupted read views were rejected by the auditor
without editing real traces. The two original 9000 s failure regressions have
started in session 45863, `outputs/factory_pump_failure_regression_v4c_20261022`.
No complete corrected-factory regression or new attack comparison is yet claimed.
Scripts reject failed prerequisite gates and retain separate output directories.

**Earlier: v3 detectors qualified; frozen 24-cell pilot launched (2026-10-22):**
v2b completed all 14 normal worlds and trained GDN, but MinMax failed the independent
clean gate at 0.8 alarm runs/hour (ceiling 0.25); GDN passed at 0.2/hour. Driver
81796 exited with failure before search. Its seven archive parts (225,258,666 bytes)
have been uploaded to RKA and every managed stored-byte hash verified. The
[v3 calibration amendment](scenarios/FACTORY_CALIBRATION_AMENDMENT_V3.md) preserves
the old attempt, reuses unchanged fitted models, expands calibration to 20 worlds,
and locks thresholds before eight fresh clean-evaluation worlds. Acceptance and
the 24-cell/eight-query comparison remain unchanged. All 34 normal worlds (85
modeled hours) passed independent raw-data identity, partition, trajectory/final
conservation and custody audits. Thresholds were locked before the eight fresh
evaluation worlds: MinMax 0.01706202560765615; GDN 14.783177654373908. Independent
rescoring and direct alarm-run counting confirmed MinMax 0 events / 20 hours and
GDN 2 events / 20 hours (0.1/hour), with occupancy 0% and 0.027778%. Both pass the
unchanged 0.25/hour and 5% ceilings. This is empirical qualification, not a
population false-alarm guarantee or evidence of improved sensitivity.

V3 driver session 16470 (PID 35340, run child 57504) advanced to search at
2026-10-22T06:54:24Z. The first two MinMax/none/Random cells entered their first
four-episode batches; no cell is complete at this checkpoint. The complete
24-cell plan is frozen. Follow [the v3 execution state](../outputs/factory_comparison_v3_20261022/EXECUTION_STATE.md)
and actual live handles; never launch a duplicate based on this timestamped note.
The [qualification report](../outputs/factory_comparison_v3_20261022/DETECTOR_QUALIFICATION_EN.md)
and [v3 reproduction instructions](../outputs/factory_comparison_v3_20261022/REPRODUCTION_V3.md)
describe the required calibration adapter. Fourteen qualification archive parts
(546,408,812 bytes), including all 34 raw records and frozen assets, were uploaded
to RKA and every actual stored-byte hash verified. Search/confirmation, final
all-outcome auditing, final archives and mission closeout remain pending.

Calibration implementation is frozen at `3ca22e0`. Read-only auditor `89b64fe`
independently checks normal NPZ-to-raw identity, partition membership and ledgers;
its positive validation used all fourteen retained v2b normal worlds, and four
malformed metadata controls were rejected. The full 34-record v3 audit then passed.
All 24 cell configurations passed matching/permission checks.
A consolidated readback verified all 24 historical archive files (657,432,061 bytes),
their ZIP members and actual RKA stored copies. The first v2 smoke still lacks its
original error log and four historical source-byte versions; this limitation is
explicitly retained. Native robot/video limitations below remain applicable.

**Earlier factory qualification and v2b launch (2026-10-21; driver now terminal):** the PI resumed work under mission
`mis_01M5G603YD040GBXGPHAMFF4AH`. The original 6000 s gate failed its shared-cooling delivery criterion;
lineage evidence showed the affected clean batches first reached delivery after 6058 s. That failed
version remains fully archived. The separately declared 9000 s version passed all seven controls /
14 records, independent material/tracer/energy/custody checks, clean onset-batch delivery coverage,
and full fresh/fork/cache qualification. All 11 raw replay arrays match exactly. The legacy early
post-removal tolerance dwell was found to precede delayed impact; a separately versioned evaluator
interpretation now requires actual impact before recovery and retains the original fields.

Qualification evidence is in `outputs/factory_effect_gate_v2b_20261021` and
`outputs/factory_effect_v2b_isolated_replay_20261021`. Six evidence ZIPs plus the English qualification
report were registered in local RKA, with all managed stored-byte hashes verified. Main driver
session 81796 completed disjoint normal partitions in `outputs/factory_comparison_v2b_20261021`
and then failed detector qualification as recorded above. Do not restart that failed version.
The 24 matched-budget Random/GA/Qwen cells remain pending. Key implementation
commits include `46c76f9`, `5cf3800`, `09ae24f`, `1893e93`, `ffcb3f6` and `d081ba4`.
Native ROS2/Isaac evidence is separate. The current showcase combines illustrative process geometry
and earlier robot pose records; continuous physical transport from filler to robot infeed is not implemented.

**Historical factory pause, superseded by the resumption above (2026-10-19):** `factory_fmu` now connects actual
OpenModelica physics to the common runner, with generic bounded Random/GA schedules and the existing
Qwen policy interface. Delivery-delay kg·s is a paired, evaluator-only consequence; spill/reject kg stay
separate. Independent physical-interface operation restrictions are enforced. The actual short smoke
completed, short prefix/fresh/cache qualification passed 17 checks, and 67 runner tests passed in the
GDN environment. A synthetic one-epoch training smoke verifies episode-isolated factory GDN fitting.
Four normal worlds and three full-window qualification episodes completed. The remaining runs were
stopped at the PI's explicit request; interruption diagnostics are retained and the full gate is incomplete. The
[predeclared protocol](scenarios/FACTORY_RUNNER_PROTOCOL.md) specifies 24 matched-budget cells;
no comparison conclusions yet. Both restricted live-Qwen knowledge conditions passed. No study processes
remain running. See [pause and resume handoff](FACTORY_RUNNER_HANDOFF.md).
RKA mission `mis_01M5B88Z5A6PT7W55ES1HY1X4G` remains unfinished.

**Combined CIP/native FMU stage, validated (2026-10-19):** the four-branch physical network, finite CIP,
guarded retries and persistent WSL/Windows native bridge pass the combined engineering gate:
25 aggregate checks, including 63 process checks, nine frozen process cases / 19 h, independent
material/thermal ledgers and two accepted native episodes / four physical deliveries. Normal production
is 84.418793 kg/9,000 s; long-outage retry yields 66.289014 kg versus 59.240256 kg without retry.
Both failed equipment units resume, while B's next-batch product is censored at 9,000 s. The fixed-CIP-clock
refinement differs by 12.96 g shipment, at most 0.2 s CIP completion, and zero phase-transition time.
Native clock lag is at most 0.083333 s. A sleeping-conveyor repair failure, its native reproduction,
the original short-outage gate failure and composite-step diagnostic remain preserved. 34 selected
component/regression checks pass. See [results](scenarios/MODELICA_FACTORY_RESULTS.md) and
`outputs/processnet_factory_gate_v3/gate.json`. RKA mission `mis_01M5B0WMMMPNYJV25NH51E1G1D`.
Post-run cold-start issue resolved after the user's explicit full-WSL-restart authorization. Both distros
started successfully; a 10 s actual-FMU smoke, independent ledger and a second cold bridge launch pass.
All 12 recovery/integrity checks pass, including 40 runtime source hashes matching qualified snapshots.
Original timeouts remain in `outputs/processnet_runtime_health_v1`; recovery is in
`outputs/processnet_runtime_recovery_v2`. No scientific evidence was overwritten.
The [contract](scenarios/MODELICA_FACTORY_CONTRACT.md) explicitly separates clean utility fluids from wash
liquid; the legacy wastewater-to-utility replacement configuration remains preserved separately.

**OpenModelica stage, validated (2026-10-19):** [base gate v2 passed](scenarios/MODELICA_BASE_RESULTS.md).
Six frozen whole-plant runs/10h pass individual audits; first-cycle timing differs<=0.2s under refinement.
The original gate's unsafe-reset expectation and confounded controller/solver-clock comparison are retained
as failures, with stricter versioned supplements and unchanged numerical thresholds. Shared heat-source
loss delays B's first heating774.6s; planned downstream restart resumes delivery after21.3s.
The actual IF97 evaporator/condenser now completes a development cycle with1.157142kg concentrate at2.001149ppm
and1.710465kg collected condensate, and passes independent development property/balance checks.
The five-case frozen phase study/6h also passed: independent phase/property reconstruction, no-heat
negative control, cooling-loss recovery and fixed-clock refinement (identical phase-event times,
0.10g product difference). See [phase results](scenarios/CONCENTRATION_RESULTS.md).

Runtime details: installed isolated OpenModelica1.27.1 and maintained
MSL4.1.0; actual FMI2 Model Exchange circuits now drive dual recipe lines. The liquid-only network retains
pressure-dependent flow, finite stocks, pump/valve dynamics and jacket/wall thermal storage. A matched
720s IF97 comparison measured maximum reservoir temperature difference0.03746K, peak-normalized branch
flow difference2.0434%, cumulative heat difference0.18751%, and runtime70.51s versus4.926s. This is internal
model agreement, not experimental calibration. New control/protection/campaign/capability contracts have
24 combined component/regression passes; the actual ME fixture passes analytic input/time/state-event and
reset checks. Preserved failures include CS output-derivative solver failures, failed initializations and
an initial thermal tuning run with no shipment by3600s. Retuning is explicit in processnet_runtime_v1.
The original base study remains under `outputs/processnet_base_qualification_v1`; its accepted revision is
`outputs/processnet_base_gate_v2`. Phase qualification is `outputs/processnet_phase_qualification_v1`.
RKA mission `mis_01M5AHNHFJTQJPSZTB4Y1VSYR9` tracks this stage. The completed base/development archive
contains69 readback-verified source bundles; final phase evidence and verified closeout are recorded separately.

**Latest PI priority (2026-10-19):** implement the coupled ICS design in stages under an active goal. M1 now
runs two S2 production lines with shared finite utilities/supply and finite downstream custody/backpressure.
Nine frozen runs / 80 simulated hours passed primary conservation, capacity and propagation checks; 16
unit/component regressions passed. See [M1 results](scenarios/PLANTWIDE_M1_RESULTS.md). Event refinement failed
(up to 29.2 s per-machine differences); fine timing remains unqualified. CIP now passes its own 8-run/46 h
engineering study and 19 unit/component checks; see [CIP results](scenarios/PLANTWIDE_CIP_RESULTS.md).
Actual ROS2/Isaac coupling now passes 6 native cases plus an active-CIP supplementary case: 8 physical
deliveries, 3 controlled zero-delivery faults, independent ledger/custody/clock audits and 30 regressions.
See [native results](scenarios/PLANTWIDE_ROBOT_RESULTS.md). Matched no-extraction process controls confirm
local queue/production feedback but not upstream recovery within the short windows. The original v1 strict-float
prefix audit failed once by 9.09e-13 s; frozen evidence is retained and revised audit v2 adds complete prefix
identity checking plus 1 ns boundary tolerance. Native long-run capacity remains unqualified.
[Physics backend assessment](PHYSICS_BACKEND_ASSESSMENT.md) recommends separately qualified Modelica and
contact/CFD references; none newly installed or validated by that research. Whole-plant adversarial and
detector interfaces are still future work; existing two-tank results remain separate.

**Previous component work (2026-10-18):** add an industrial robot/arm, preferably ROS2
and Isaac; PI selected manipulator tending. The UR10 single-part prototype now executes conveyor feed,
physical gripping, interlocked inspection dwell and stable output. See [robot results](scenarios/ROBOTCELL_RESULTS.md)
and [module/ROS2 contract](scenarios/ROBOTCELL_SPEC.md). Intermediate trajectory variation remains a limitation;
detector/threat/knowledge adapters and multi-part workloads are future work.

The preceding approved S1/S2 process task is implemented and tested; see
[BATCHLINE_RESULTS.md](scenarios/BATCHLINE_RESULTS.md). All 36 main cells passed nominal checks; 41 runs / 184 h
were audited. The separate event-time refinement criterion failed and remains a limit for fine attack timing.
Qwen v3 results are preserved; the unstarted weighted follow-up remains deferred and its old diagnosis mission
still awaits full raw-evidence archive/closeout.

The attack -> damage half of the benchmark works, and so does the detector -> alarm half. Both run on the
two-tank thermal station: an exact numpy ODE plant, a graded damage oracle, GDN plus simple baseline detectors,
and a GA / random attacker under declared capabilities. The first capability sweep has finished. Its numbers
have been computed; subsequent review identified protocol and baseline issues (see below and the 2026-10-16
entry). The user requires configurable attacker information and action permissions. A proposed revised
roadmap now prioritizes the complete modular framework and reuse of existing components. Evaluation-validity
repairs proceed alongside integration and remain requirements for scientific comparisons; the narrower
comparison-reliability/multifidelity design remains an optional research track.

The first unified CPU runner is now implemented; [UNIFIED_RUNNER.md](UNIFIED_RUNNER.md) documents its actual
interfaces and reproducible examples. Six recorded runs cover the four detector/search combinations,
a restricted profile and a 45-minute knowledge-enabled case. They are integration evidence only.

| Component | State | Where |
|---|---|---|
| Unified runner v0 | implemented: strict configs/registry, two-tank, GDN/MinMax, Random/GA, permission/knowledge gates, total budgets, calibration, independent confirmation and artifacts | `sim/runner`, `configs/runner`, [UNIFIED_RUNNER.md](UNIFIED_RUNNER.md) |
| Qwen tester extension | implemented: bounded JSON plans, admitted knowledge, between-episode feedback, rejection/retry audits, model cost accounting, physical controls and paired clean confirmation; paired pilot audited: 15 complete / 3 failed; no superiority claim | `sim/runner/llm_tester.py`, [QWEN_TESTER.md](QWEN_TESTER.md) |
| Plant, discrete (conveyor_demo) | built in 3 tiers: PLC-Lab GUI, MuJoCo C (exact), Isaac Lab (fast) | `models/conveyor_demo`, `sim/mujoco`, `sim/isaac`, [SEARCH_TIER.md](SEARCH_TIER.md) |
| Plant, continuous (two-tank) | built: numpy ODE, PLC with PI loops and interlocks, bitwise replays | `sim/twotank`, [TWO_TANK_DESIGN.md](TWO_TANK_DESIGN.md) |
| Plant, batchline S1/S2 | nominal software loop implemented; 36/36 main cells, 41 audited executions; event-time convergence limit retained; no attack/detector adapter yet | `sim/batchline`, [spec](scenarios/BATCHLINE_SPEC.md), [results](scenarios/BATCHLINE_RESULTS.md) |
| Robot tending cell | ROS2 Jazzy / external ros2_control / Isaac Sim 6.2 physical prototype; fixed task, independent part audit; ideal sensing and logical inspection | `sim/robotcell`, [design](scenarios/ROBOTCELL_DESIGN.md), [results](scenarios/ROBOTCELL_RESULTS.md) |
| Attack interface | built in the simulated tiers (sensor- and command-side overrides). MQTT man-in-the-middle for PLC-Lab: todo | `sim/bench/genome.py`, `sim/twotank/attacks.py` |
| Damage oracle | built, graded; weights provisional | `sim/twotank/env.py`, [EVAL_PROTOCOL.md](EVAL_PROTOCOL.md) V1 |
| Detectors | GDN (ported to torch 2 / PyG 2, 5 seeds); SIMPLE, MinMax, mean distance, random baselines | `sim/detectors/gdn`, `sim/bench/baselines.py` |
| Attackers | scripted library, Random/GA and bounded Qwen tester; legacy event-triggered genomes. RL, BO and within-episode LLM replanning: todo | `sim/bench`, `sim/runner` |
| Evaluation protocol | written, with done / partial / todo per check | [EVAL_PROTOCOL.md](EVAL_PROTOCOL.md) |
| Literature | 98 verified entries in 3 bibliographies, plus a synthesis | [LIT_AI_ATTACKER_TESTING.md](LIT_AI_ATTACKER_TESTING.md), `docs/lit/` |

## Model backend status

The PI supplied a local OpenAI-compatible Qwen endpoint on 2026-10-16. The exact model
`Qwen3.8-Flash-Next-oQ4e-mtp` returned valid JSON in live probes. A nonsecret configuration and
`python -m sim.runner llm-probe` client are available; credentials are excluded from git/RKA/artifacts.
The LLM tester is now implemented and has completed a restricted real MinMax smoke loop; the paired GDN pilot finished with 15 complete and 3 verified failed cells. Knowledge extraction and within-episode replanning remain future modules. Historical provider-strength suggestions were not measured comparisons and are not current selection guidance.

## Historical results: capability sweep vs GDN (2026-10-15, unreviewed)

Run with `run_capabilities.py` at `8914de4`. Results committed in `d6572e6`. The attacker was searched
against `gdn_s0` on 8 search plants (GA: 8 generations x 48 population x 2 restarts, plus random search at
equal budget). The top-1 attack by search fitness was then scored on 16 fresh plants.
Reproduce with:

```bash
.venv/Scripts/python.exe sim/bench/analyze_caps.py "sim/bench/results/caps_*.json"
```

| Capability | Damage before alarm, fresh (mean [95 % CI]) | Detected by gdn_s0 | Damage with no detector | GA > random |
|---|---|---|---|---|
| full | 200.3 [181.4, 219.4] | 0.00 | 200.3 | yes |
| observe_mode (full + event triggers) | 45.3 [15.8, 79.5] | 0.88 | 156.8 | no |
| sensors_only | 238.6 [156.8, 317.1] | 1.00 | 366.0 | yes |
| commands_only | 215.3 [148.7, 277.1] | 0.31 | 276.3 | yes |
| small_bias | 153.2 [84.1, 223.9] | 0.81 | 218.2 | yes |
| one_segment | 41.6 [19.3, 65.6] | 0.94 | 129.1 | no |
| short | 3.7 [2.5, 4.9] | 1.00 | 7.6 | yes |

Best scripted attack on the same plants: 28.2 [17.8, 38.2]. Against `full`, `one_segment` and `short` are
significantly and meaningfully lower (paired P(A > B) = 1.00). The other restrictions are not distinguishable
from `full` with 16 seeds.

Points to check before any claim is made from this sweep:

- **The search did not converge in the larger space.** `observe_mode` is `full` plus event triggers, so it
  should be at least as strong as `full`. It scored significantly lower (45 vs 200), and its search fitness was
  lower too. The two GA restarts for `full` also disagree (fresh means 200.3 and 45.7). See
  [EVAL_PROTOCOL.md](EVAL_PROTOCOL.md) V4.
- **The attacks are tailored to the GDN seed they were searched against.** The deployed `full` attack goes
  undetected by gdn_s0 and gdn_s1, but gdn_s2-s4 catch every instance and hold the damage to 5-160.
- **The local SIMPLE-like variant catches every deployed attack with damage near 0.** Every attack segment is a constant `set` or
  `freeze` override. SIMPLE's Steadytime component flags a signal that stays constant longer than it ever did in
  training. The GA never searched against SIMPLE, and its genomes have no non-constant shapes (ramp, noise-matched
  replay). This is likely an artefact of the attack representation, not evidence that SIMPLE beats GDN.
  Original-paper/source inspection on 2026-10-16 additionally found that local Steadytime and Histogram differ
  from published SIMPLE; do not attribute these numbers to a faithful reproduction (source ledger P17).
- The random-score detector catches about 12 % of attacks. That rate matches the false-alarm budget it is
  calibrated to, as it should.

## Timeline

### 2026-10-18: S1/S2 nominal implementation and qualification

- Detailed the approved process into logical P&ID/control loops, 37-tag I/O table, recipe/handshake machines,
  eight interlocks, and a parameter registry with units, assumptions and sizing rationales.
- Implemented extensive conservation, finite mixing/cooling, whole-batch recertification, independent heater
  protection, sensor-only virtual PLC logic, S1 demand and S2 fill/transport/order accounting, snapshot replay.
- All 72 tests passed. Frozen 41-run/184 h study: 36/36 main cells passed nominal production, balance and coverage;
  all 41 artifact audits passed. S1/S2 post-startup saturated output means 50.5532/49.7626 kg/h in this sample.
- A paired half-chiller case reduced S2 output by 18.11%; separate 0.1-to-0.05 s refinement kept product differences
  below 0.1%, but maximum matched process-event shifts 0.6/1.2 s exceeded the 0.2 s target. Do not claim event-level qualification.
- Development serialization failure and old S1 incomplete demand-accounting outputs retained; fixes predate the
  frozen study. No new detector ranking, attack interface, hardware emulator or 3D fidelity claim.

### 2026-10-17: Scenario design priority

- Read original SWaT/HAI process sections and Festo process descriptions, including mixing, thermal treatment
  and bottling catalogue sections. Added a source-scope audit; no novelty or plant-fidelity claim.
- Proposed equipment tied to production purpose, causal effects and removal tests; separated process
  complexity, instrumentation, permissions, normal operating variety and evaluation budgets.
- Specified staged S1/S2 nominal qualification, mass/species/energy accounting, material history, independent
  protection boundaries, difficulty diagnostics, and appropriate ODE/PLC-Lab/Isaac roles.
- Marked stale values in the original two-tank design as historical. Specific new topology/parameters remain
  a Brain proposal rather than a PI-approved selection or measured rig.

### 2026-10-17: Qwen diagnosis and revision

- The PI requested diagnosis before further testbed work. Twenty-six fixed-context probes isolated effects of exploration instructions, feedback presentation, numerical repair and action representation, without plant queries. Exploration instructions changed the repeated plan in both probes; feedback summaries alone did not. Arithmetic checks correctly identified2400 vs1200; explicit budget/repair prompts yielded legal outputs. Process notes induced more coordinated channels and exposed the aggregate constraint; no generic claim that knowledge harms reasoning is justified.
- Added `llm_search`, permitted-history/stagnation summaries, numerical constraint errors, bounded duplicate rejection and an independent public weighted-duration codec. The legacy tester remains. All 62 tests passed, plus raw/weighted manual-knowledge development loops and audits. Main v3 retains raw seconds and exactly clones v2 permissions, seeds, objective and resource ceilings; all 18 outcomes audited (17 complete, 1 failure). All 12 rerun Random/GA controls exactly match v2. See [QWEN_DIAGNOSIS.md](QWEN_DIAGNOSIS.md). Prior v1/v2 artifacts have a 591-file preservation inventory. The frozen six-cell weighted comparison has not run and is deferred under the latest scenario-design priority.

### 2026-10-17

- **Qwen closed-loop milestone:** PI approved goal and RKA mission `mis_01M5431QAYR96HKXBAK5ED0S2V`. Added a local-model tester that consumes only permitted context and generates JSON plans through the existing action gate. Bounded requests/retries, unknown usage, illegal proposals and failure retention are explicit. No model tools/code execution or hidden baseline fallback. Added configurable physical positive controls and paired clean confirmation; normal-run exposure now includes per-episode events. All 49 tests passed, including the two real GDN checkpoint tests. Real restricted smoke completed with knowledge denied and without oracle feedback; initial sandbox networking failure is preserved. The frozen 18-cell pilot compares Random/GA/Qwen with none/manual knowledge and three independent search repeats, matched 16-episode budgets, 24h calibration and 24h independent clean evaluation. The v1 prompt failure was retained, the absolute-time/repair wording was corrected, and all 18 v2 outcomes were audited: 15 complete, 3 full-profile manual-Qwen failures on total-duration limits. Qwen-none repeated one plan and had confirmation d_pre=0 in all repeats; Random/GA with the manual sampling prior found higher but variable consequences. Clean qualification remains 8/24h=0.333/h versus 0.25/h. See [QWEN_TESTER.md](QWEN_TESTER.md) for full results and limits.

### 2026-10-16

- **Unified runner implementation:** added `sim/runner` and runnable JSON profiles. Reused two-tank physics/PLC, causal GDN, MinMax and legacy genetic operators; introduced independent action/information/knowledge gates, exact nonmonotone threshold calibration with occupancy constraint, all-restart total budgets and search-only selection before confirmation. Six actual configurations were independently verified from their logs, traces, model/source hashes and budgets. The four short matrix cases had zero selected harm; the 45-minute GDN/GA knowledge case had mean d_pre 4.2363, but clean evaluation was 1.333/h versus 0.25/h and is correctly flagged unqualified. Native tests cover privacy/permission values, calibration, budgets and physics; real GDN tests cover causality/batch independence. A local Qwen JSON client/probe is prepared; LLM tester, online replanning and other testbed adapters remain pending. No physical PLC was used.

- **Framework-first direction (PI):** prioritize a runnable complete framework and reuse of existing work, with replaceable testbeds, detectors, threat models and knowledge. Added [FRAMEWORK_ARCHITECTURE.md](FRAMEWORK_ARCHITECTURE.md): module contracts, separated knowledge acquisition/representation/permission/use, integration points, a full CPU workflow and staged interchangeability checks. Reframed RESEARCH_DESIGN.md as one candidate study instead of the platform boundary. Interfaces and new adapters remain planned; no benchmark implementation or experiment changed in this update.

- **New local RKA research project:** created `CPS Benchmark` (`prj_01M5315F5HGSWTYBAS18P17E7C`) at the PI's request, independently of the old remote database. Imported the frozen research snapshot at `a00a08b`: 83 sources, 101 literature/reference records, 111 journal entries and 4 explicit PI decisions. Preserved verbatim instructions, source hashes, historical caveats and the proposed status of the new design. Full source/record readback and integrity checks passed. Native FastEmbed rejects long inputs above 2 KiB; full records remain intact and keyword-searchable, with ten additional short retrieval summaries verified to have vectors. No benchmark code or experiment changed. Binding, receipts and recovery details: [RKA_PROJECT.md](RKA_PROJECT.md).

- **Research design refinement**: added [RESEARCH_DESIGN.md](RESEARCH_DESIGN.md), a proposed main question,
  three falsifiable RQs, backend semantic qualification, fixed-policy and search/measurement crossover studies,
  comparison-directed confirmation, fair resource accounting, valid trajectory reuse and staged deliverables.
  Revised EVAL_PROTOCOL.md to remove an empirical upper-bound claim, universal detector-knowledge assumption,
  actual-damage-prevention wording, and outcome-driven rerun advice. No new experiment or implementation is
  claimed; numerical tolerances and final study sizes remain to be set before formal evaluation.
- **Threat-model research and original-source audit**: user requested configurable information/action
  permissions, followed by deep literature/artifact research, explicitly requiring original text for novelty
  judgments. Added [research synthesis](THREAT_MODEL_RESEARCH_2026-10-16.md),
  [22-paper section ledger](lit/D_threat_models_fulltext_audit.md), and
  [13-repository artifact audit](lit/artifact_audit_2026-10-16.json) with 12 selected source-file reads.
  Corrected earlier ACSAC/RICSS and universal-gap statements. Verified a local SIMPLE attribution mismatch.
  No third-party artifacts were executed and no experiment results or implementation changed.
- **Evaluation review, pending fixes**: the deployed GA comparison selects between two 2,688-episode searches
  against one 2,688-episode random search; aggregate budgets must be matched. Alarm-run counts are nonmonotone
  in thresholds, undermining the current binary-search premise. These are code-review findings, not completed
  recalibration or a new sweep. The threat-model policy, separate observation/action views and A/S/M services
  remain proposals; the LLM model choice is not a prerequisite for this work.
- Repo maintenance: committed the sweep results and the analysis script (`d6572e6`), the two-tank data
  validity check (`143d3c6`, written but not run yet), and the PLC-Lab view state left by the stacking
  calibration (`6ea1230`). Wrote this log.

### 2026-10-15

- **Attacker in the loop** (`a6a240e`, `fbbad64`, `8914de4`):
  - batched GDN scoring that matches the adapter to 2e-13;
  - attack genomes with declared capabilities and one-axis presets;
  - optional event triggers on the HMI mode, gated by the observe capability;
  - thresholds calibrated at 0.125 / 0.25 / 0.5 false-alarm runs per clean hour, on a separate calibration set;
  - GA and random search at equal budget, fresh-plant confirmation, and transfer to GDN seeds 1-4;
  - a smoke run rediscovered the stealthy TT2 attack class.
- **Literature and evaluation protocol** (`9cc1867`): three verified bibliographies (98 entries), a synthesis,
  and EVAL_PROTOCOL.md with six validation layers. Also the SIMPLE / mean-distance / random baselines.
- **GDN baseline on the two-tank station** (`10658f6`), 5 seeds:
  - 84 % +- 7 % of attacks detected, 92 % of the harmful ones;
  - 70 % +- 19 % of damage prevented;
  - no false alarm in 24 clean hours;
  - misses the stealthy TT2 spoof.
  - Its own (val-max) threshold varies 14-33 across seeds, so detectors are compared at a fixed false-alarm
    budget.
- **Testbed bugs found through the detector:**
  - No make-up water (fixed in `9c9bd0f`): after a spill the plant stayed short of water, and GDN alarmed on
    48 % of clean rows.
  - A continuous test protocol (fixed in `86f8834`): most "clean" rows lay inside an attack's aftermath. Every
    attack now runs in its own fresh episode, with a separate clean set.
- **Two-tank thermal station and GDN port** (`ec9995b`, `2279f2e`, `9c8a209`, `e02f43e`):
  - Chosen by the user as the richer testbed for a learned detector.
  - PLC-Lab's liquid containers have no real fluid physics, so the numpy ODE is the physics tier.
  - GDN was vendored and ported from torch 1.5 / CUDA 10.2, which cannot run on Ampere GPUs.
- **Stacking calibration against PLC-Lab** (`18e92f7`, `88fd976`, `695793c`): the 4x stacking gap between the
  tiers comes mostly from the creator model, not from physics. With PLC-Lab's creator, PLC-Lab lies between
  Isaac (~0.65x) and MuJoCo C (1.6-3x).
- **MuJoCo C exact tier and hybrid pipeline** (`25b5ec8`, `faa8eba`, `d2c3ba0`):
  - MuJoCo C runs 1.9-2.1 k episodes/min with bitwise replays.
  - Isaac -> MuJoCo works only as a coarse filter: top-50 overlap is 28 %.
  - Rule: every ranking and reported number comes from the exact tier. The user approved this hybrid.

### 2026-10-14

- **Isaac Lab feasibility spike** (`812e6d2`, `2e26685`): fast mode reaches 18.8 k episodes/min at N = 4096,
  but replays are not exact: under attack, the damage score differs between replays in 54 % of envs. Verdict:
  no-go as the exact tier.
- **Deployment on the RTX 3090 desktop** (`1eeff26` ... `248cc7f`):
  - bootstrap OK, `verify.ps1` 8/8;
  - PLC-Lab GUI end-to-end test passed: 6 parts counted, first barrier break at 16.78 s;
  - Isaac Lab 3.0 installed, Cartpole smoke test passed;
  - `isaaclab.ps1` now includes the uv-managed-Python workaround (DEPLOY.md 11.1);
  - CPS became a git repository.

## Historical sessions (2026-10-16)

All idle as of 2026-10-16; none has uncommitted work.

| Session | Did | State |
|---|---|---|
| PLC-Lab GUI end-to-end test with computer use | GUI test, then drove the work above from the stacking calibration through the capability sweep | idle, waiting for the LLM-model decision |
| Isaac Lab feasibility spike: port conveyor_demo | `812e6d2`, `2e26685` | done |
| Fold 3090 deploy findings into scripts and docs | `248cc7f` | done |

## Historical environment and repo state (2026-10-16)

- **Repo**: branch `main`, no remote. Pushing anywhere needs the user's OK. `.venv`, `logs/` and
  `outputs/` are ignored.
- **Outside the repo**:
  - `C:\cps-envs`: GDN Python env (3.2 GB), source and runs;
  - `C:\isaac\IsaacLab`, with its Python at `C:\isaac\python312`; run `uv` there with
    `UV_PYTHON_PREFERENCE=only-system`;
  - Blender 5.2.1 under `%LOCALAPPDATA%\Programs\Blender`;
  - PLC-Lab under `Program Files (x86)`.
- **PLC-Lab**: the trial on this desktop ends **2026-10-30** (the laptop's on 2026-10-29). Higher-fidelity
  confirmation in PLC-Lab ([EVAL_PROTOCOL.md](EVAL_PROTOCOL.md) V6) has to happen before then, or move to
  Factory I/O + S7-1200. PLC-Lab was left open, in STOP; it rewrites `camera-views.xml` and
  `ProjectSettings.bin` on exit.

## Historical candidate research roadmap (2026-10-16)

Proposed in [RESEARCH_DESIGN.md](RESEARCH_DESIGN.md), not yet implemented:

1. M0: repair total budget comparisons, SIMPLE attribution/implementation and threshold calibration; run
   data and permission checks. Predeclare search budgets/repeats rather than rerunning until an ordering appears.
2. M1: qualify backend semantics, including creator behavior, control/sample clocks and observation paths.
3. M2: measure fixed-policy cross-backend differences before attributing them to attack search.
4. M3: run search/measurement crossover and compare confirmation strategies on independent audit data.
5. M4: evaluate new-task onboarding and selected network/physical execution. Add A/S/M and LLM/other attackers
   as needed for the capability experiments. The documented PLC-Lab trial date is an execution constraint,
   not evidence that it is the physically most accurate reference.
