# First packages on the shared S1 stage

21 December 2026 · plant01 · Development commissioning through 115.6 s

**Both first packages met the candidate mass and mixture limits. The carriage failed the velocity consistency check.** The process and motion results have different scopes. This record ends one scan after B000 left the filling station. It gives no evidence of a completed stop, robot delivery, assay or customer release. The [earlier QA rejection](S1_FIRST_UNIT_SEGREGATION_20261221_EN.md) and the negative 56-order verdict remain unchanged.

## From the first batches to two filled bodies

[OpenModelica and OpenPLC](../../sim/materialflow/collector_line.py) ran both production lines on one wet owner and one controller. The lines entered the dry schedule at native time 2,931.8 s after the first releases, with 19.777 kg and 17.802 kg of receiver inventory. Line A was draining cleaning fluid and B was heating cleaning fluid. The production stage included the actual nozzle, two jaws, collector drive, support and rigid cup alongside the packaging line. The [stage integration](../../sim/materialflow/collector_station.py) copied the mount, guide, cup and joint from the commissioning layer. It excluded the old static nozzle and rollers. No final controller state was imported.

The [launch plan](../../setup/launch_collector_plant.ps1) reused the guarded two-order rehearsal and the weak closure on A000. The preflight matched the old manifest except for source identities and the new collector declaration. Both preflight and run captured 120 source entries under manifest SHA-256 `76fea51b6e27a55b4ef2fa03499a9f8bf33c5498b98fee135747e0a52f2087b6`. The original wet high-level test override was absent. Sensor feedback came from measured position, velocity, nozzle, outlet flow, station occupation, rigid mass and the simulated extraction flow meter.

| Time after join | Observable event |
| --- | --- |
| 0.1 s | The PLC dispatched the cup after the first 12 physics steps. |
| 2.1 s | The first metered startup packet reached the supported cup at the B head. |
| 11.1 s | The head switched to tail flow. The cup retained the residual liquid. |
| 17.1 s | The measured head was quiet and the PLC requested retraction. |
| 20.1 s | Extraction began at the dock. The pump ran for 95 intervals. |
| 29.6 s | B cleared. The first B belt command was 0.04 m/s. The measured body had remained stationary with at least 1.099 N support. |
| 29.7 s | The first B000 displacement was observed at the next macro endpoint. |
| 36.9 s | First A000 grant. The A station had continued independently. |
| 66.4 s | First B000 grant. The dry station requested B000 one scan earlier. |
| 85.2 s and 115.5 s | A000 and B000 respectively left the filling station identity registers. |

The controller scan order was K, C, K, C, wet, S within each 100 ms interval. The wet owner used the previous endpoint's sensors and preceding dry station identity. The cup target changed after the wet decision. Every 120 Hz physics step was checked at both callbacks. Each physical interval was booked at its right endpoint. The dry controller was separately reconstructed using its ordered inputs and the [V3 witness](../../sim/materialflow/collector_dry.py).

## Material consequences

| Item | Final liquid | Liquid after grant fell | Stock fraction | Candidate range |
| --- | ---: | ---: | ---: | ---: |
| A000 | 1,006.52 g | 6.28 g | 28.394% | 27–33% |
| B000 | 1,005.64 g | 6.14 g | 58.930% | 57–63% |

The independent measurement divided accumulated marker mass by liquid mass and the frozen stock concentration of 2 × 10⁻⁶. The candidate mass range was 980–1,020 g. The original B000 fraction was 56.875%. This comparison changes both physical priming and admission timing. It cannot isolate their individual contributions. B000 started 29.5 s later than in the historical rehearsal. The original 36.9 s grant is preserved as the schedule comparison. No end-to-end throughput or deadline conclusion follows from one start.

A total of 255.742 g from B was diverted. The cup held 20 g, the line held 10 g and the empty receiver accumulated 225.742 g. The reader found no double charge to a package or first-article QA. No quality measurement is available to the production controller. The offline grade does not authorize release.

The [physical review](../evidence/plantarena-controller-20261221/plant01/review07.json) checked 30,475 native endpoints including startup, 853,244 applied command values, 13,872 physical intervals and 69,360 body observations. Peak absolute global residuals were 1.49 × 10⁻⁸ kg material, 1.09 × 10⁻¹³ kg marker and 0.2584 J energy against limits of 10⁻⁶ kg, 10⁻¹¹ kg and 2 J. The shared utility water inventory had zero measured drift. Position, body mass, center of mass, inertia and receiving geometry were read separately from command fields. The [dry controller review](../evidence/plantarena-controller-20261221/plant01/dry1156.json) replayed 5,780 dry transactions and 1,156 coupled wet scans. The dry review uses the same controller witness as acquisition. Neither review counts as an additional physical run.

## Motion failure and follow-up

| Carriage leg | Frames | Pose travel | Integrated endpoint velocity | Absolute error |
| --- | --- | ---: | ---: | ---: |
| Empty entry | 12–252 | 270.00 mm | 231.84 mm | 38.16 mm |
| Loaded return | 2,052–2,412 | 270.00 mm | 251.22 mm | 18.77 mm |

Both legs exceeded 2 mm. Maximum speed differences were 0.03973 and 0.01359 m/s against 0.005 m/s. The two motion windows follow the previous 240 and 360 frame checks, measured from each observed drive command. Dwell is checked separately to avoid cancellation. The pose and velocity disagree even though each step had the expected duration. Keep the motion verdict negative and test the [isolated actuator hypothesis](S1_RAIL_FORCE_DESIGN_20261221_EN.md) under the [frozen comparison](../evidence/plantarena-controller-20261221/rail01/protocol.json). No diagnostic rescaling is applied.

Another open issue concerns an initial planned hold. The V3 startup age advances even while dispatch is inhibited. A hold of 100 or more scans before first dispatch can consume the indexing timeout. An offline witness test preserves this case. The plant01 stop is scheduled at 400 s and cannot establish behavior at startup.

## Local reproduction

Use the original acquisition host and pinned artifacts. A fresh run needs the original short QA archive, build03, the source carriage layer, native OpenModelica build, local OpenPLC, Isaac and ROS2 environments. The launch checks all dependencies before obtaining any production evidence. Preserve every failed directory.

```powershell
$py = 'C:/cps-envs/robot-platform/.pixi/envs/default/python.exe'
$root = 'outputs/plantarena_plc_20261221/plant01'
$attempt = "$root/short/run01/attempt_1"
& $py -B setup/audit_collector_plant.py $attempt --intervals 1156 --output "$root/physical_repeat.json"
& $py -I -S -B tests/test_collector_dry.py --plant $attempt --through 1156 --output "$root/dry_repeat.json"
```

The prefix readers use fixed record counts and do not infer that the subsequent data stream closed cleanly. For a new experiment choose a fresh trial name and use the two launch steps below. These steps require the exclusive shared runtime for acquisition.

```powershell
& ./setup/launch_collector_plant.ps1 -Step prepare -Trial plant02
& ./setup/launch_collector_plant.ps1 -Step run -Trial plant02
```

The two first articles still require independent downstream custody, the planned stop and controller restart, evidence of resumed production, full-stream verification and the wider operating envelope. The protocol retains the initial QA dispositions and prohibits plant ranking.
