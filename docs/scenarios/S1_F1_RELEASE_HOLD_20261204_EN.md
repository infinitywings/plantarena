# Goal 2 M1: F1 admission of release-hold plans (F1-RH, 4 December 2026)

The S1 v2 plan (`configs/design/robot_packaging_native_line_hfix_s1_v2.json`) declares W3b's
`native_line.release_hold`. The coupled driver (`sim/materialflow/native_robot_cycle.py`) refuses it
at its F1 source check with "Native line source changed since F1: sim/materialflow/recipe_plc.py".
M1e-a revision 9 ([M1e-a report](S1_M1EA_SMOKE_20261204_EN.md)) admitted W3b's `recipe_plc.py` only
for plans **without** a release hold and left this case to "its own F1 decision". This document is
that decision. It was committed before any code that implements it and before any F1-RH data.

## What F1 is

F1 is the driver's admission of the native wet line (F2 admission in the driver's comment): the
plan's native build, or for an S1 campaign rebuild its qualified build, must have passed a
preregistered native production-and-filling run read by `setup/audit_native_line_filling.py`
(`filling_gate_passed`). For S1 that run is RQ-HFIX DC1 v1 ([RQ-HFIX](WET_HFIX_REQUALIFY_20261130_EN.md)):
`setup/run_native_recipe.py` on `outputs/rq_hfix_20261130/dual_build_v1`, programmes `R1,CIP,R2@2` /
`R2,CIP,R1@60`, both heads of each line filling 1 kg packages with the start-up purge.

The reader judges, on that one run and against a replay reference of its own consumed commands:
transport, receipts, mass/tracer/energy balances, the reference comparison, the protection logic, every
recipe and CIP step (hold, release temperature, delivered mass, delivered share against the controller's
logged charge plan), every package (mass and true stock share within 0.03 of its recipe) and the purges.

The driver then pins the three native-line sources the run executed (`line_channels.py`,
`recipe_plc.py`, `sim/processnet/native_io.py`) to the bytes F1 recorded. The pin exists because the
F1 verdict is a verdict on the commands this controller issues on this plant.

## Does W3b's evidence cover F1 for a release-hold plan?

No. The release hold changes the controller's commands exactly where F1 judges them:

| Release-hold change (`RecipePLC(release_hold=...)`) | F1 criterion affected |
|---|---|
| cool -> release waits while the receiver is not drained; the cooled batch stays in the reactor under cold-jacket control | release temperature, hold/cool windows, step timing, balances and protection over a new command sequence |
| later batches are charged while the previous one is still being filled, planned against the 1.75 kg planning heel instead of the measured heel | delivered share against the logged charge plan |
| the next batch blends with the actual heel at release (heel-compensated blend) | package stock share after each changeover (W3b measured -0.022 / +0.017 on the first package) |

What W3b's acceptance and merge check established, and what it did not:

| W3b evidence | Covers | Does not cover |
|---|---|---|
| PLC/twin parity, `hold` (R2 re-read) and `recorded` variants, 0 differences | the plant PLC's hold equals the twin's, tick by tick | any physics: open loop on recorded rows |
| Item 6, wet-only native run `wet_v1` (Tier B, report only) on `dual_build_v2` | the hold engages and releases natively; package shares within 0.03 | not read by the F1 reader: no balances, no replay reference, no protection audit; on the campaign build, not the F1-qualified build; Python grant and synthetic consumer; raw outputs not retained (`outputs/s1_w3b_20261204/` is absent), so it cannot be re-read |
| Unit tests, regeneration, identity replays | earlier programs and identities unchanged | the release-hold mode on the plant |

Revision 9's argument (the change is opt-in, so without the key the controller is byte-for-byte as
before) does not apply to a plan that sets the key. A declared successor entry keyed to the release-hold
plan, justified by W3b alone, would admit a controller mode that no F1 reader has read.

## Decision

**A release-hold plan is admitted only by an F1 run of its own mode (F1-RH).** No source successor is
declared for release-hold plans.

