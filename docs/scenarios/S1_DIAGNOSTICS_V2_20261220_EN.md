# S1 timing and production verification, version 2

20 December 2026 · PlantArena · Offline diagnostics and unloaded robot tests

**Decision. Keep the 56-order run out of benchmark scoring.** Its [original verdict](../../outputs/s1_speed_20261213/optimized/campaign/readers02/verdict.json) stays negative. This study explains why two timing criteria and two process criteria need different interpretations. ROS2 still has a reproducible command hold, and B000 is still off specification. There was no new whole-plant acquisition.

## What was measured

The [protocol](../../outputs/s1_diagnostics_20261220/PROTOCOL.md) covers six real motion requests. The local UR10 ran in Isaac Sim with PhysX on CPU, the same controller settings, an external ROS2 action client, six joint position commands, the original velocity feedforward, a 30-frame lead and a 120 Hz physics clock. Positioning motions brought the unloaded arm to each trajectory's first point. We replayed the original job points at new start times. The full PLC, motion planner, attached tool, product, contacts with the load and absolute campaign timestamps are outside this test. The two capper modes replayed CPU calculations on 347 recorded dual-lane samples. We checked computed geometry against the archived result. The probe does not re-create live joint break forces or feed commands into a plant.

[Job extraction](../../outputs/s1_diagnostics_20261220/cases/history.json) matched all 3,846 selected points in each historical series to its own recorded reference. Only PICK_CLEAR:A000 had bitwise identical points across the two series. It held the previous command at index 41 in the interrupted series, and passed at the same index in the complete series. This rules out the submitted point sequence alone as a sufficient explanation.

## Timing results

| Local condition | Measured steps | Held targets | Missing clock stamps | Controller stamps older than expected |
|---|---:|---:|---:|---:|
| Normal, reference | 7,322 | 0 | 0 | 7 during a stationary setup tail |
| Normal, optimized | 7,322 | 0 | 0 | 0 |
| Timing intervention, reference | 7,322 | 3 | 3 | 3 |
| Timing intervention, optimized | 7,322 | 4 | 3 | 4 |

All 48 action requests, including positioning, completed successfully. The [normal pair](../../outputs/s1_diagnostics_20261220/native_pair.json) produced the same command digest, including velocity feedforward and sample selection. The largest target error was 1.1915 × 10⁻⁷ rad against 10⁻⁶ rad. Measured joint position and commanded position have distinct meanings. Tracking error is not the target-interface error.

After the normal pair, we declared a separate [timing intervention](../../outputs/s1_diagnostics_20261220/CLOCK_PROTOCOL.md). For each historical incident we omitted one Kit app update immediately before the selected point in the local scene. Physics still advanced by exactly one step per frame. No submitted point changed. Both implementations held the preceding target at the same three indices and recovered in one frame. The [timing pair](../../outputs/s1_diagnostics_20261220/clock_pair.json) retained every extra deviation.

| Original acquisition | Frame | Motion | Zero-based index | Peak absolute error in rad |
|---|---:|---|---:|---:|
| Interrupted | 21,821 | PICK_CLEAR:A000 | 41 | 0.000050163 |
| Complete | 592,246 | PICK_HOVER:A016 | 112 | 0.001079296 |
| Complete | 641,706 | U_OUT_HOVER:unload:A017 | 18 | 0.000071053 |
| Extra event in the optimized intervention | 2,273 local | PICK_CLEAR:A001 | 212 | 0.000655457 |

The optimized intervention **failed the exact-event-set criterion** because of the fourth event. At that point there was no scheduled omission. The passive observer did receive clock 2,272. The controller repeated stamp 2,271 and the physical target held at step 2,273. The target was within tolerance again at 2,274. The run had other deliberately omitted updates and concurrent offline processing. One such event cannot establish a capper effect or estimate a natural failure rate.

### What the time stamps mean

The observer received one controller-state message per measured physics step in each of the four completed runs, including duplicate timestamps. Within this local stack the normal controller update for step *f* published stamp *f − 1* and an output for step *f*. We checked the order against the post-step target on every step. Across 29,288 state messages the largest difference between the controller output and the submitted point indexed by its stamp plus one was below 8.35 × 10⁻¹⁰ rad. A temporal gap can therefore occur even while a command is consistent with its older clock. The target was already stale immediately after the physics step, before the following app update. Static commands can hide the effect. The [alignment reader](../../outputs/s1_diagnostics_20261220/timing1.json) scores stale timestamps separately from target differences.

A missed app update was **sufficient** in this setup. Its effects include clock publication and other Kit work. Nothing here proves a missed update in the original campaign. The original client observed time once per six physics steps, with no controller timestamps. [Historical callback spans](../../outputs/s1_diagnostics_20261220/historical_timing.json) enclosing the three errors lasted 0.919, 0.941 and 0.978 wall seconds, compared with local medians of 0.429, 0.540 and 0.545. These post-hoc comparisons include scheduling and transport. Many similarly long spans had no such error.

The first local attempt failed before its first motion due to a ROS message type support DLL mismatch. Its [failure record](../../outputs/s1_diagnostics_20261220/reference01/failure.json) remains intact. The passive observer was moved to the motion client's separate Pixi runtime. The normal probe source was snapshotted before adding the timing intervention.

## What changes in the process reader

Run the [v2 reader](../../setup/s1_readback_v2.py) independently of the frozen readers. It rejects incomplete data, retains the original result and failure labels, and always outputs `admitted=false`. No physical threshold was relaxed. Semantic results were identical between the [baseline short](../../outputs/s1_diagnostics_20261220/baseline1.json) and [optimized short](../../outputs/s1_diagnostics_20261220/optimized1.json). The [full mixed readback](../../outputs/s1_diagnostics_20261220/long1.json) preserves five failed lines.

