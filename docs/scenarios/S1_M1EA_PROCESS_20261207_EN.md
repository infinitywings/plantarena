# S1 M1e-a process changes: short check before long runs, partial result on a fault (declared 7 December 2026)

Goal 2, M1e-a. This note is committed before any source change that it describes. It does not edit
`docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md`; that document and every earlier run, reader output and evidence file stay
as they are.

## 1. Decision being implemented

On 6 December 2026 the PI adopted two process changes:

- **(A) Short check before every long Isaac run.** Before a long closed-loop Isaac run starts, a short end-to-end
  closed-loop run must pass all the way through: the last shipment, the 1 s endpoint hold, `result.json`, and every
  reader.
- **(B) Partial result on a fault.** When the driver stops on a fault, it writes a partial result, clearly marked
  incomplete. The readers judge each criterion over the stretch before the fault. The overall verdict stays FAIL.

Not adopted: a lighter process for development runs. Declare-before-apply stays in full.

What stays unchanged:

- **The verdict of a faulted run.** A run with a fault is FAIL overall, with or without a partial result. A partial
  result never passes a reader, a gate or a run.
- **Preregistered limits.** All preregistered limits, tolerances, criteria and run arguments are unchanged:
  - the simulation and wall limits of declared runs, and the endpoint stability (1 s for the dev1 plan);
  - every reader tolerance;
  - complete_v1's limits.

  The only new run limits are the short check's own `-MaxSimS 900` and `-MaxWallS 14400` (section 4). The PLC constants
  strip both limit values, so they do not enter the PLC build.
- **Complete runs.** For a run that writes `result.json`, every reader computes exactly the checks it computed before,
  with the same values. The new fields described below appear only when a reader reads a partial result.
- **Pinned files.** No file pinned by a reference gate hash changes. The capper gate pins `sim/materialflow/capping.py`,
  `sim/materialflow/native_capping.py`, the package profile and the capper plan. The driver
  `sim/materialflow/native_robot_cycle.py` and the readers are recorded only as provenance; no gate pins them. The PLC
  build v3 receipt files do not include them.
- **Files not touched.** `sim/materialflow/dry_plc.py`, `plc/**` and the W4 files (`tests/test_s1_w4_slots.py`,
  `setup/check_s1_w4_slots.py`).

## 2. Partial result: `result_partial.json`

### 2.1 Driver behaviour (`sim/materialflow/native_robot_cycle.py`)

The success path still writes `result.json` last. The fault path (the `except` branch) still writes `failure.json` and
`failure_traceback.txt` exactly as before. **After** those, it writes `result_partial.json`. A fault never produces a
file named `result.json`.

The series wrapper's classification is unchanged: an attempt that writes `failure.json` is final. `result_partial.json`
is written in addition to `failure.json`, never instead of it.

The field assembly is shared by the two paths:

- **Success path.** The fields are evaluated as before. An exception still goes to the fault path.
- **Fault path.** Each field is evaluated on its own. A field whose expression raises is left out and listed under
  `unavailable_fields`, with the exception's `repr`. The fault path does not write `packaging.usda` or `packaging.png`.

The optional field groups are the same as on the success path, under the same switches: surface rest, boundary supply,
scrap-tray exchange, drop recovery, grip-load instruments, feedforward flags and grip hold lock. The side files the
success path writes are also written by the fault path when their group is active: `boundary_removals.json`,
`scrap_tray_exchanges.json` and `forced_release_events.json`. These are the same in-memory lists that the driver already
writes during the run.

The writer is a small pure module, `sim/materialflow/partial_result.py`, so that it can be tested without Isaac. It
refuses the file name `result.json` and refuses to write when `result.json` already exists in the folder.

### 2.2 Schema

`result_partial.json` is one JSON object. It holds every `result.json` field that is computable at the fault, under the
same name and with the same meaning, plus these fields:

| Field | Value |
|---|---|
| `complete` | `false`. Always present; readers refuse a partial file without it. |
| `partial_result_schema` | `"plantarena.m1ea.partial_result.v1"` |
| `fault` | `{error, type, frame, tick, sim_s, failure_file: "failure.json", traceback_file: "failure_traceback.txt"}`. The frame, tick and simulated time are the driver's loop counters when the exception was raised; each is `null` if not yet defined. |
| `last_frame`, `last_sim_s` | The last physics frame started and its simulated time (`frame × dt`), equal to `fault.frame` and `fault.sim_s`. |
| `final_sim_s` | Same as `last_sim_s`. Readers that align stream ends with `final_sim_s` use it as the end of the judged span. |
| `component_expectation_met` | `false` |
| `whole_testbed_qualified` | `false` |
| `unavailable_fields` | `{name: reason}`, for the fields that could not be computed. For a nested field the name is a dotted path (section 5). |
| `recomputed_fields` | Present only in a reconstructed file (section 5): `{name: source}`. |
| `reconstruction` | Present only in a reconstructed file (section 5): the tool, its SHA-256 and its inputs. |

A partial result is marked incomplete in three ways: by its file name, by `complete: false`, and by its schema string.

## 3. Readers

### 3.1 Shared rules (`setup/run_result.py`)

Every revised reader loads its run through `load_run_result(folder)`:

- **`result.json` present.** The run is complete and is read exactly as before.
- **Only `result_partial.json` present.** It must have `complete: false`, the schema string and a `fault` record. The
  run is read as a partial over the judged span.
- **Neither file present.** The reader refuses. It reports `passed: false`, `complete: false` and a reason that quotes
  `failure.json`'s error when that file exists. No criteria are reported.
- **Both files present.** The reader refuses.

The judged span of a partial runs from 0 to `last_sim_s`. Let F be the fault frame (`last_frame`).

**Stream ends.** A stream counts as aligned with the span when its last frame is F-1 or F. In complete_v1, the
handling, outbound and Q502 witnesses end at F-1, and the capper witness rows for F were already written. The macro
trace ends at its last 0.1 s sample at or before F. These two end positions are the only relaxation. Every
row-by-row comparison inside the span is unchanged.

**What a partial reader output adds:**

- `complete: false`
- `fault`: copied from the partial
- `judged_span_s: [0, last_sim_s]`
- `checks`: the criteria judged over the span
- `endpoint_checks`: the criteria that need the run's end. They are reported with their value, which is false or not
  judged, and they never count toward the span.
- `not_judged`: the span criteria whose inputs are unavailable in the partial (section 3.2)
- `span_checks_passed`: true when every judged span criterion is true
- `passed: false`, always

A reader that calls a nested reader uses the nested reader's span verdict for its own criterion in a partial: true,
false, or not judged when any nested criterion was not judged and none failed.

### 3.2 Unavailable fields

A partial loaded by `load_run_result` raises `FieldUnavailable` when a reader asks for a field listed under
`unavailable_fields`. A criterion whose evaluation reaches such a field is reported as not judged, never as true. A
conjunction that is already false before it reaches the field stays false. A missing field that is not declared
unavailable is a reader error, as before.

### 3.3 Per reader: what moves to `endpoint_checks` and how the span is judged

Criteria not named below keep their definitions and are judged over all rows logged before the fault.

**Cycle** (`setup/audit_robot_cycle.py`, with its nested readers):

- **In-flight bodies.** These are bodies the robot handled that were neither exported nor dropped by the fault (none in
  complete_v1). They are excluded from the per-order expectations: the four handoffs, the supported export and the
  outbound stages. Their existing robot handoffs are still expected to follow the declared route, in its order. Only an
  in-flight body's last handoff may be departed and not yet received.
- `original_both_lane_order_set` (span): every handled body comes from the declared set; both lanes A and B are present;
  the dropped bodies are a subset of the handled ones; and the number of robot-handled, non-dropped, non-in-flight
  bodies equals the number of completed receiving orders. The count `completed == order_count - dropped` moves to the
  endpoint check `order_count_reached`.
- `reported_orders_and_actual_exports_agree` (span): the judged bodies equal the supported exports, and an export was
  observed. `component_expectation_met` moves to the endpoint check `component_expectation_met`.
- `canonical_complete_primary_streams` (span): the handling, outbound and Q502 streams are frame-aligned to their common
  end, which is F-1 or F. Capper rows left over after that end are allowed only at frame F, at most one per lane.