1. **Mode match.** The F1 run named by `--native-line-gate` must have run the controller in the plan's
   mode: a plan without `native_line.release_hold` needs an F1 run without it (DC1 v1, as today); a plan
   with it needs an F1 run whose plan declares the identical key. Revision 9 is unchanged for plans
   without a release hold: the recorded bytes or the one declared `recipe_plc.py` successor
   (`13282c43...bc15a`).
2. **Release-hold plans.** Additionally:
   - the F1 run's lines (programmes and starts) equal the plan's `native_line.lines`;
   - the gate is the F1-RH gate written by `setup/audit_f1_release_hold.py` below, with
     `release_hold_gate_passed: true` and this declaration;
   - the three pinned sources equal the bytes the F1-RH run recorded (no successor).
3. Everything else in the driver's admission is unchanged: the F1 build must be the plan's admitted
   build (for S1 v2 the qualified build `dual_build_v1`), the build sources, the horizon cover, the S1
   checks and the batch-coupling check.

### What stays refused

- a release-hold plan with DC1 v1 or any F1 run without the release hold (the S1 v2 refusal today, now
  with the reason "needs F1-RH");
- a release-hold plan whose F1-RH gate did not pass, names another declaration, or ran other lines;
- a plan without a release hold presented with an F1-RH gate;
- any change to the three pinned sources after the F1-RH run.

## F1-RH v1: the run (declared before data)

DC1 v1's configuration with two declared differences, on the F1-qualified build of S1 v2:

```
setup/run_native_recipe.py --cip --filling --purge --steady-local SLT-HFIX
  --build outputs/rq_hfix_20261130/dual_build_v1 --input-bridge outputs/wet_native_line_20261029/input_bridge_build_v4
  --line R1,CIP,R2@2 --line R2,CIP,R1@60 --horizon 7150 --tail 30 --wall-seconds 7200
  --release-hold --pace-period-s 450 --pace-hold-dwell-s 30 --output outputs/s1_f1rh_20261204/f1rh_v1
```

1. **Release hold (`--release-hold`).** The runner's controller is `RecipePLC(lines, release_hold=KEY)`
   with W3b's declared key (`sim/materialflow/release_hold.KEY`, equal to S1 v2's). The at-charge
   downstream hold is not set (as in the coupled worker and the plant PLC: `W_Hold := FALSE`). Before
   each scan the runner sets each line's release hold with W3b's condition:
   `RHold_i := Released_i > 0 AND NOT (no buffer discharge open AND line i's filler idle AND public receiver < 0.74775 + 1.0 + 0.25)`.
   "Filler idle" means no head of the line is filling or settling. This is the gate-C clause with both
   heads of the line, because F1 fills with both heads (as DC1 v1 did); S1 maps one head per line.
2. **Paced filling (`--pace-period-s 450 --pace-hold-dwell-s 30`).** Without pacing the first batch is
   filled long before the second batch cools (DC1 v1: both receivers drained before the second charges at 3,420 / 3,600 s; second releases
   at 5,679 / 5,758 s), so the hold would never engage. A line's heads may open a new package (or purge)
   only 450 s after that line's last opening, until the line has been held at its release point for 30 s
   (or has completed a held episode); from then on that line is unpaced. Estimate from DC1 v1's timing:
   12 packages per line before the second release, about 5 kg left in each receiver at the hold, both
   lines released by about 5,900 s and every package done by about 6,800 s, inside the 7,150 s horizon
   (build horizon 7,200 s).

Without `--release-hold` the runner is statement-for-statement as before. The pace options require
`--release-hold`. The run records `release_hold` and `filling_pace` in its `plan.json` and adds
`sim/materialflow/release_hold.py` and `sim/materialflow/f1_release_hold.py` to its source hashes.

Replay reference: `setup/make_replay_reference.py` (package `CPSReplayS1F1RHv1`, plant
`CPSWetHFix.DualFillingLineInputSLT`) and `setup/build_native_io_bounded.py --profile replay-reference
--replay-filling --replay-lines 2`, exactly as for DC1 v1.

## Acceptance criteria

F1-RH v1 passes when both readers pass.

1. **The frozen F1 reader**, `setup/audit_native_line_filling.py`, unchanged:
   `filling_gate_passed: true` (every component above, including package shares within 0.03 after
   each changeover).
