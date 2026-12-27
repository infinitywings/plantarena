# PlantArena v1 development evidence

21 December 2026 · Framework usability and profile sensitivity · Formal ranking disabled

## What changed

A local [study entry point](../../sim/profile_demo/STUDY_GUIDE.md) now supports a plan, an end-to-end evaluation and a repeatable verification command. It routes robot handoff to native Isaac Sim and ROS2 by default. Previously acquired data require an explicit matching recording and a separate source label. The development user can attach the same passive detector across domains.

The intake retains explicit capacity, demand and supported package counts. It rejects some incompatible counts that the earlier pilot accepted, including "2 pumps". Common numeric and English/Chinese job counts have regression tests. The grammar is bounded. Unrecognized equipment, unusual phrasing and unstated controller details still need review. The current workflow is local and trusted. It is not an untrusted submission service.

## Water study

The brief was “Monitor water delivery from a pump, filter and clean water tank”. The scheduled pump outage, demand accounting, detector, observation clocks and threshold were held fixed across candidate profiles, except for the single explicitly varied parameter in each row.

The original shared tank branch verified four of five pairs. At 2 L/s the reference reached full storage at 1,709 s. Across the previous second the reported stock rose about 0.144 L more than integrated net tank inflow. That exceeded the original one-step tolerance of 0.010 L. The failed candidate remains in [water01](../../outputs/plantarena_v1_20261221/water01/study.json). Its zero-effect estimate is ineligible.

A distinct development topology uses a checked fill path with an upstream level switch plus a separate checked draw path. The fill path closes near 3.8 m and reopens below 3.5 m in a 4 m tank. The 0.2 m margin keeps the fill cutoff below the hard limit and the lower threshold introduces hysteresis. These are design assumptions without site calibration. The topology was chosen after diagnosis, so the following results are exploratory and cannot rescue the old run. The 2 L/s reference changed state at 1,259 s and reached approximately 3.7997 m. Reopening was not exercised in the five pairs.

| Capacity, m³ | Demand, L/s | Incremental unmet volume, L | First consequential bin, s |
|---:|---:|---:|---:|
| 12 | 4 | 130.69 | 1,440 |
| 8 | 4 | 215.46 | 1,090 |
| 16 | 4 | 56.31 | 1,790 |
| 12 | 2 | 0.00 | None |
| 12 | 6 | 729.15 | 960 |

[water02](../../outputs/plantarena_v1_20261221/water02/study.json) and [water03](../../outputs/plantarena_v1_20261221/water03/study.json) each verified five of five pairs. The five pair identities, observations, event outcomes and detector metrics matched across runs. The worst step residual was below 0.0056 L. The detector did not issue a timely alarm in any of the four consequential candidates. The fifth had no qualifying event. The existence of a physical effect changed with the assumed demand. One default interpretation cannot support a general conclusion from this brief.

## Robot study

A [fresh native pair](../../outputs/plantarena_v1_20261221/robot01/study.json) used three packages per arm, seed 201 and a 13 s inspection hold on package two. The normal arm had zero late deliveries. The delayed arm delivered package two at observed second 158 with a birth-relative deadline of 157. All 614 evaluation opportunities were checked. The pilot detector had no timely hit and 11.4% clean alarm occupancy, exceeding the 2% budget. Both false-start and occupancy rules excluded it. The [recorded reuse](../../outputs/plantarena_v1_20261221/robot02/study.json) preserved identity, outcomes, observations and metrics under a distinct archived label. It adds no new physical coverage.

The robot pilot uses an external-topic tending supervisor and a birth-relative deadline. Neither result qualifies the S1 controller timing path or establishes fixed-schedule throughput. Water shortage and robot late deliveries have different physical units. No cross-domain detector ranking was calculated.

## Verification and open work

[Regression output](../../outputs/plantarena_v1_20261221/tests2.log) covers nine tests and their subcases. The first test log is retained. It exposed a test setup mismatch between in-memory WNTR comparisons and the serialized INP rules consumed by the verifier. The corrected test round-trips an INP before applying the same checks. A second negative control changes a check valve. Additional cases cover incomplete assumptions, case omission, participant thresholds, null effects and tampered outputs.

Continue against the [v1 acceptance matrix](PLANTARENA_V1_ACCEPTANCE_EN.md). The native timing guard, observation and knowledge enforcement, independent family generation, isolated participants, prospective blind trials, full G0–G7 qualification and clean installation remain open.
