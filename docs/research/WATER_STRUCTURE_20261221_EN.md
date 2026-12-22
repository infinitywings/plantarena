# A typed reserve connection for the guarded water testbed

21 December 2026 · Local development acquisition · [Frozen comparison](../evidence/plantarena-controller-20261221/structure/freeze.json) · [Acquisition status](../evidence/plantarena-controller-20261221/structure/acquisition.json) · [File inventory](../evidence/plantarena-controller-20261221/structure/receipt.json)

**A single declared pipe endpoint now changes the compiled hydraulic path.** The two supported placements use the same one-pump, one-customer storage system. The downstream build reproduces the earlier native data. The upstream build directs reserve water through the modeled filter resistance. Independent pressure and service validation remains necessary. These acquisitions carry no operational qualification, customer release or formal ranking.

## Engineering question

The brief names customer demand and storage but leaves the reserve tie-in unspecified. If a reserve is available at low head, does its location relative to the filter change the supply path while the primary pump is off and after it restarts? This is a hydraulic question. The filter is represented by resistance only. There is no modeled contaminant, treatment efficiency or water quality claim.

| Placement | Reserve route | Pump discharge junction balance |
| --- | --- | --- |
| [Downstream graph](../evidence/plantarena-controller-20261221/structure/litres_downstream/graph.json) | RESERVE → RESERVE_PIPE → MANIFOLD | Filter flow equals pump flow |
| [Upstream graph](../evidence/plantarena-controller-20261221/structure/litres_upstream/graph.json) | RESERVE → RESERVE_PIPE → PUMP_OUT → FILTER → MANIFOLD | Filter flow equals the sum of pump and reserve flows |

The main route remains SOURCE → PUMP → PUMP_OUT → FILTER → MANIFOLD → OUTLET → CUSTOMER. At the manifold, the guarded inlet feeds the tank through ENTRY and CV_IN. The checked RETURN pipe independently supplies the manifold. The inlet closes near 3.8 m and reopens below 3.5 m. The reserve check valve is retained. Nominal arrows specify intended connectivity. Native flow sign and support for that direction require separate checks.

The [compiler](../../sim/profile_demo/water_structure.py) accepts one approved guarded input and an explicit upstream or downstream attachment. The original dev5 request, decimal quantity and plan are preserved in input.json. The organizer records its structural completion separately in graph.json. The compiler reads typed reservoir, tank, junction, customer, pump, pipe, filter and one-way-pipe descriptors and writes the WNTR network. It also projects the selected topology onto the evaluation profile. An upstream junction gets two distinct material inputs and one discharge. The old direct backup port on the manifold is removed. The public inventory channel and the judge's private flow channels remain separate.

The compiler rejects duplicate slots, missing or self-connected endpoints, reversed sources, broken fill or draw paths, unexpected filter bypasses, unsupported check valves, non-SI or inconsistent units, altered instrument roles, changed schedules and out-of-catalogue settings. It checks directed reachability and validates the projected ports, subsystem coverage and JSON schema. It requires one graph per reviewed request. A brief that constrains a reserve, tee or branch needs further review. The pilot cannot infer an arbitrary piping diagram.

## Evidence design

The [pilot](../../sim/profile_demo/water_structure_pilot.py) froze the six cells, input descriptors, executable and detector digests, original evidence, interpreter and solver, timing, numerical tolerances and comparison rules before any new hydraulic solution. The downstream reference is the [earlier decimal acquisition](INTAKE_PRECISION_20261221_EN.md). Each pair uses a 10 m³ tank at 75% initial inventory. Rates are constant at 2.0000000001, 3.97 or 5.9999999999 L/s. The standby case switches the primary pump off during the half-open interval [360, 1800) seconds. The reference retains the enabled pump.

Each fresh one-hour arm supplies 3,600 one-second releases to the unchanged rolling monitor. The first 60 seconds warm up the monitor. Scoring covers 3,540 opportunities per arm at a 0.5 threshold, with the original detector ABI, two-second watchdog and ten-second service grid. Six complete acquisitions captured **42,480 scored opportunities**. The sum of pair-production wall times was 9.045 seconds on this machine. This excludes input preparation, process startup and independent review.