2. **The release-hold reader**, `setup/audit_f1_release_hold.py` (new; checks in
   `sim/materialflow/s1_campaign.py` and `sim/materialflow/f1_release_hold.py`):
   `release_hold_gate_passed: true`, which requires every one of:
   - `filling_gate_passed` and `inputs_unchanged` true in the F1 readback, and the readback, the case's
     `plan.json`, `result.json` and `line_res.csv` hashed again now equal to what the readback recorded;
   - the run's plan: `release_hold` equal to S1 v2's key; lines equal to S1 v2's `native_line.lines`;
     build ending in S1 v2's `qualified_build`; `steady_local` `SLT-HFIX`; `cip`, `filling` and `purge`
     true; `filling_pace` declared;
   - the run's recorded hashes of the three pinned sources equal the checked-out files (up to line
     endings);
   - per line, in the controller log: exactly one `release_held` and one `release_hold_released` on
     every recipe batch after the line's first, none on its first; held strictly before released; the
     batch's cool -> release transition at the `release_hold_released` time; the public receiver mass in
     that event below 1.99775 kg; the first batch's charge plan on the measured heel and every later
     one on the 1.75 kg planning heel;
   - per line, physically: the reactor -> buffer transferred mass does not increase (by more than
     1e-9 kg) between `release_held` and `release_hold_released`.
3. **Report only:** each line's held interval and duration, heel at release, and the true stock share of
   the first package from each head after the changeover and its deviation from the recipe share.

A failure is kept. A revision is declared before it is applied and before a rerun (F1-RH v2, ...).

## Launcher

`setup/launch_f1rh_20261204.ps1`, from the main checkout after merge: run, replay reference, F1 reader,
release-hold reader. It dot-sources `setup/runtime_lock.ps1` and holds `Enter-RuntimeLock` for its whole
run (the native wet endpoint on the fixed OPC UA port is a shared resource). Its gate file,
`outputs/s1_f1rh_20261204/f1rh_gate_v1/gate.json`, is the `--native-line-gate` for S1 v2 once it passes.
(Path set when the launcher was written, before any run: the F1 reader owns the fresh folder
`f1rh_audit_v1`, so the release-hold reader writes its own.)

## Implementation (before any F1-RH data)

| File | Change |
|---|---|
| `sim/materialflow/s1_campaign.py` | `check_f1_mode` (the driver's mode check), `f1_release_hold_log` and `check_f1_release_hold_plan` (the reader's checks), `F1_RELEASE_HOLD_DECLARATION`, `F1_PINNED_SOURCES`. `F1_SOURCE_SUCCESSORS` and `f1_source_matches` (revision 9) are unchanged. |
| `sim/materialflow/native_robot_cycle.py` | one call, `s1_campaign.check_f1_mode(plan, f1_plan, line_gate)`, after the build check and before the source pins |
| `sim/materialflow/f1_release_hold.py` (new) | the runner's hold flags and paced filling, and the held-transfer check |
| `setup/run_native_recipe.py` | `--release-hold`, `--pace-period-s`, `--pace-hold-dwell-s` (opt-in) |
| `setup/audit_f1_release_hold.py` (new) | the release-hold reader; writes the gate |
| `tests/test_s1_f1_release_hold.py` (new) | 23 tests: mode check and refusals, revision 9 unchanged, log and plan checks, the hold flags equal `release_hold.update` with both heads of each line mapped, the pacer, the reader end to end on synthetic cases and its gate through `check_f1_mode` |
| `setup/launch_f1rh_20261204.ps1` (new) | the launcher above |

No `plc/` program, generator, frozen identity or recorded F1 run is touched. With the DC1 v1 gate the S1 v2
plan is now refused by the mode check ("needs an F1 run of its own mode (F1-RH ...)") before the source pin
is reached; the dev1 plan (no release hold) is admitted exactly as under revision 9.

## F1-RH v1 result (4 December, read 5 December): failed, on the reference energy limit only

The launcher ran at `56ec70b` (lock acquired after a 256 min wait), every step exit 0: 23 unit tests,
the native run to 6,826.5 s (68 packages), its replay reference, the F1 reader and the release-hold reader.
`f1rh_gate_v1/gate.json`: `release_hold_gate_passed: false`, because `filling_gate_passed: false`.

