# Commissioning the S1 startup collector

21 December 2026 · Development component tests · Existing integrated release verdict remains negative

**A measured 255.742 g startup diversion removed the first B dose's composition failure in the paired wet simulation.** The proposed collector would intersect the original gantry. An isolated moving cup clears the revised layout, but the first Isaac Sim tests exposed two separate motion measurement problems. The evidence below keeps the wet and mechanical conclusions separate.

## A controlled change to the wet source

The [startup analysis](S1_STARTUP_DILUTION_20261221_EN.md) reconstructed 13,584 transfers and 14 grants from the original guarded QA trial. The B receiver was already 1.06964 percentage points below the 60% target. Its first discharge displaced 35.082 g of retained water. The two effects together made B000 fail. [Archived independent calculation](../evidence/plantarena-diagnostic-20261221/heel/attribution.json)

The [protocol](../../configs/design/s1_wet_startup_prime_v1.json) holds the original four package request windows fixed. Both arms use the same native dual OpenModelica plant, R1 and R2 programmes, shared utilities and Python grant twin. The only altered input among 28 applied channels was line 2 head B for 90 consecutive 100 ms intervals. Each arm produced 30,821 native grid rows including time zero. A separate reader verified 30,820 post-initial grid returns and nine additional solver returns per arm. The original packages here are simulated recipients identified by the original request windows. The dry cell was absent.

| Original request | Reference kg | With diversion kg | Reference stock share | With diversion share |
|---|---:|---:|---:|---:|
| A000 | 1.006522 | 1.006522 | 28.39365% | 28.39365% |
| A001 | 1.004500 | 1.004500 | 29.41904% | 29.41904% |
| B000 | 1.005680 | 1.002835 | 56.87465% | 58.93035% |
| B001 | 1.005835 | 1.003055 | 58.93036% | 58.93036% |

The original criteria remained 0.98–1.02 kg, 27–33% for R1 and 57–63% for R2. All four primed-arm doses remained inside the candidate limits under the declared ±1 g and ±0.25 percentage point stress. Those are assumed bounds. An evaluator uses the synthetic marker for these calculations. No controller receives the marker and no laboratory assay was performed.

At 5.0 s after joining the dry clock, a finite B collector began receiving liquid. The initial two seconds of simulated missing-cup input and three seconds of high-switch input produced only numerical residuals. The meter reached 0.250 kg at 14.0 s. At that point the integrated mass was 249.540 g. Over the following six seconds the closing valve delivered another 6.202 g. The resulting 255.742 g includes 2.600719 × 10⁻⁷ kg of marker and 35,555.77 J of transferred enthalpy. The 350 g operating capacity retained 94.258 g of margin. At the end of the comparison the receiver held 15.544194 kg versus 15.794312 kg in the reference. The two smaller B doses offset 5.625 g of the collector draw.

Across the two arms the largest absolute residuals were 2.45 × 10⁻⁸ kg of material, 1.10 × 10⁻¹³ kg of marker and 0.412 J of energy. All were below the original thresholds. [Final independent review](../evidence/plantarena-diagnostic-20261221/priming01/audit02.json) · [First review](../evidence/plantarena-diagnostic-20261221/priming01/audit01.json). In the first review a local name collision overwrote the solver summary in the output. The second review restores that field. The original acquisition, packet balances and grade decisions agree.

## Could the collector physically fit?

The archived S1 scene includes a B gantry upright at Y = −1.01 m. Its appearance-only geometry penetrates the parked cup floor by 52 × 52 × 2 mm. It carries no collider. Checking the exported scene in addition to the physics contacts caught this conflict.

The [clearance screen](../evidence/plantarena-diagnostic-20261221/clearance/screen02/report.json) moved the upright and its foot to Y = −1.18 m, extended the crossmember by 170 mm and included a rail, plate and bracket. The proposed geometry was compared with 1,570 local USD shapes and 6,792 archived dry samples. With a 2 mm deduction the smallest outlet-to-rim clearance was 12.65 mm, roller-to-cup clearance was 53 mm and guide-to-package clearance was about 28 mm. The [earlier screen](../evidence/plantarena-diagnostic-20261221/clearance/screen01/report.json) had a sign error in the reported first-contact coordinate. The per-sample clearance file was unchanged.

The first B package reaches the cup's swept X range at 32.3 s in the archive. A cup still moving past the lowered nozzle at 36.5 s could hit it. Use both permissives. Keep the nozzle raised throughout carriage motion. Require a fresh parked indication before lowering it. A delay must hold the incoming work. This screen assumes the cup parked at 23 s and uses 100 ms samples. It cannot rule out impacts between samples or qualify a moving robot arm.

## Why checkpoints alone missed a clock error

