# Why B000 misses the startup composition limit

21 December 2026 · S1 release rehearsal · Independent offline diagnosis

**Two effects jointly account for the miss.** The first R2 batch reached the receiver at 58.93036% stock equivalent, below its 60% target but inside the 57–63% candidate range. Its dosing hose still held 35.08190 g of effectively tracer-free water. Filling that hose with product reduced B000 by another 2.05571 percentage points, to **56.87465%**. The measured quantity passed the candidate mass limit. The same hose was already primed for B001, which received 58.93036%.

The fractions refer to the simulated stock marker divided by the declared stock concentration of 2 × 10⁻⁶. They do not establish chemical purity or safety. The [guarded short trial](../../outputs/s1_release_20261221/trial01/short/qa01.json) demonstrated segregation. B000 left the mechanical GOOD route for external QA slot 1. A000 failed its weak closure and went to REJECT. **Zero units received customer release.** Neither the physical grade nor the controller was changed here.

## Evidence and definitions

The [offline reader](../../setup/analyze_s1_startup_heel.py) checked 29 pinned files, including the native Modelica sources, generated plant program, previous 56-order run and the QA trial's independently archived input digests. It joined 13,584 packet events to successive wet outlet totalizers, reconstructed 14 grants and checked their item and batch attribution. The reader checked every filled unit against its mass and tracer ledger. It does not import the simulator or a production controller.

- [Result JSON](../../outputs/plantarena_diag_20261221/heel/attribution.json) contains all four startup windows, per-stage balances, packet washout, original dispositions and archive comparisons. [Focused tests](../../tests/test_s1_startup_heel.py) include wrong charge words, crossed lanes, changed labels, missing or duplicated grants, incorrect energy, volume and tracer ledgers, and a falsely reported release. [All 21 passed](../../outputs/plantarena_diag_20261221/heel/tests01.log).
- The [QA trial folder](../../outputs/s1_release_20261221/trial01/short/run01/attempt_1) contains the primary records. Its wet CSV, join file, packet ledger and filler events each have the same digest as the [older mixed short case](../../outputs/s1_speed_20261213/optimized/short/run01/attempt_1). The wet CSV also matches the [earlier 56-order acquisition](../../outputs/s1_speed_20261213/optimized/campaign/run02/attempt_1) byte for byte through wet tick 30,783. That run's four startup recipient ledgers are identical. These are consistency checks on a shared startup, not independent samples. The [56-order negative verdict](../../outputs/s1_speed_20261213/optimized/campaign/readers02/verdict.json) remains unchanged.
- The [product reader](../../setup/s1_product_readback.py) uses 1.00 ± 0.02 kg and ±0.03 absolute stock share. Unit identity follows the dry fill command and wet grant, with the batch taken from the PLC's release count. A feeds from line 1 head A and starts with R1. B feeds from line 2 head B and starts with R2. Preparation may already be in CIP when the preceding product is dispensed. Assigning the recipe from the instantaneous preparation phase would mislabel both packages.

## Why the first units differ

| Unit | Recipe target | Measured kg | Receiver before dose | Measured package | Margin above lower limit | Mechanical result |
|---|---:|---:|---:|---:|---:|---|
| A000 | 30% | 1.006522 | 29.41904% | 28.39365% | +1.39365 pp | Closure reject |
| A001 | 30% | 1.004500 | 29.41904% | 29.41904% | +2.41904 pp | Work in process |
| B000 | 60% | 1.005680 | 58.93036% | 56.87465% | −0.12535 pp | Intact, held by QA |
| B001 | 60% | 1.005835 | 58.93036% | 58.93036% | +1.93036 pp | Work in process |

The same initial water mass causes roughly twice the absolute percentage-point loss on the higher-concentration B lane. A000's composition passed despite its mechanical fault. Among the 14 fills in this short run, only B000 missed the candidate grade limits. A001 and B001 were not shipped in this trial.

### The controller compensates the vessel heels

The [actual generated Structured Text](../../outputs/s1_release_20261221/trial01/short/build/plant_gc/PlantControl.st), lines 1947–1959 and 4891–4896, computes the charge from measured buffer and receiver mass. The [recipe twin](../../sim/materialflow/recipe_plc.py), lines 157–176, exposes the same terms. At the first charge, both downstream vessels hold 1 kg of water. The controller assumes zero stock in their combined 2 kg heel. Its planned delivered mass is the recipe batch plus the measured reactor heel minus 1.8 kg in mixing and 1 kg in the reactor. It sets the planned reactor share to the target plus the difference from the assumed heel share times the ratio of downstream heel to planned delivery. The separate 1.75 kg planning assumption applies only after the first release.