- **The one failing check.** F1 reader `reference_passed: false`. Maximum energy deviation from the
  replay reference: 5.144 J, against the 5 J limit.
  - Every other reference maximum is inside its limit. Mass 8.2e-6 kg (limit 1e-5), tracer 9.9e-12 kg,
    pressure 0.015 Pa, flow 1.2e-6 kg/s, temperature 4.2e-5 K.
  - Applied commands are identical outside staged ticks (`applied_max_abs` 0). The reference hash and the
    row count match.
- **Every other F1 check passed.** Transport, receipts, mass/tracer/energy balances, protection,
  recipe outcome, packages and purges.
- **Every release-hold check passed.**
  - Hold log evidence and plan match.
  - No reactor -> buffer transfer while held (0.0 kg on both lines).
  - Line 1 was held for 168.3 s, line 2 for 122.4 s.
  - Receiver at release: 1.236 and 1.269 kg.
  - First package after the changeover (report only): -0.016 and +0.012 from the recipe share.
- **Where the excess comes from** (diagnostic, report only, on the stored run).
  - The deviation is a ramp in one 37 s window. It runs from 4,281.8 s, where hot-utility valves
    `applied[26]` and `applied[28]` open on both lines, to 4,319.3 s, where they close.
  - Line 2's filling heads were moving in the same window.
  - Delivered hot-utility heat differs by about 0.01 W out of about 7 kW on each line. Integrated over the
    window, that gives +5.1 J in `hot.storedEnergy` and -3.3 J in `line[2].reactor.energy`. It settles at
    about 1.1 J after the window.
  - Relative to the 1.38e7 J hot store, this is 3.7e-7. Reactor temperatures differ by at most 3.4e-5 K.
  - Native build and replay both use DASSL at tolerance 1e-9.
  - Earlier F1-family runs stayed at or below 0.54 J (DC1 v1 0.31 J, RQ1 v1 0.52 J, CL1 v1 0.54 J). This
    run is the first in which simultaneous filling and hot-utility heating on both lines integrates
    differently between the co-simulated native run and the replay.
- **Classification.** A genuine failure of the preregistered reference criterion, not a reader fault. The
  reader computes exactly what was declared. The result is kept. Nothing in v1 is re-read to a pass, and
  the 5 J limit is not changed for v1.

A report-only replay of the same consumed transactions at tolerance 1e-10
(`outputs/s1_f1rh_20261204/diag_reference_tol1e10_reportonly`, 5 December) was meant to separate
replay-side from native-side integration error. It hit its 7,200 s wall limit without writing a result
(exit -15, no CSV). The 1e-9 reference took under 20 minutes. The diagnostic is inconclusive: the
1e-10 replay ran while smoke_v7 held the CPU, and it was not retried.

### Open decision before v2

Rerunning v1's configuration unchanged is not a v2: the replay is deterministic, so it would
reproduce the same comparison. A v2 needs one of the following, declared before its data:
1. **A scale-aware energy reference limit.** For example, the larger of 5 J and 1e-6 of each compared
   energy channel's magnitude, justified by DASSL tolerance 1e-9 on a 1.4e7 J store. This changes a
   preregistered acceptance limit after a failure, so it goes to the PI. v1 stays failed under the old limit.
2. **A numerical revision with the limit kept.** Tighter tolerance for both the native build and the
   replay. This rebuilds the F1-qualified build (a new identity) and costs far more wall time.

## F1-RH v2 (declared 5 December, before any v2 data): scale-aware energy reference limit

**PI decision (5 December).** The PI chose option 1 above: the energy reference limit becomes scale-aware.
This relaxes a preregistered limit after v1 failed it, and this document says so. v1 stays failed under the
5 J limit. Nothing in v1's record changes.

**Revised criterion (energy only).** For each energy channel *x* that the F1 reader compares with the replay,
the deviation must satisfy

    max_t |live_x(t) - ref_x(t)| <= max(5 J, 1e-6 * max_t |ref_x(t)|)

- **Channel set.** Identical to the frozen F1 reader: every node `.energy`; the hot and cold `storedEnergy`,
  `sourceHeat`, `ambientHeat`, `pumpWork` and `mechanicalExchange`; and each head's `transferredEnthalpy`.