The [isolated carriage](../../setup/run_s1_prime_carriage.py) used a 270 mm force-driven slide, hollow 120 g vessel, five vessel colliders, a prismatic plate/guide interface, stationary raised nozzle and open rollers. The plate is a massless support interface. At each of 150 recorded wet intervals the driver updated the body's mass, centre and inertia without assigning a pose. There was no measurable position jump. The [first trajectory](../evidence/plantarena-diagnostic-20261221/carriage_review/audit01.json) reached its end stops, yet integration of reported velocity missed 36.308 mm outbound and 18.109 mm on the loaded return.

All [four initial variants](../evidence/plantarena-diagnostic-20261221/carriage_review/variants01.json) failed the independent velocity criteria. The two PGS runs integrated to about 135 mm for 270 mm of travel. A separate [clock crossover](../evidence/plantarena-diagnostic-20261221/carriage_review/clocks01.json) captured the physical pre-step and post-step callbacks in addition to the manager's reported time. All loaded variants shared the original station hardware. The tests used the same recorded wet trace.

| Initialization, solver and drive | Registered scene clocks | Callback rate | Worst travel error from trapezoidal velocity | Disposition |
|---|---:|---:|---:|---|
| Full-layer import, PGS, position | 0 | 60 Hz | 135.000 mm | Reject |
| Fresh scene, PGS, position | 1 | 120 Hz | 0.0012 mm | Component checks passed |
| Fresh scene, TGS, position | 1 | 120 Hz | 36.308 mm | Reject velocity |
| Fresh scene, TGS, position and velocity | 1 | 120 Hz | 36.313 mm | Reject velocity |

The two PGS paths exported byte-identical physics scenes. After full-layer import the manager listed zero scenes and its step query fell back to 1/60 s. Both callbacks agreed with that value, although the reported timeline advanced at 1/120 s. Copying only the World subtree and creating the scene explicitly restored one registered 120 Hz clock. With this registration, TGS still reproduced the original trajectory exactly, including the velocity discrepancy. The velocity target alone did not fix it. The data distinguish the scene registration error from a solver-dependent measurement discrepancy. They do not identify a universal correction for TGS.

Only the isolated component uses the fresh PGS configuration. Its worst step speed disagreement was 7.12 × 10⁻⁶ m/s. Quasi-static headroom with the measured load is 19.54 mm under the observed acceleration. The corresponding estimate at a hypothetical 350 g is 9.53 mm. These estimates omit waves, impact, hose forces and spillage. The production solver and the existing S1 qualification thresholds were kept intact.

## What the historical plant trace can tell us

A [separate prefix review](../evidence/plantarena-diagnostic-20261221/motion_review/review01.json) examined the original 56-order campaign. The S1 driver builds a fresh stage. It logged manager time and one manual step per frame, but the archive has neither raw physics callback durations nor a scene registry snapshot. The belt and static support checks do not suggest a uniform factor-of-two error in the observed windows.

Some joint velocity channels are incompatible with the displacement history. During B000's one-second proof, the actual encoder rate met the 1 mm/s criterion in all 21 PLC images. Substituting the solver's relative velocity would meet it in zero. All 121 raw pull readings remained within the existing force band. The emitter used the encoder. Keep the historical decisions and require a channel-specific check wherever speed is used as evidence. This bounded review cannot certify the remaining frames, license a global solver switch or reconstruct missing callbacks.

## Live component loop

The [live test](../../setup/run_s1_live_prime.py) started a new OpenModelica worker from the original physical state. It joined after both first batches released at native time 2,931.8 s. A 10 Hz supervisor sampled the measured 120 Hz carriage pose and speed, checked the raised outlet and the reported mass totalizer, then requested a wet step. Every twelfth physics frame received the integrated wet mass, marker and enthalpy at the interval's right endpoint. Force-driven motion and measured load determined the carriage state for the next request. A 30-scan high indication was scripted. The other position indications came from the simulated body.

The cup reached the indexed switch at 1.8 s. The controller requested liquid from 5.0 to 14.0 s and held the cup under the raised nozzle through 20.0 s. The carriage moved home and reached the park switch at 22.6 s. The first lower permit was issued at 23.0 s. At the 24 s horizon the liquid remained in the parked vessel. There was no automatic reset or deletion. This test did not lower the nozzle, exchange or empty the cup, process the following packages, or run the original plant PLC or ROS2 arm.

The [first strict review](../evidence/plantarena-diagnostic-20261221/live_review/review01.json) stopped at a timing error. The [expanded first-run review](../evidence/plantarena-diagnostic-20261221/live_review/review02.json) confirmed the physical chain, 2,881 frames and 240 wet steps, but retained the negative timing verdict. The Windows clock used GetTickCount64 with a nominal resolution of 15.625 ms. Twelve exchanges had identical start and end stamps and 39 appeared shorter than the corresponding wet work. A fixed cross-host offset could not satisfy all intervals. Allowing one clock tick made the observations compatible in a sensitivity test. It does not certify the timing of that run.