| Frozen criterion | v2 observation | Meaning |
|---|---|---|
| Cycle mass properties | 89,696 scans, 179,392 packet events, 25,068 property updates, 5,381,760 body checks. Maximum mass, center and inertia errors were 8.94 × 10⁻⁸ kg, 9.32 × 10⁻¹⁰ m and 3.50 × 10⁻¹⁰ kg m² or less. | Geometry follows the last physical mass update. Applying the current nozzle density to every older unit changes its predicted geometry. This tests the native update law only. |
| ROS2 commands | Two target deviations in the completed run. | Retain the original failure. The local experiment supplies a regression mechanism. |
| D3 feed request | A waited 196.0 s and B waited 280.4 s during release and discharge. | Report 4,764 deferred scans and preserve request latency. Each wait needs an observed cause. |
| G3 physical response | All 120 grant transitions had measured response in the first available 100 ms interval. | Measure request-to-grant and grant-to-flow separately. An observed first-interval response does not prove zero physical latency. |
| Joint stop | Production was held for 300 s. Downstream motion occurred in 1,285 of 6,000 dry scans. | Production hold passed. The separate strict quiet check failed. A017 and B017 were already downstream. B017 crossed the export plane during hold. Both shipped during the hold. |

The stop reader checks every observed outbound mask against transfer release and receipt windows. It requires physical receiving evidence before the hold and prevents a new order, feed, or wet operation during the hold. Unknown or incomplete downstream transfers fail closed. The strict quiet measure refers to recorded transport, export and dispatch, not mechanical safety certification. Both lines had 3,000 held wet samples. The 119,015 wet samples stayed within the same mass, tracer, energy and utility water bounds. The original restart receipt covered 276,490 dry and 84,615 wet transactions.

## B000 and the release decision

The measured stock fraction immediately upstream before flow was 58.930359%. The head retained 35.0819 g of essentially tracer-free liquid. The line inventory gained 4.12473 × 10⁻⁸ kg of tracer during B000 filling. Computing feed mass as outlet mass plus the change in retained mass, multiplying by upstream concentration and subtracting retained tracer gain predicts 56.874646%. The fraction error relative to the packet ledger was below 10⁻¹⁰. The observed 1.005680 kg met the weight criterion. The stock share missed the 57% lower limit by 0.125354 percentage points. Startup A000 met its composition criterion but failed closure.

- Preserve the original 54 conforming shipments, one closure rejection and one off-spec shipment routed GOOD. Do not count B000 retrospectively as conforming.
- For development, quarantine the first B unit pending an independent quality measurement. A real release gate needs a declared sensor or assay, a hold location and traceable disposition. The evaluator-only tracer ledger must remain outside the controller and participant views.
- The [offline partition](../../outputs/s1_diagnostics_20261220/startup1.json) found nine historical cutoffs meeting both weight and concentration. Diverting the first three significant samples through 37.1 s removes 4.10043 g, about 431.56 J and 3.9121 × 10⁻¹¹ kg tracer. The arithmetic remainder is 1.001579 kg at 57.105535%. This is a small margin and a post-hoc estimate. The recorded valve, scale and shutoff trajectory would change under real diversion. No purge actuator, tank or refill was simulated. Do not adopt a 0.3 s purge from this test.

## Reproduction

From the repository root, use the existing robot-platform Python runtime, an available Isaac Sim installation, ROS2 and an unused experiment directory under outputs. Use the existing isolated runtime lock through the wrapper. Run the following commands in PowerShell with fresh names.

```powershell
$py='C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
$source='outputs/s1_speed_20261213'
$new='outputs/s1_local_repeat'
& $py -B setup/s1_local_cases.py $source "$new/cases"
foreach ($mode in 'reference','optimized') {
    & ./setup/launch_s1_window.ps1 -Cases "$new/cases" -OutputDir "$new/$mode" -Arm $mode
}
foreach ($mode in 'reference','optimized') {
    & ./setup/launch_s1_window.ps1 -Cases "$new/cases" -OutputDir "$new/${mode}_clock" -Arm $mode -TimingTest
}
& $py -B setup/audit_s1_local.py "$new/cases" "$new/reference" "$new/optimized" "$new/normal.json"
& $py -B setup/audit_s1_local.py "$new/cases" "$new/reference_clock" "$new/optimized_clock" "$new/clock.json"
& $py -B setup/s1_timing_readback.py $new "$new/timing.json" reference optimized reference_clock optimized_clock
$campaign="$source/optimized/campaign"
& $py -B setup/s1_readback_v2.py "$campaign/run02/attempt_1" "$campaign/readers02" "$new/long.json"
& $py -B setup/s1_startup_grade.py "$campaign/run02/attempt_1" "$campaign/readers02" "$new/startup.json"
& $py -B -m pytest -q tests/test_s1_diagnostics_v2.py
```

The [test log](../../outputs/s1_diagnostics_20261220/tests02.log) covers 217 tests and 20 subtests, including mutated geometry, absent or unexplained authorization, missing flow, invalid drainage, repeated state stamps, missing state evidence and stationary holds. The PowerShell convenience wrapper was added after acquisition. The four runs used the same lock and Python launcher directly.

## Next experiment

Test an explicit controller-clock synchronization check in the local harness. Require a fresh controller update and verify each applied target before crediting a step. If synchronization is lost, retain the trace as invalid. Do not silently rewrite the target, advance extra physics steps or use a fixed wall delay as proof. Apply the same budget to both modes and include stationary, active and loaded motions before reconsidering an entire campaign.