- **Basis.** DASSL relative tolerance 1e-9, accumulated over about 10^5 to 10^6 steps between two runs that
  integrate the same inputs along different step sequences, bounds the relative drift well below 1e-6.
  The 5 J floor keeps the old limit wherever it is the larger one.
- **Unchanged.** Mass, tracer, pressure, flow and temperature limits; identical applied commands outside
  staged ticks; the reference row count and hash; and every other F1 and release-hold criterion.

**Reader.** The frozen F1 reader `setup/audit_native_line_filling.py` stays byte-identical and still runs
first. The new reader `setup/audit_f1_reference_scaled.py` then:
- reads the frozen readback, the case and the reference;
- recomputes only the reference verdict, under the revised energy limit;
- writes a readback carrying every other frozen verdict field unchanged, plus the per-channel energy
  deviations and limits, the frozen readback's hash and its original `filling_gate_passed`.

The release-hold reader reads that readback. Every earlier gate keeps the frozen reader and the 5 J limit.

**v2 run.** `setup/launch_f1rh_v2_20261205.ps1` makes a fresh run of v1's exact configuration under the runtime
lock. It runs, in order: replay reference, frozen F1 reader, scaled-reference reader, release-hold reader.
The gate file is `outputs/s1_f1rh_20261204/f1rh_gate_v2/gate.json`.

**Report only.** The scaled reader is also applied to v1's stored run, before v2 runs, as a rehearsal. It
cannot turn v1 into a pass.

**Rehearsal result (5 December, report only).**
- The scaled reader passes the reference on v1's stored data. The largest deviation-to-limit ratio is
  `line[2].reactor.energy`: 3.33 J against 5 J, a ratio of 0.67. `hot.storedEnergy` is at 5.14 J against
  13.8 J.
- Row count, reference hash and every non-energy maximum pass, as they did under the frozen reader.
- The release-hold reader accepts the scaled readback. Its rehearsal gate file is renamed
  `REHEARSAL_ON_V1_NOT_A_GATE.json`, so it cannot serve as `--native-line-gate`.
- Evidence: `docs/evidence/s1-f1rh-20261204/v2_reader_rehearsal_on_v1_reportonly.json`.
- The v2 gate is the fresh run's own gate file.

## F1-RH v2 result (5 December): passed

The launcher ran at `e5c8873`. It took the runtime lock after waiting 566 min behind smoke_v8 and ran
18:35-18:56. Every step exited 0: unit tests, the fresh native run to 6,826.5 s (68 packages), the replay
reference, the frozen F1 reader, the scaled-reference reader and the release-hold reader.

- **Frozen F1 reader, unchanged, 5 J limit:** `filling_gate_passed: false` again, with the same 5.144 J
  energy maximum. Its readback equals v1's in every field except the input paths and hashes. The native
  run and its replay reproduce exactly, and v1's failure was not chance.
- **Scaled-reference reader:** `reference_passed: true`, `filling_gate_passed: true`.
  - The worst ratio is `line[2].reactor.energy`: 3.33 J against 5 J. `hot.storedEnergy` is 5.14 J
    against 13.8 J.
  - The rows are complete and the reference hash matches.
  - Every non-energy maximum is within its frozen limit.
- **Release-hold reader:** `release_hold_gate_passed: true`. Every check passes, with the same holds
  (168.3 s and 122.4 s), receiver levels at release and zero reactor -> buffer transfer while held.

`outputs/s1_f1rh_20261204/f1rh_gate_v2/gate.json` is the `--native-line-gate` for S1 v2 release-hold
plans. Evidence is in `docs/evidence/s1-f1rh-20261204/` (`*_v2*`).

What this qualifies, and only that: the release-hold controller mode on the native plant, under the F1
reader with the PI-approved scale-aware energy reference limit. The frozen 5 J reader still fails this
configuration, and that is recorded.

## Not claimed

F1-RH qualifies the release-hold controller mode on the native plant under the F1 reader. It is not a
coupled run: no wet or dry PLC, no robot cell, no Isaac. The S1 plant-PLC regeneration, the planned stop
(W5) and every whole-testbed gate stay open.
