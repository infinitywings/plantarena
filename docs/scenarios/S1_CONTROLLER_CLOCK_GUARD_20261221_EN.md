# S1 controller timing and loaded pickup

21 December 2026 · Development evidence for G2 and G3

**The local controller guard detected all three deliberate clock omissions. A real, simulated load moved from PICK_A to Q502 under the same timing checks.** The [original factory verdict](../../outputs/s1_speed_20261213/optimized/campaign/readers02/verdict.json) remains negative. These local experiments did not exercise the production PLC bridge, the entire robot cycle or upstream fluid processing.

## What the guard certifies

At 120 Hz a simulation step must have the next physics index, a matching articulation target before and after the app update, a controller-state message stamped at the previous step and a clock publication at the current step. This one-step phase was measured in [the earlier experiment](S1_DIAGNOSTICS_V2_20261220_EN.md). Every control output must match the measured post-step target and reference within 10⁻⁶ rad. Pre-step continuity is exact. The guard checks the six-joint order, finite vectors, a time grid tolerance under 2 ns and a fixed two-second evidence deadline for each physics step.

An external process appends raw ROS2 observations. The [guard](../../sim/materialflow/controller_clock.py) checks them before crediting the sample and allowing the next step. It never writes a target or advances physics to repair an observation gap. It records offsets into the raw observer log and latches the first refused step. Waiting for evidence can change wall scheduling. A missing observation or refusal is an invalid evaluation prefix, not a physical safety claim. The [independent reader](../../setup/audit_s1_barrier.py) reconstructs coverage, stamps, references, target readbacks, sample offsets and rejected horizons.

## Historical and fresh checks

The [preregistered local protocol](../../outputs/s1_clock_guard_20261221/PROTOCOL.md) was applied to the four earlier streams. [Historical replay](../../outputs/s1_clock_guard_20261221/history.json) found the first stale state at frame 4,015 in the reference preparation tail, although the arm was stationary. The optimized normal stream was complete. Both prior intervention streams would have been stopped at 1,081. Subsequent archived rows retain diagnostic value only.

| Fresh run | Physical samples | Credited | Result |
|---|---:|---:|---|
| [Reference compute](../../outputs/s1_clock_guard_20261221/reference01_guard01.json) | 7,322 | 7,322 | Complete |
| [Optimized compute](../../outputs/s1_clock_guard_20261221/optimized01_guard01.json) | 7,322 | 7,322 | Complete |
| [Reference, missing update](../../outputs/s1_clock_guard_20261221/clock_reference01_guard01.json) | 1,081 | 1,080 | Clock timeout |
| [Optimized, missing update](../../outputs/s1_clock_guard_20261221/clock_optimized01_guard01.json) | 1,081 | 1,080 | Clock timeout |
| [Prepared load](../../outputs/s1_clock_guard_20261221/loaded01_guard01.json) | 7,116 | 7,116 | Q502 support confirmed |
| [Jaw closing inhibited](../../outputs/s1_clock_guard_20261221/no_close01_guard01.json) | 2,634 | 2,634 | No custody transfer |
| [Missing update under load](../../outputs/s1_clock_guard_20261221/loaded_clock01_guard01.json) | 3,348 | 3,347 | Clock timeout |

Each normal unloaded arm executed six archived jobs with 3,846 submitted points plus six preparation motions. The two command digests and capper geometry digests matched. The largest target error was 1.192 × 10⁻⁷ rad. Median waits for observer evidence were 0.0839 and 0.0769 ms respectively. The observer cannot guarantee a future clock will reach the controller. It can detect stale, missing or mismatched evidence. These runs establish neither a zero failure rate nor the exact historical cause.

## Loaded contact and negative controls

The [loaded protocol](../../outputs/s1_clock_guard_20261221/LOADED_PROTOCOL.md) starts from a prepared package. [Measured input](../../outputs/s1_clock_guard_20261221/payload.json) derives from the original label A016 and lid LA015, original poses at frame 592,104 and 1.002513 kg of metered contents. The rigid-shell model uses density 994.561383 kg/m³ at its last physical update. The external calibration package starts at rest. It has a separate lid with the nominal breakable closure. There is no joint between the tool and the payload and no post-start pose assignment. The local controller sees the prior scale claim only after a measured 0.5 s of stable pickup support. The arm starts from HOME and replans locally.

[Independent contact reconstruction](../../outputs/s1_clock_guard_20261221/loaded01_load01.json) traced departure at frame 2,995, robot custody at 3,647 and Q502 custody at 5,664. Nine actions completed. In 59.3 simulated seconds the body rose 145.016 mm, with 14.095 µm maximum relative slip over 1,622 free-carry frames. The [existing grip reader](../../outputs/s1_clock_guard_20261221/loaded01_legacy_grip.json) independently passed 270 complete six-frame blocks. No tool contact with the lid was observed. At the end the controller waited for inspection, with Q502 supporting the unit. No inspection or export is claimed.

With the [jaws held open](../../outputs/s1_clock_guard_20261221/no_close01_load01.json), the closing request remained active over 151 rows without lifting the body or granting robot custody. At the [loaded clock refusal](../../outputs/s1_clock_guard_20261221/loaded_clock01_load01.json) the package was actually supported by the jaws, 14.800 mm above the deck and still in transit. The last six samples showed at least 11.08 N vertical reaction. The first refused sample stayed in the logs. There were no later samples or delivery credit.

## Reproduction

Use fresh output paths in PowerShell from the checkout. Run one native process at a time. Each invocation takes the existing exclusive runtime lock. Negative clock trials are supposed to return a nonzero acquisition exit and preserve their failure and refusal records. A guard audit requires a separate fresh output path.

```powershell
$py='C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
$cases='outputs/s1_diagnostics_20261220/cases'
$root='outputs/s1_guard_repeat'
& $py -B setup/s1_replay_guard.py outputs/s1_diagnostics_20261220 outputs/fresh_history.json
& ./setup/launch_s1_guard.ps1 -Cases $cases -OutputDir "$root/normal" -Arm optimized
& $py -B setup/audit_s1_barrier.py "$root/normal" $cases "$root/normal_clock.json"
& ./setup/launch_s1_guard.ps1 -Cases $cases -OutputDir "$root/pick" -Arm optimized -Loaded
& $py -B setup/audit_s1_barrier.py "$root/pick" $cases "$root/pick_clock.json"
& $py -B setup/audit_s1_guard_loaded.py "$root/pick" --output "$root/pick_physical.json"
```

For the reference compute path use `-Arm reference` in an unloaded run. Use `-TimingTest` to reproduce the declared missing-update control in the isolated rig. For loaded controls use either `-Loaded -NoClose` with the physical reader or `-Loaded -TimingTest` with [the independent rejected-prefix reader](../../setup/audit_s1_loaded_refusal.py). These tests require the frozen S1 case files and underlying loaded archive. The [test log](../../outputs/s1_clock_guard_20261221/tests02.log) records 261 tests and 20 subtests.

## Remaining integration work

Use a distinct short commissioning revision to check the real PLC job bridge, camera rendering, Q502 proof and outbound receiving under the same controller timing rule. The native recorder can issue extra render-only app updates at fixed simulation time. Account for them explicitly and never excuse a second controller update or an unscheduled physics step. Preserve all source pins and the original failed receipts. No full campaign, formal detector ranking or plant-wide admission is authorized by this local evidence.