- `admitted_not_development_run`: unchanged. It is false by design on `--development-unadmitted` runs.
- **Nested filling reader** (`setup/audit_native_filling.py`): `reported_endpoint` and `no_native_failure` (a faulted run
  has `failure.json` by construction) move to `endpoint_checks`. Its final load-path readback uses the last logged
  sample, as before.
- **Nested packaging reader** (`setup/audit_native_packaging.py`): no criterion moves. Its stream-end equality accepts
  F-1 or F.
- **Nested Q502 reader** (`setup/audit_cycle_q502.py`): `canonical_complete_physics` accepts a stream end at F-1 or F.
  No criterion moves.

**Recording** (`setup/audit_native_recording.py`): no criterion moves. `final_sim_s` is the end of the span. The
requested window is judged as ending at `min(last_sim_s, before_s)`.

**Boundary** (`setup/audit_boundary_sink.py`):

- `run_completed_without_fault` moves to `endpoint_checks`.
- `every_export_shipped_and_every_shipment_exported` (span): every shipment was exported. The exports not yet shipped at
  the fault are listed as `exported_not_shipped_at_fault`. The equality itself moves to the endpoint check
  `every_export_shipped_by_end`.
- The other criteria are judged over the shipments and removals logged before the fault.

**Dry PLC 13a** (`setup/audit_dry_plc_trace.py`):

- The transaction schedule ends at F. The faulting transaction is not logged. The existing allowance of up to three
  missing transactions at the end is unchanged.
- `twin_witness_clean` (span): every logged row is clean, `mismatched` is 0, and the divergence in `dry_plc_summary.json`
  is the fault itself: its frame equals F, and its text is contained in the fault's error. The condition "no divergence
  to the end" moves to the endpoint check `no_divergence_to_end`.

**Gate C 13b** (`setup/gate_c_evidence.py`, `setup/audit_gate_c.py`):

- The evidence tool builds the three evidence parts over the stored streams, as for a complete run. Its `evidence.json`
  adds `complete: false`, `partial_result: true`, `fault` and `judged_span_s`. The end-of-record rule of revision 13b
  applies at the last sample, as before.
- An evidence file with `complete: false` and no `partial_result` (the revision 7 format) is still refused by
  `audit_gate_c`.
- `audit_gate_c` judges G1 to G3 on partial evidence, with no criterion moved, and reports `complete: false` and
  `passed: false`.

**Dose** (`setup/audit_dose_coupling.py`):

- It no longer reads `failure.json` for its result.
- A dose whose filler completion is not in the partial is excluded and listed as `straddling_fault`. Such a dose has
  opened on the wet side; its fill completes after the last logged filler completion.
- `D4_doses_equal_fills_at_least_two` (span): the dose count, minus the straddling doses, equals the completed-fill
  count, and is at least 2 per lane. D5 to D7 are judged over the matched doses.
- D7 is not judged when the dry reported load is unavailable (section 5).

**Filled grip** (`setup/audit_filled_grip.py`):

- Without either result file it now refuses, instead of judging with an empty result.
- `run_complete` and `no_native_failure` move to `endpoint_checks`.
- `lid_contact_instrument_recorded` and `hold_lock_profile_snapshot` are judged from the partial's fields. They are not
  judged when those fields are unavailable.

The other readers in the audit step do not read the result file and are unchanged: the ROS2, job and wet traces, and
`diag_filler_head`.

## 4. Short check (A)

**Order count: 2.** The driver, `CellControl`, the plant PLC generator and the campaign horizon check all admit 1 order.
The cycle reader's `original_both_lane_order_set` needs a body from both lanes, though, so 1 order cannot pass every
reader. The driver's own default `--order-count` is also 2.

**Arguments.** complete_v1's `series.json` arguments, with these changes:

| Argument | complete_v1 | Short check |
|---|---|---|
| `--order-count` | 20 | 2 |
| `--cell-plc-build` | `plc_build_v3` | `plc_build_<Build>_o2` (the probe and PLC build for 2 orders) |
| `--maximum-sim-s` | 3500 | 900 |
| `--maximum-wall-s` | 64800 | 14400 |

All other flags are the same, including `--ros2-arm-velocity-feedforward` and `--development-unadmitted`. A different
order count needs its own probe and build, because the build receipt holds `plan_constants.json`, whose `order_count`
`DryPLCLoop` compares with the manifest. The program text is the same.