| First-charge quantity | Line 1 / A | Line 2 / B |
|---|---:|---:|
| Native charge time, s | 2.0 | 60.0 |
| Recipe batch, kg | 20 | 18 |
| Planned delivered mass, kg | 18.2 | 16.2 |
| Planned reactor stock share | 33.29670% | 67.40741% |
| Commanded stock mass, kg | 6.99231 | 12.80741 |
| Actual reactor share at release | 32.81651% | 66.58518% |
| Actual mass leaving reactor for buffer, kg | 18.27240 | 16.29617 |
| Buffer mass still present before first fill, kg | 0.49527 | 0.49057 |
| Receiver before first fill, kg | 19.77726 | 17.80574 |

For B the mix inventory, including pump and line volumes, began at 1.60565 kg. By the release transition at 2,469.0 s, the stock feed delivered 12.81548 kg of liquid but only 12.79042 kg of stock equivalent. The mixed heel retained 1.77493 kg at 70.31241% share. The reactor then held 17.27654 kg at 66.58518%. These are observed masses and marker inventories. They explain why the initial recipe calculation does not exactly predict the receiver concentration.

### Signed decomposition

Each entry below is an inventory identity in percentage points. The two columns use different denominators and should **not** be added together. The first column is normalized to the full reactor at its release transition. The second is normalized to the receiver immediately before dosing. Effects of changing a control parameter cannot be inferred by changing one entry in isolation.

| Reactor relative to its 67.40741% plan | pp | Receiver relative to its 60% recipe | pp |
|---|---:|---|---:|
| Actual stock feed mass minus target | +0.04674 | Actual reactor composition | −0.75252 |
| Marker shortfall in stock feed | −0.14504 | Actual mass released minus plan | +0.04001 |
| Stock retained in mixing vs planned heel | −0.20063 | Stock retained in residual buffer | −0.17033 |
| Stock retained en route to reactor | −0.22467 | Stock retained en route to buffer | −0.09368 |
| Actual reactor mass vs planned mass | −0.29862 | Stock retained en route to receiver | −0.09312 |
| **Total** | **−0.82223** | **Total** | **−1.06964** |

The reader calculates the small additional marker and release-share residuals as well. For each control volume it adds input transfers, subtracts output transfers, and subtracts changes in retained inventories. The largest absolute mass and tracer residuals across these startup stages were below 6 × 10⁻⁹ kg and 5 × 10⁻¹⁴ kg. Energy is checked separately for the receiver and both heads. The upstream decomposition uses only mass and marker because the jacket and recirculation pump exchange energy.

### The dose displaces the water in a retained line

The executable model is [CPSWetHFix.DualFillingLineInputSLT](../../models/materialflow/CPSWetHFix.mo), inheriting [CPSWetThermalSLM](../../models/materialflow/CPSWetThermalSLM.mo). The current head is defined in [CPSWetThermal.mo](../../models/materialflow/CPSWetThermal.mo), lines 123–148, with [CPSWetSmoothCheck.MeteredPipe](../../models/materialflow/CPSWetSmoothCheck.mo), lines 8–47. The [retained pipe](../../models/materialflow/CPSWetProduction.mo), lines 41–83, has two dynamic cells, an 8 mm bore and 0.70 m length for a 0.60 m drop. Its geometric volume is about 35.19 mL. Both cells start with zero marker. The drive uses a 0.2 s time constant, and outlet mass, tracer and enthalpy use separate integrals. The geometry and starting inventory agree at the recorded initial temperature.

The PLC joined the dry process at native time 2,931.8 s. The B receiver then held 17.80249 kg at 58.92904%. The receiver continued changing slightly after the command closed. At the first wet grant, tick 29,686 or 2,968.6 s, its stock share was 58.93036%. The B hose still held 35.08190 g with essentially zero marker. The first measured increment reached the package at 36.9 coupled seconds. At 72.4 s the dry command changed from FILL to TAIL after the filtered scale crossed the 0.99 kg cutoff. Another 6.15435 g and 889.00 J entered B000 after that change. The last increment above 10⁻¹⁰ kg ended at 75.8 s. The controller marked the unit complete at 76.2 s. Smaller increments are retained in the package account.

| B cumulative outlet mass | Coupled time | Marker share of that 100 ms packet | Relative to upstream |
|---:|---:|---:|---:|
| 0.593 g | 36.9 s | 0.01103% | 0.0187% |
| 36.965 g | 38.3 s | 35.40141% | 60.0733% |
| 71.021 g | 39.5 s | 53.40025% | 90.6159% |
| 102.218 g | 40.6 s | 57.66651% | 97.8553% |
| 201.403 g | 44.1 s | 58.92233% | 99.9864% |
| 252.371 g | 45.9 s | 58.92982% | 99.9991% |

A packet average is different from a whole-package average. The [native worker](../../sim/materialflow/native_line_worker.py), lines 288–298, labels the receiver's instantaneous marker fraction as `nozzleFraction`. That value does not measure the first liquid leaving the head. The reader uses differences of `transferredTracer` and `transferredMass` and the actual recipient packets.