The [instrumented repeat](../evidence/plantarena-diagnostic-20261221/live_review/hr01.json) kept the original timer and added a separate monotonic QueryPerformanceCounter reading around each exchange. This recorded one initialization, 240 advances and one close in order. All had positive duration. The advances took 9.692 to 383.895 ms each and fit the independently recorded WSL execution intervals with a single constant clock offset. No scaling or resolution allowance was applied to this verdict. The original coarse timer still recorded 30 zero-width advances in this run.

The wet CSV, station receipts, scene, clock metadata and all physical frames were byte-identical to the prior live run. The new native owner completed 29,558 grid steps and eight intermediate returns. Independent maximum absolute residuals were 1.49 × 10⁻⁸ kg of material, 1.10 × 10⁻¹³ kg of marker and 0.259 J of energy. The measured final rigid mass was 375.742 g including the 120 g empty vessel. The native shutdown returned zero. Both live logs include redundant close notices after the session had already closed. This exercise demonstrates synchronization and controlled receipt for one head. It does not establish hard real-time scheduling. The second acquisition took 349.75 s of wall time, including 321.96 s of preparation.

## Verify the joined trace without either simulator

Use Python 3.12 from the repository root. These commands need only the standard library and the checked-in [joined evidence](../evidence/plantarena-diagnostic-20261221/live02/). They read compressed measurements directly. No detector or simulator runs.

```powershell
python -I -S -B setup/verify_prime_excerpt.py
python -I -S -B tests/test_prime_excerpt.py
```

The [compact reader](../../setup/verify_prime_excerpt.py) checks 241 native grid endpoints, 2,881 rigid frames, 240 scan receipts, both physical callbacks per step, all 150 wet transfers, final load, available margin and RPC timing. It recomputes balance from the start of the joined segment and verifies the reported time offset using a 240-row extract of owner intervals. The [small receipt](../evidence/plantarena-diagnostic-20261221/live_review/compact01.json) is a reproducible subset. Full pre-join stock history, raw solver events and original clock log extraction remain local. The full review requires those files. The included negative tests cover a missing endpoint or frame, reordered traces, altered controls, missing physical presence and changed transfer receipts.

## Reproduction and next decision

Reproduction on the evidence host needs the pinned H-fix build, original PLC and receiving records, the existing isolated WSL OpenModelica runtime, local Pixi Isaac environment and the original study paths. Each reader writes a fresh file. A complete comparison of the old and new records reads the original local outputs as well as the new data. Compact evidence includes the [original isolated USD](../evidence/plantarena-diagnostic-20261221/carriage01/scene.usda) and the [fresh PGS export](../evidence/plantarena-diagnostic-20261221/clocks01/fresh_PGS_position/scene.usda). An exported stage alone does not reproduce a live simulation or establish clock registration.

```powershell
$py='C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
$d='outputs/plantarena_diag_20261221'
& $py -B setup/analyze_s1_startup_heel.py --output "$d/heel/new.json"
& $py -B setup/audit_s1_startup_prime.py "$d/priming01" --output "$d/new-pair.json"
& $py -B setup/audit_prime_carriage.py "$d/carriage01" --output "$d/carriage_review/new.json"
& $py -B setup/audit_carriage_variants.py "$d/variants01" --output "$d/carriage_review/new-variants.json"
& $py -B setup/audit_carriage_clocks.py "$d/clocks01" --output "$d/carriage_review/new-clocks.json"
& $py -B setup/s1_motion_channel_review.py --output "$d/motion_review/new.json"
& $py -B setup/audit_live_prime_hr.py "$d/live02" --output "$d/live_review/new-hr.json"
```

The [paired wet launcher](../../setup/launch_s1_wet_prime.ps1) and [live repeat launcher](../../setup/launch_s1_live_prime_hr.ps1) each accept a new relative directory under outputs with `-OutputDir`. They hold an exclusive native runtime lock. Preserve the historical folder names used as comparison inputs. The [earlier live reader](../../setup/audit_live_prime.py) should return a negative strict verdict for the original acquisition. Its negative result stays in the denominator.

The next integrated experiment must keep the actual dry feedback, preserve package and lid identities and stop the incoming lane on a missing home confirmation. Follow cup custody through supported removal or metered emptying, including a full waste destination and a failed removal. Recheck grade at changeover and verify an independent assay before allowing customer release. Requalify the pressure, contact and measurement interfaces under the production solver. Neither the original 56-order result nor the QA disposition changes here.
