# Connecting stock recovery and the two wet lines

22 December 2026 · Development hardware model · 300 seconds of coupled operation

**A single OpenModelica process ran the two recipe lines, a finite rework source, evaporation and condensation.** The corrected run matched all 3,001 instrument publications to solver outputs. The independent reader checked 1,501 recovery scans and 11 command changes. Both reactors were still preparing their first charges. No recovery had yet reached the stock tank and no product had reached a nozzle. The [longer nozzle experiment](RECOVERY_ORIGINS_20261222_EN.md) used separate commissioned stock pulses.

## Interfaces and observation rights

The [joint model](../../models/materialflow/CPSRecoveredPlant.mo) connects E300 heating to branch 3 of the hot loop, C301 to cold branch 3, and B302 to cold branch 5. Each reactor uses its original pair of branch ports. Cold branch 4 remains closed and unwetted. Two extra cold jackets add 1 kg of water and two wall heat stores. The hot and cold systems open at 41.5 and 32.5 kg respectively. Thermal expansion of the utility water is outside the model.

The recovery pump sends only physically accepted mass, specific enthalpy, nonvolatile marker and both provenance fractions to a new S102 port. Measured tank mass gates headroom. Inlet pressure feeds back into required pump head. The [regenerated overlay](../../setup/generate_origin_medium.py) has the original control payload. The [build](../evidence/plantarena-recovery-20261222/joint/build/bundle.json) binds the source copies, compiler, runtime members and contract. The solver reported 12,584 equations and 12,584 variables. Its warnings include pressure-state choices, equality tests in the existing epoch logic, pump unit annotations and tiny negative numerical values. These warnings are retained.

A Python soft controller runs the existing recipe, dosing and release-hold rules. The [contract](../evidence/plantarena-recovery-20261222/joint/build/contract.json) names 28 command inputs, 618 observed channels and the 20 values passed to the recipe supervisor. The supervisor receives level, concentration and temperature instrumentation plus nozzle totalizers. The added 230 audit fields stay outside its view. The embedded recovery controller makes its own decisions every 200 ms against instrument states. The wet supervisor scans at 100 ms. No phase origin or private grade is an input to either production policy.

## A timestamp alone did not establish readiness

The [first connection](../evidence/plantarena-recovery-20261222/joint/live01/review.json) exposed an ordering issue. At time zero, the control server accepted reads before the solver had published its first physical update. Four initial booleans disagreed with every solver row at zero. The second line's reactor high, temperature high and receiver low flags were true instead of false. The recovery diversion flag was false instead of true. The first native step still reported time zero. At that event the four flags matched the solver output. This isolates the public-read boundary without assigning a cause inside the server implementation.

The [revised launcher](../../setup/run_recovered_plant.py) records the provisional values, requests one real zero-time publication and refuses any advance or public change before admitting a sample. It never writes a plant state. A changed real value, prior transaction or skipped zero event stops the trial. The first recipe request remains at 0.1 s. The initial observations are [preserved](../evidence/plantarena-recovery-20261222/joint/live02/initialization.json) in both versions.

| Check | First read | After publication barrier |
|---|---:|---:|
| Recorded observation times | 3,001 | 3,001 |
| Wet instrument rows inconsistent with solver | 1 | 0 |
| Controller-visible changes | 0 | 0 |
| Low-level update returns | 4,454 | 4,454 |
| Solver rows | 5,975 | 5,975 |
| Command changes | 11 | 11 |

The two full solver CSV files had the same SHA-256, as did both controller histories, progress records and final results. All 3,000 later instrument rows matched byte for byte across runs. The original instrument stream remains failed.

An [earlier reader](../evidence/plantarena-recovery-20261222/joint/live01/first_readback.json) required each command's first observation at the following grid point. Three commands were already visible during a same-time event on the way to that point. The [corrected reader](../../setup/audit_recovered_plant.py) checks the first raw frame, its exact reported consumption and observation times, the requested endpoint and every applied word. The three early publications were for the 60.0, 121.6 and 253.6 s writes. The change preserves the initial disagreement.

## What the run establishes

The [second readback](../evidence/plantarena-recovery-20261222/joint/live02/phase_review.json) covered all solver publications including 14 intermediate rows. Every credited sample matched a raw observation on the same time grid. The separate [scan reader](../../setup/review_recovery_heat.py) follows every encoded 200 ms phase edge and keeps same-time observations. The rework charge began on scan 1,000. Concentration began at 242.6 s. At 300 s, rework had decreased from 8 kg to 5.961054 kg, and the two stock meters had taken 6.964515 and 12.815478 kg. S102 held 80.220007 kg. Phase pressure reached 11.361 kPa. The vapor transfer and subsequent material return require longer observation.

The [balance reader](../../setup/recovered_balance.py) reconstructs 46 wet inventories, steam and liquid in both drums, both retained discharge lines, receiver and waste tanks, all four nozzle meters, pump work, utility and metal energy. Internal transfers cancel only at the global boundary. The maximum mass, tracer and energy residuals were 5.33 × 10⁻⁸ kg, 4.13 × 10⁻¹⁶ kg and 0.8292 J. The frozen limits were 10⁻⁶ kg, 10⁻¹¹ kg and 2 J. The collector and dry robot are outside this liquid test.

## Reproduce the measurements

Use the [checkout reader](../../setup/read_connection_recordings.py) from the project root with Python 3.12. It verifies both original instrument histories, the common native result file, all public and private samples, the clock and the balance. The [compact file](../evidence/plantarena-recovery-20261222/joint/connection.zip) stores the common CSV tail only once. It preserves the original erroneous first row. Reconstructing each complete CSV must reproduce its separate original receipt.

~~~powershell
python -I -S -B setup/read_connection_recordings.py
~~~

The full research-host audit also checks transaction requests, applied controls and the first reported observation of every command. It requires the original local owner logs and binary manifest.

~~~powershell
python -I -S -B setup/audit_recovered_plant.py live02 --receipt bc562d558a14ab4b4538b54c0b8499fd046401481fe0cc94fea66aae5af9c9bd
~~~

The [next stage](../../configs/design/recovery_wet_control_v1.json) extends this operating point to shared heat use. A branch command or a positive cumulative meter at one instant cannot prove concurrent heating. Require positive heat increments and measured flow at both interval ends, plus observed vapor transport and liquid condensation. Physical collection and the multi-cycle production test have additional obligations.
