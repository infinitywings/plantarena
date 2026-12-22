# Continuous two-cycle rework recovery

22 December 2026 · Isolated OpenModelica process bench · Four closed 7,200 s arms

**The normal arm recovered 1.90314 kg into the instrumented stock tank. Later draws carried material from both lots.** The campaign retained both liquid heels, both 10 g lines, every earlier failure and two non-delivery outcomes. The [full audit](../evidence/plantarena-recovery-20261222/bench04/reviews/all01.json) passed the registered component criteria. This experiment has a measured draw fixture at S102. Actual product usage, shared reactor loads and package custody have separate tests.

## Physical boundaries

The [original phase audit](../research/PHASE_REUSE_AUDIT_20261222_EN.md) found 3 mg of marker already in the old evaporator, without a marker feed. The [new recovery equipment](../../models/materialflow/CPSWetRecovery.mo) opens with 8 kg of 1 ppm liquid in RW103 and zero chemical marker in the prepared evaporator and condenser. A 100 kg S102 stock tank opens at 2 ppm. Those two liquid sources account for the entire 208 mg initial marker. Phase equilibrium uses the Modelica Standard Library's IF97 water model and a passive nonvolatile marker.

E300 and C301 retain the 5 L and 10 L vessels, initial pressures of 20 and 15 kPa, and finite vapor spaces. A pressure-driven steam valve joins them. Liquid drains pass through idealized metering pumps with a 150 kPa head limit, timed drives and a 65% work conversion assumption. The product and stock return lines are separate mixed volumes with 10 g of initial water each. The 4 kg cooling vessel starts with 25 g of water. The condensate and rejected liquid remain in finite, separate receiving inventories. A 100 kPa reference enthalpy is used at the constant-pressure tanks. Pump work and hot, cold and receiver heat transfers enter the energy ledger. The [thermal bench](../../models/materialflow/CPSWetRecoveryBench.mo) has the corresponding physical utility equipment. Both process reactor branches are shut for this study.

The model assumes prepared vacuum, a uniform nonvolatile tracer, ideal mixing inside each vessel and first-order analyzer dynamics. The analyzer models have latency and no fitted measurement bias. There is no experimental equipment calibration, mixture VLE, gas ingress, vacuum startup, seal leakage or pump cavitation validation. Source labels begin at measured liquid extraction from the evaporator, pass through mixed heels and never add to the chemistry or total mass.

## Failures that changed the implementation

- [First compilation](../evidence/plantarena-recovery-20261222/bench01/compile.log) used a reserved name. The corrected model was compiled under a new identity.
- [Second launch](../evidence/plantarena-recovery-20261222/bench02/normal/simulation.log) lacked the generated sparse Jacobian file. Its header-only output has no physical interpretation. The launcher now verifies the file in each fresh run folder.
- [Original control](../evidence/plantarena-recovery-20261222/bench03/normal/interrupted.json) hit the 900 s wall timeout during concentration. The original 12,605,195 bytes include 9,063 complete rows through 1,770.8 s and a 398-byte incomplete final row. It receives no zero-yield or completion credit. The [bounded reconstruction](../evidence/plantarena-recovery-20261222/bench04/reviews/v1_interrupted.json) observed 1,112 threshold crossings at 1.06 kg and a 200.2 s first charge.
- The [revised protocol](../../configs/design/recovery_control_v2.json) uses integer scan numbers, a 1.16 kg start and a 1.02 kg stop at the extraction pump, and a 7,200 s wall ceiling. At [the same prefix](../evidence/plantarena-recovery-20261222/bench04/reviews/v2_1770_8_a.json) there were 15 crossings of the old threshold and 14 extraction commands changing state. The 75.9 g difference in collected liquid largely remained inside the condenser. No runtime speedup is inferred. The [first reader mismatch](../evidence/plantarena-recovery-20261222/bench04/reviews/v2_250_a.json) was retained when the reader moved to integer scan logic.

## Four outcomes under the same measurement policy

The [gate](../../configs/design/recovery_gate_v1.json) fixes 200 ms controller scans and 7,200 simulation seconds per trial. The [build](../evidence/plantarena-recovery-20261222/bench04/build.json) was shared. Each trial had 36,259 printed rows at 36,001 observation times. The reader checked every row and all scan numbers. The extra 258 same-clock observations per run do not earn extra samples.

| Arm | Max solver step | Accepted kg | Condensate collected kg | Drawn kg | Closing S102 kg | Maximum global energy residual | Wall seconds |
|---|---:|---:|---:|---:|---:|---:|---:|
| Normal | 100 ms | 1.90314 | 3.29120 | 18 | 83.90314 | 0.456 J | 4,043.9 |
| Refined | 50 ms | 1.90314 | 3.29120 | 18 | 83.90314 | 0.278 J | 3,958.9 |
| Full stock | 100 ms | 0 | 1.97600 | 0 | 100 | 0.218 J | 3,987.1 |
| Unheated | 100 ms | 0 | 0 | 18 | 82 | 0.165 J | 3,878.6 |

