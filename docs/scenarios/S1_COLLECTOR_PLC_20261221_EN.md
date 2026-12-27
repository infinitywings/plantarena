# S1 collector control and waste recovery

21 December 2026 · Four live development runs · PlantArena G1–G3 and G5 in part

**OpenPLC permitted the B packaging path at 32.5 s in the matched case and 38.8 s in the composite recovery case.** The 6.3 s shift persisted after adding two measured inputs to the controller. No package was requested during these trials. These times measure station readiness and do not establish delivery delay.

[Paired IEC readback](../evidence/plantarena-controller-20261221/v2_reader/pair01.json) · [Physical comparison](../evidence/plantarena-controller-20261221/motion_reader/pair01.json) · [Metered reference](../evidence/plantarena-controller-20261221/clock_reader/v2_matched01.json) · [Metered recovery](../evidence/plantarena-controller-20261221/clock_reader/v2_recovery01.json) · [Portable trace results](../evidence/plantarena-controller-20261221/compact01.json)

## Reproduce the joined comparison

From the project root run the following with standard Python 3.12. The [reader](../../setup/verify_collector_pair.py) uses saved data only. No simulator, network, PLC service, Python package install or submitted detector is needed.

```powershell
python -I -S -B setup/verify_collector_pair.py
python -I -S -B tests/test_collector_excerpt.py
```

The included [data](../evidence/plantarena-controller-20261221/capture/index.json) cover the 42 s joined interval. For each arm the extract includes 5,041 rigid frames, 420 switch and transfer receipts, 190 waste intervals, and a preceding PLC image followed by 420 scan records. The wet trajectories match byte for byte. The extract stores the 421 native endpoints shared by the two arms once. The portable reader reconstructs input and output words, dose and pump timing, all 11,760 applied channel values per arm, rigid motion, liquid accounting and arrival of the lower permit. The local full readers additionally verify prior native returns and host timing. The extract alone cannot independently establish live execution.

## Which system ran

The [prior commissioning study](S1_PRIME_COMMISSIONING_20261221_EN.md) found that retained water and upstream dilution made the first B package miss its composition limit. It also identified an interfering gantry post. We retained the screened geometry and the explicitly registered PGS physics scene for this component. We did not change the production scene or its solver.

The [plant program](../../setup/build_collector_source.py) retains the original S1 generation, recipe and dose grant functions, with a separate collector block and three routing states. The controller distinguishes an unassigned head, collector and package. A physical grant to the collector cannot consume a first-package QA position. The compiled plant ran in an isolated OpenPLC runtime. Only its wet channel was exercised. No production package, robot, dry transfer or remote control endpoint participated. The dry logic is compiled but needs separate integrated validation.

The 10 Hz supervisor receives the measured index and park states, the raised outlet, high and low switches, physical quiet, available receiver capacity, pump fault and clear station inputs. The fixture has a fixed raised nozzle and no dry occupant. The WSL worker accepts sensor images. Only the decoded IEC output commands the native wet model. The original dose and recipe twins run as witnesses. Every interval uses the previously observed position and returns the wet increment to the associated 120 Hz right endpoint. Withdrawal changes the vessel mass properties at the same boundary. The [waste model](../../sim/materialflow/startup_waste.py) independently blocks flow without a parked vessel, an available receiver and a healthy pump.

The 350 g operating limit, 25 g/s docking pump, initially dry 10 g suction line, 20 g residual heel, 450 g cutoff on a 500 g vessel and five-second external exchange are engineering assumptions. The waste model uses a metered, homogeneous, adiabatic transfer. It omits detailed pump work, gas displacement, line drainage and evaporation. It is separate from the native CIP waste path. The exchange records an identified sealed vessel at a service boundary. There is no simulated human or robot withdrawal of that vessel.

## What happened at the station

Times are measured from the common wet join at native second 2,931.8. The two arms used the same 420 wet scans, including a shared high-level inhibition from second 2 through second 5. The recovery case added an initial 430 g of marker-free water in the receiving vessel, a suppressed home indication for three scans after 23 s and a pump fault from 30 through 31 s. The composite comparison cannot identify the isolated effect of each condition.

| Milestone | Matched | Recovery |
|---|---:|---:|
| Start collector dose | 5.0 s | 5.0 s |
| Command valve closed | 14.0 s | 14.0 s |
| Complete tail and start return | 20.0 s | 20.0 s |
| First suction | 23.0 s | 23.3 s |
| Receiver at high cutoff | No | 24.5 s |
| Sealed vessel exchanged | None | 29.5 s |
| Pump interruption | None | 30.0–31.0 s |
| First packaging permit | 32.5 s | 38.8 s |
| Margin to the earlier 36.8 s request | 4.3 s | −2.0 s |

The high switch stopped the pump. It stayed off for 50 parked scans, then the first sealed receiver transferred 450 g to named external custody and a verified empty receiver took its place. Pump failure inhibited ten more scans. Drive, flow and package permits are distinct. A present or docked cup alone did not authorize packaging.