**Launcher change** (`setup/launch_m1ea_20261204.ps1`):

- A new parameter `[int]$OrderCount=20` replaces only the literal `'--order-count','20'`.
- When OrderCount is not 20, the probe and build folders get the suffix `_o<OrderCount>`. At the default, every folder
  and argument is as before.

**Wrapper** (`setup/short_check_m1ea.ps1`), with two steps:

- `prepare`: probe and build with `-OrderCount 2`. This is offline and needs no runtime lock.
- `run`: stage, run, audit, restore, then the verdict. The run step takes the runtime lock exactly as the launcher does.

It prints one PASS or FAIL line per reader through `setup/short_check_verdict.py`.

**Pass criteria.** The short check passes only when all of these hold:

1. `result.json` exists, `failure.json` does not, `component_expectation_met` is true, and `component_endpoint` is true.
   Together these mean the last shipment happened and the 1 s endpoint hold was met.
2. Every reader of the audit step passed, with every check true, and none refused. The one declared exception is the
   cycle reader's `admitted_not_development_run`, which is false by design on development runs; the cycle reader passes
   when it is the only false check. `diag_filler_head` has no verdict: it must exit 0 and write its output.
3. With `-Feedforward`, `diag_d3_feedforward` writes its output.

A partial result fails the short check by construction.

**Expected wall time.** About 7,600 to 8,100 s (2.1 to 2.3 h), estimated from complete_v1:

- In complete_v1, B000 shipped at about 624.55 s, so the 2-order endpoint is about 625.6 s, or about 75,070 frames.
- Frame cost was 87.96 ms from 0 to 85 s, 90.32 ms from 85 to 150 s, and about 95 to 98 ms from 150 to 625 s. That gives
  about 7,050 to 7,550 s.
- Startup and shutdown add about 545 s.
- 1 order would have needed about 57,190 frames (5,860 to 6,320 s), but would fail the cycle reader.

**Expected outcome on the current source.** The W4 identity fault of complete_v1 (`unknown_code` 2010 one block-C
transaction after the last shipment) is expected to recur after the second shipment, unless the motion-token fix is
merged first. Catching that within about 2.2 h instead of 11 h is what the short check is for.

## 5. complete_v1 reconstruction (declared before it runs)

complete_v1 predates (B), so it has no `result_partial.json`. A declared tool, `setup/reconstruct_partial_result.py`,
builds one offline.

**Inputs and outputs:**

- It reads the stored attempt folder, read-only.
- It writes only to `outputs/s1_m1ea_20261207_process/complete_v1_partial/` in this worktree. That folder mirrors the
  attempt folder file by file with real directories and hard links (copies when hard links are impossible), plus the
  reconstructed `result_partial.json`. Junctions are not used, because `audit_native_recording` resolves paths.
- The original folder is never written.

**Field sources.** Each field carries its source under `recomputed_fields`.

| Fields | Source |
|---|---|
| `fault`, `last_frame`, `last_sim_s`, `final_sim_s` | `failure.json`'s error and `dry_plc_summary.json`'s divergence: frame 396306, tick 1981530, 3302.55 s |
| `component_expectation_met`, `case`, `whole_testbed_qualified`, `development_unadmitted` | `failure.json` |
| `samples` | The row count of `trace.jsonl.gz` |
| `capper_claims`, `weigh_claims`, `pick_proofs`, `actual_lid_masses_kg`, `actual_body_masses_kg` (from `body_masses_kg`), `body_count`, `lid_ids`, `component_endpoint`, `contents`, `wet` | The last `trace.jsonl.gz` row, at 3302.5 s (frame 396300) |
| `lid_ids` (detail) | The insertion order of `capper[lane].lids` |
| `body_count` (detail) | The length of `body_masses_kg` |
| `handling`, `outbound`, `q502_proof`, `controller` | The checkpoint files the driver wrote in `finally` at the fault |
| `inspection_history`, `inspection_records` | `inspection_history.json`, plus the Q502 checkpoint |
| `supported_exports`, `actual_supported_export_observed` | The last trace row |
| `boundary_removals` | `boundary_removals.json` |
| `physical_retainers` | A replay of `retainer_events.json` (engaged and break events), giving the driver's record format |
| `capper_states` | The last transition per lane in `capper_controller_events.json` |
| `fillers` | `filler_events.json`. `state` is each lane's last transition; `completed` is the items that reached DONE, with their tick. |
| `first_cap_s`, `first_pick_s`, `maximum_balance_kg_kg_J` | `progress.json` at 3302.0 s. These do not change after their first value, or are maxima. |
| `falls`, `overlaps` | `progress.json`. The driver stops on the first fall or overlap, so both are empty before the fault. |
| Flags and switches | The manifest and the series arguments: `scope`, `actual_ROS2_control`, `actual_PLC_*`, `unloaded_robot_path_preflight`, `boundary_sink`, `boundary_backpressure_hold_s`, `grip_load_instruments`, `grip_hold_lock`, `ros2_arm_velocity_feedforward`, `boundary_supply`, `scrap_tray_exchange` |
| `scrap_tray_exchanges` | `[]`. The run had the exchange enabled and wrote no exchange file, which the driver writes at every exchange. |