Maximum absolute global mass and marker errors across the four runs were 3.39 × 10⁻⁸ kg and 1.33 × 10⁻¹⁷ kg. Both utility water inventories stayed constant. All 15 normal and refined transitions occurred at the same scan. The accepted total differed by 2.16 × 10⁻¹² kg. Elapsed time includes concurrent workloads and is a resource record only.

With no stock headroom, 0.663 kg remained in B302. No subsequent batch started. With heating withheld, the first charge remained in concentration. Neither arm had any admitted flow. These are separate protected observations under fixed conditions. Neither establishes recovery after a blockage clears.

## Follow the liquid, including the heel

First feed began at 200 s, second feed at 2,640.8 s. The first admission window contained 559.2 g at a mass-weighted 1.97676 ppm and the second contained 1,343.94 g at 2.01516 ppm. The second cycle finished at 4,440.6 s. Accepted liquid did not exceed 305.5 K in the recorded rows. Separate rejected stock totaled 57.66 g. At the end E300 still held 337.47 g liquid, C301 held 1,083.67 g liquid, and B302 held 48.60 g.

| Normal arm | Origin 1 | Origin 2 |
|---|---:|---:|
| Pumped from E300 | 638.000 g | 1,346.400 g |
| Admitted to S102 across both windows | 592.685 g | 1,277.905 g |
| Recovered origin present in later draws | 70.918 g | 85.285 g |
| Remaining in S102 at 7,200 s | 521.767 g | 1,192.620 g |

Window and origin totals differ because each physical line and B302 retains material. In the first window 529.631 g of the 559.2 g entered with the first label. A further 63.054 g of the first label crossed in the second window. Assigning the entire second window to lot two would overstate its use. Of the 18 kg withdrawn, only 156.204 g carried these two origin tags. A passive marker alone cannot answer this question.

## Independent checks

The [property reader](../../setup/check_recovery_properties.py) first tests IAPWS reference points, then reconstructs saturated water, vapor and metal energy using the separate pinned iapws 1.5.5 implementation. Maximum combined drum discrepancy was 0.000115 J and 4.56 × 10⁻¹⁵ kg across [normal](../evidence/plantarena-recovery-20261222/bench04/reviews/normal_prop_full01.json), [refined](../evidence/plantarena-recovery-20261222/bench04/reviews/refined_prop_full01.json), [full](../evidence/plantarena-recovery-20261222/bench04/reviews/full_prop_full01.json) and [unheated](../evidence/plantarena-recovery-20261222/bench04/reviews/unheated_prop_full01.json). At 793 admitted-flow observations apiece, the projected IF97 to linear-water interface differed by at most 0.02264 K. The two arms with zero accepted flow have no bridge-temperature verdict. These tests verify numerical and property consistency within the selected abstractions.

## Verify without installing a simulator

Use Python 3.12 from the project root. Keep the external archive digest and four acquisition receipts separate from the data. The [portable archive](../evidence/plantarena-recovery-20261222/bench04/portable/bench04-01.zip) includes original chemistry and thermodynamic readings plus the frozen policy and failure references. The [portable review](../evidence/plantarena-recovery-20261222/bench04/portable/review-01.json) independently recomputes mass, energy, chemical marker, origin, transitions and refinement. The separate IF97 implementation and original compiled artifacts remain research-host dependencies.

~~~powershell
$folder = 'docs/evidence/plantarena-recovery-20261222/bench04/portable'
$arguments = @(
    '--build-sha256', '0cdd185197ee3559b6d1caa1b0ded378dd3fe51e30aa2bd6241863ca5a5dbd02',
    '--receipt', 'normal', '95f42fcfac3876333d14ad9e124248a353a912ae1e7bbfe03b7e72becaec5f65',
    '--receipt', 'refined', '93f27d52561ea253162af172e8445e70bf927ae83ef2402f49b4e9582e3bed2d',
    '--receipt', 'full', 'd21f7a9bc7d6132f0e528e85c1b217b4a55e7121495cc6ccabc1a8115e82a21c',
    '--receipt', 'unheated', 'c77dda8b0b555dc1af65fc19354ec05e47db7e4b317f4d14853dc5931796cd8c'
)
python -I -S -B setup/archive_recovery_bench.py review @arguments --archive "$folder/bench04-01.zip" --archive-sha256 92bfb57ec2aba55909098337ab8bbae1d8efd5403b2dd91ac90ac085f7d5acb4 --output repeat01.json
~~~

Choose a new output basename for another review. The [connected line check](RECOVERED_PLANT_CONNECTION_20261222_EN.md) uses a different, coupled physical plant. Its 300 s result cannot substitute for this test or establish the later destination of either phase lot in an actual physical package.