The original three downstream matched pairs were reproduced byte for byte on both arms across all 30 frozen files. The comparisons covered hydraulic.inp, hydraulic.bin, boundary.csv, observations.json and scores.json. The six corresponding upstream INP files differ at exactly the receiving node of RESERVE_PIPE. The acquisition inventory also includes runtime, timing, controls, profiles and judge records. A successful native solve is recorded as acquired.

The evaluation fixture computes two structural signatures beginning with 38dcc4b91851 and 47edc8c43195. Both are descendants of **water.split_storage@0.3.0**. There is one released observation signature, one detector identity and one development lineage. None of these repeated rates or related branches establishes generalization to an independent topology family. A prospective holdout needs separate source ancestry, a preassigned split and independent annotations before any testing or calibration.

## Recorded controls and unresolved physical check

All three reference arms and the lower-demand standby arm have no measured reserve draw in either placement. Across the corresponding four comparisons, customer deliveries are identical. The largest difference in reported stock is 0.000002981 m³, below the frozen 0.00002 m³ bound. The raw binary and stock files can differ in their last digits even when those null controls agree.

In the 3.97 L/s standby arm, the saved reserve flow integrated to 954.780 L downstream and 938.411 L upstream while the pump was off. From its restart to the end of the observation horizon the reserve supplied a further 440.031 L and 291.338 L respectively in those records. This supports checking the branch through recovery. Restricting a review to the pump-off interval would omit part of the recorded flow.

The frozen pressure diagnostic deserves separate attention. At the upper-demand downstream reference's last scored second, the native pressure is about 7.701 m and native delivery is about 6 L/s. The specified pressure law, using a required pressure of 8 m and exponent 0.5, implies roughly 5.887 L/s there. The discrepancy exceeds the predeclared 0.001 L/s diagnostic threshold. The inherited baseline carries the same discrepancy. Raw outputs, scores and adverse controls remain unchanged. This record makes no comparative service-effect claim. Independent review and numerical convergence evidence are required before interpreting differences as a physical benefit or harm.

## Reproduction

Use the pilot interpreter and a Node 22+ executable. Select Node explicitly through PLANTARENA_NODE if needed. Supply a new directory name for every acquisition. The local pilot requires the earlier suite02 native evidence, the checked decimal acceptance digest and the original source bytes.

~~~powershell
$py = 'outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$run = 'outputs/plantarena_structure_20261221/repeat01'
& $py -B -m unittest discover -s tests -p test_water_structure.py -v
& $py -B -m sim.profile_demo.water_structure_pilot freeze $run
~~~

Inspect the six descriptors and freeze.json. Retain the printed digest independently. Pass that value as $pin in the command below. Execution refuses a changed contract or an already started acquisition.

~~~powershell
& $py -B -m sim.profile_demo.water_structure_pilot run $run --freeze-sha256 $pin
& $py -B -m unittest discover -s tests -p test_water_structure_receipts.py -v
~~~

The final command specifically rechecks the original local trial01 archive. [Seven compiler tests](../../tests/test_water_structure.py) and [three receipt tests](../../tests/test_water_structure_receipts.py) passed. They cover the bounded graph, the native link construction, evidence bindings and scored coverage. Independent native physics and alarm checks are outside these tests.

| Trial01 artifact | SHA-256 |
| --- | --- |
| Frozen plan | e56123ca6f61ef52053bfedb591812ff9b9f81ce6e5e238175616a00cc874578 |
| Full receipt | 1cd5ede1e286fb536a9ba4621f3c6b3a074a8d9f5273a89e7c6cc0778de2106e |
| Acquisition log | 0e221a13e695b8b0b8977189a55021760a396211083320957fee8054b566bcbc |

The original archive is under outputs/plantarena_structure_20261221/trial01. The compact Git records alone do not include the 153 member files. The pilot runs in a development checkout only. No installed release, historical acquisition or original solver threshold changed.