| Material destination | Matched | Recovery |
|---|---:|---:|
| Collected, including 6.202 g valve tail | 255.742 g | 255.742 g |
| Removed from cup over 95 strokes | 235.742 g | 235.742 g |
| Retained in cup | 20.000 g | 20.000 g |
| Retained in suction line | 10.000 g | 10.000 g |
| Delivered into waste vessels | 225.742 g | 225.742 g |
| In the active receiving vessel at the end | 225.742 g | 205.742 g |
| Sealed external transfer, including initial stock | 0 g | 450.000 g |

Recovery closes at 685.742 g including opening inventory. The sealed vessel includes all 430 g of starting water plus 20 g of new waste. Double counting that 20 g would inflate loss. The three conserved quantities use kilograms, kilograms of marker and joules of transferred enthalpy. The largest absolute post-join recipient residuals were 1.12 × 10⁻¹⁶ kg, 5.30 × 10⁻²³ kg of marker and 1.46 × 10⁻¹¹ J. Peak native startup residuals were below 1.50 × 10⁻⁸ kg, 1.10 × 10⁻¹³ kg of marker and 0.259 J.

## Why there are two controller builds

The [V1 pair](../evidence/plantarena-controller-20261221/reader/pair01.json) showed nominal recovery. The [isolated compiled block study](../evidence/plantarena-controller-20261221/block_tests/trial02/report.json) also found three issues. One drain command followed by an early low switch could grant clearance at scan 231. A 20 g increase on the supposedly quiet returning head went undetected. On two quiet faults the recipient tag stayed asserted for the fault scan after actuation stopped.

The [second block](../../plc/collector/StartupCollectorV2.st) adds net cup weight from the measured rigid mass and accumulated withdrawal from the suction flow meter. It checks both against the settled head reading and the nominal stroke progression. It keeps separate thresholds of 0.51 g for each single reading and 1.01 g for their sum. It also checks a stable head totalizer during return and drainage. A later valid package can increase the head total after clearance. Because both instruments ultimately describe the same simulated liquid, their agreement cannot establish calibration on real equipment.

[Compiled V2 controls](../evidence/plantarena-controller-20261221/block_v2/trial01/report.json) exercised 62 cases and 12,862 scans including the 38 earlier cases. The original inputs of those cases were retained, with two new indication columns. Both early-low challenges were denied. A non-delivering pump with an early low signal latched code 21. A real first stroke in the fixture followed by early low latched code 23. A quiet-return meter increase latched code 20. All are synthetic control inputs. These checks cannot establish real-fluid behavior.

The V2 matched and recovery acquisitions preserved all returned controller decisions and eight physical files per arm versus V1. Their 420 pairs of indicated values were reconstructed independently. The largest individual measurement residuals were about 0.491 g at the cup and 0.500 g at the pump. A direct zero-tolerance comparison to the float rigid mass would disagree with the ideal low switch after reaching the heel. Keep switch semantics explicit. The [V2 protocol](../../configs/design/s1_collector_join_v2.json) uses measured switches and independent, quantized readings together.

## Evidence strength and unresolved conditions

- Each acquisition contains 29,737 wet controller transactions, 29,738 solver grid advances, eight intermediate returns, 42 s of joined operation and 5,040 rigid physics steps. All 832,636 applied values per acquisition agreed with the decoded control outputs. Every high-resolution host exchange had positive duration. The independent offset check covered all 420 post-join calls in each acquisition. The [matched](../evidence/plantarena-controller-20261221/clock_reader/matched01.json) and [recovery](../evidence/plantarena-controller-20261221/clock_reader/recovery02.json) V1 results are retained.
- The original [wet reader rejection](../evidence/plantarena-controller-20261221/clock_reader/recovery01.json) was an unexpected planned-stop field. The revised reader requires that exact inactive W5 image before reviewing the fluids. The [first V2 reference comparison](../evidence/plantarena-controller-20261221/v2_reader/reference01.json) rejected integer versus JSON string register keys. The [recheck](../evidence/plantarena-controller-20261221/v2_reader/reference02.json) normalizes the key representation. The [initial compiled-block failure](../evidence/plantarena-controller-20261221/block_tests/trial01/failure.json) stays available. All retries used new destinations.
- Both V2 runtime logs repeatedly reported an unavailable diagnostic socket and missing symbols for two Python hooks. The native plugins and plant process ran, all controller handshakes completed and both runtimes exited normally. The callback records do not prove the presence of external telemetry. These are trusted local measurements.
- This development run uses the original 36.8 s B000 request as a timing reference. The previous body started moving at 0.1 s. Holding its departure until collector permission could shift its whole route. A missed reference time does not establish a late shipment or a particular production loss.
- The [planned-stop contract](S1_W5_PLANNED_STOP_20261204_EN.md) preserves in-flight transfers. V2's dry branch can suppress an ongoing filler when stopped. Before integrated use, separate new admission from existing holder authority, mirror the interlock on the dry twin, test all busy phases and the frozen 400 s stop, and bind the full collector images to replay and restart. Validate actual package identity and supported tail custody independently of the recipient tag. The original 56-order verdict remains negative. No production release, sustained capacity, security ranking or whole-plant qualification is granted.