The interval from the last trace row (3302.5 s) to the fault (3302.55 s) is 6 frames. A sampled field could have
changed in that interval; the reconstruction says so and does not claim otherwise.

Declared unavailable, because the driver held them only in memory:

- `maximum_mass_mirror_pose_change_m`, `mass_updates`
- `maximum_robot_fixture_contact_N`
- `maximum_tool_lid_contact_N`, `lid_floor_contacts`
- `grip_hold_lock_events`
- `physical_items`
- `full_stability_s`
- `factory_ingress_ids`
- `robot`
- `original_assembly_seated_and_retained`
- `boundary_supply_entries`, `boundary_supply_pending`, `boundary_supply_bodies`, `boundary_supply_lids`,
  `boundary_supply_lids_parked`
- `surface_rest_switches`
- `fillers.completed.reported_load_kg`

**Reporting caveats:**

- **Non-independent checks.** A reader cross-check that compares a recomputed field with the stream that produced it is
  not independent. Such checks are listed in the re-read report.
- **Informational endpoint state.** The tool also records the first trace sample of the final run of
  `component_endpoint: true`. It is used for reporting only and judges nothing.

**The re-read.** The revised readers run on the reconstructed folder, one at a time. The gate C readers load the whole
macro trace and run alone, with memory watched. The outputs go to
`outputs/s1_m1ea_20261207_process/complete_v1_partial_readers/`. Small sanitised copies go to
`docs/evidence/s1-m1ea-20261207-process/`. complete_v1's verdict stays FAIL.

## Amendment 1 (7 December 2026, during the complete_v1 re-read)

The re-read found four places where the declared rules were not yet carried out in code. Each was fixed before that
output was used, and the first outputs are kept beside the final ones (`cycle_audit_try1_FieldUnavailable/`,
`cycle_audit_try2_FileNotFound/`). No criterion, bound or tolerance changed.

- **`audit_native_filling` (nested in the cycle reader).** The boundary-sink exit witnesses were read from
  `physical_items`, which a partial result does not have. The reader raised `FieldUnavailable` instead of leaving
  `physical_witness_geometry_and_custody_replay` not judged. The exits are now skipped when `physical_items` is
  unavailable, and that criterion stays not judged (section 3, unavailable inputs).
- **`audit_cycle_q502` (nested in the cycle reader).** With the scrap-tray exchange enabled, the reader opened
  `scrap_tray_exchanges.json`. The driver wrote that file only with `result.json`. A partial result without the file now
  takes the list from its `scrap_tray_exchanges` field. A complete run is read exactly as before.
- **Reconstruction tool.** The tool refused the attempt because of `native_line/result.json`, the line gate's own
  result. Only a top-level `result.json` or `result_partial.json` is now refused.
- **Short-check verdict.** `setup/short_check_verdict.py` looked for `cycle_audit_readback.json`. The audit step writes
  `cycle_audit/readback.json` and `cycle_audit/receipt.json` (`setup/run_frozen_audit.py`); the same applies to the
  recording reader. The verdict now reads those paths, and a test pins them to the launcher's audit step.

Two further fields are unavailable in the reconstruction although the table in section 5 does not list them:
`actual_robot_handling_observed` (its source, `physical_transfers.json`, is not a declared source) and
`boundary_first_dock_full_tick` (driver memory only).