Let M denote metered mass, ΔH the change in retained mass, ΔT the change in retained tracer and s the measured pre-flow receiver share. With constant feed composition over this dose, the predicted share is **[s × (M + ΔH) − ΔT / (2 × 10⁻⁶)] / M**. The inferred inlet share from actual inventories agrees with s within 5 × 10⁻¹² for B000. The retained line ended at 34.99665 g and gained 4.12473 × 10⁻⁸ kg of marker. The independent reconstruction predicts 56.87464562% and agrees with the final package fraction to within 10⁻¹⁰. The mass difference between the meter window and all package receipts was under 2.5 × 10⁻¹⁰ kg for B000. Receiver plus both heads closed to within 1.4 × 10⁻¹³ kg of mass, 4.0 × 10⁻¹⁹ kg of marker and 1.5 × 10⁻⁶ J of energy after 106.814 J of recorded mechanical exchange.

## What can change without mislabelling the evidence

Under a full-displacement sensitivity calculation, holding mass and source composition fixed, the B dose with a fully product-primed head would be 58.93036%. With the measured initial water but exactly 60% upstream it would be 57.90697%. Both exceed 57%. With both observed effects the package falls short. The observed dose could tolerate only 32.943 g of initial marker-free water at the measured receiver share. At the low allowable package mass of 0.98 kg the allowance falls to 32.101 g. Compensating by dose size alone would need approximately 1.071 kg, beyond the upper limit. These are conditional bounds, without measurement uncertainty, valve dynamics or a new simulation.

- **Current defensible behavior.** Keep the first unit of each released batch segregated. Mechanical GOOD, confirmed removal, QA custody and customer certification remain distinct. B000's additional 10 s dock hold ended in QA receipt at 644.95 s. It cannot change the already sealed contents. There is no assay. No private marker value should be supplied to the controller or detector.
- **Existing positive and negative controls.** The same v2 build's [unpurged wet-only summary](../evidence/s1-w3b-20261204/dev_wet_trial_summary.json) retained a failed B package at 56.85728%. Its [priming revision](../evidence/s1-w3b-20261204/wet_v1_summary.json) delivered an actual 258.573 g purge at 50.93498% and then a 997.204 g unit at 58.93035%. Both recorded summary digests were recomputed. These summaries use a synthetic consumer and a different cadence. They are not additional dry-package trials. The [W3b design](S1_W3B_PER_BATCH_JOIN_20261204_EN.md) and [native worker](../../sim/materialflow/native_line_worker.py) show why enabling the earlier wet-only option is insufficient. The coupled cell has no purge cup or receiver drain. A purge affects unmixed hose contents and cannot undo a mixed receiver heel.
- **Engineering alternative.** A 7 mm bore at the same length would reduce the geometric mass estimate to 26.86 g at the starting density. At 0.98 kg and the same upstream concentration the ideal displacement estimate is 57.32%. A smaller bore changes the hydraulic resistance, duration, tail and mass. The candidate needs new physical qualification. No change to bore, stock target or controller has been made.

## Smallest prospective experiment

First test a dedicated, finite startup collection vessel in a wet-only slice. Reuse the synthetic consumer pattern in [run_s1_w3b_wet.py](../../setup/run_s1_w3b_wet.py), with one metered head per line and the same first-batch plan. Predeclare a matched unprimed reference and a primed B-head case. Keep A unchanged as the shared-resource control. Reproduce the actual baseline first two package requests and 100 ms sample clock, stock, pressure, head conditions and tail. In the case only, request the existing nominal 0.25 kg priming pulse before the first B package. Count every outlet increment, including its tail, in a separate finite collection ledger. Enforce physical capacity, recipient presence and clearance before moving on. Use a missing or full collection vessel as a protection control. Never prime by changing the initial concentration or deleting packets.

Stop after two settled B packages and matched A observations. Require traceable mass, tracer and declared energy in product, piping, recipient and waste, actual post-valve tail, time to first conforming unit, remaining receiver inventory, and all ordinary grade criteria at the original thresholds. Preserve solver or dose failures. Freeze measurement uncertainty and report sensitivity to hose inventory and receiver share before proposing a setpoint. The 0.25 kg choice is an existing wet-only control, not an optimized disposal quantity. If the wet slice passes, the next stage needs a real cup or diverter, level/position feedback, no-container protection, PLC handshakes, custody and independent assay. A quality policy cannot grant customer release on arithmetic alone.

## Reproduction

From the checkout, with Python 3.12 and a fresh output name under the diagnostic directory, run the following commands. They read existing archives only. The script refuses an existing output file and does not launch a native simulation.

```powershell
$python = 'C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
& $python -B setup/analyze_s1_startup_heel.py --output outputs/plantarena_diag_20261221/heel/recheck.json
& $python -B -m pytest -q -p no:cacheprovider tests/test_s1_startup_heel.py
```
