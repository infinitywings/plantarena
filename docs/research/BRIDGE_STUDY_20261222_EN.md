# When the missing equipment connection changes the result

22 December 2026 · PlantArena local bridge study v1.1

A short request can leave both tank capacity and the position of an auxiliary source unspecified. The new [local entry point](../../sim/profile_demo/bridge.py) records the original wording, converts supported units exactly, and generates executable alternatives. An operator can compare otherwise matched water networks with the reserve connected before or after the filter. A separate handoff route retains the same passive detector interface. [Start here](../../distribution/plantarena-local/bridge/START_HERE.md) · [First study](../evidence/plantarena-bridge-20261222/protocol.json) · [Repeat](../evidence/plantarena-bridge-20261222/repeat-protocol.json) · [Raw-data audit](../evidence/plantarena-bridge-20261222/comparison.json)

## What the assumptions changed

With the initial tank level held at 75% of maximum, a larger cylinder starts with more liquid. These results measure that combined design choice. The two inlet configurations change only where the checked supply enters. A filter is an equivalent hydraulic resistance and the auxiliary source has a fixed head. Both designs allow storage to discharge through its own return path. No water-quality claim is possible.

| Capacity in m³ | Demand in L/s | Unmet increase after filter in L | Unmet increase before filter in L | Difference in L | Extra affected seconds before filter |
|---:|---:|---:|---:|---:|---:|
| 8 | 4 | 225.933 | 239.847 | 13.914 | 80 |
| 12 | 4 | 146.602 | 158.785 | 12.184 | 90 |
| 16 | 4 | 77.224 | 77.228 | 0.004 | 0 |
| 12 | 2 | <0.001 | <0.001 | 0 | 0 |
| 12 | 6 | 713.475 | 773.535 | 60.060 | 0 |
| 10 | 3.97 | 178.253 | 191.225 | 12.971 | 90 |
| 8 | 4.137 | 254.625 | Withheld | Unavailable | Unavailable |

Each value is paired standby minus reference unmet volume. Compute positive shortage in each arm separately in complete ten-second blocks after the first 60 seconds. A block qualifies at 0.1 L extra shortage. Sum all signed differences for the volume column, including those below this threshold. Differences are upstream minus downstream. At 6 L/s, the increase in volume occurred with the same number of affected seconds. Both recoveries were right-censored. The branch location changed the severity and did not resolve time to recovery.

The [graph compiler](../../sim/profile_demo/water_structure.py) validates material paths, units, single ownership, valve directions and the location of the merge. The [shared-filter adapter](../../sim/profile_demo/reserve_study.py) uses the same pinned local EPANET 2.3 diagnostic as the downstream study. The [independent reader](../../sim/profile_demo/reserve_review.py) checks the upstream connections, input and binary incidence, direct and reported delivery, energy, water balance, and control sequence. The detector cannot run before both arms clear review. Each valid paired contrast also checks that the only difference in effective hydraulic input is the receiving node of RESERVE_PIPE. This is evidence for two variants of one lineage. It cannot establish coverage across unrelated topologies.

## Two findings that a single alarm score would hide

**An inactive reserve changed 18 alarm decisions.** In the 12 m³, 2 L/s standby control, reserve supply was zero in both networks. Every recorded customer delivery agreed. Maximum reported stock difference was 2.146 mL. The rolling monitor tests whether the 30-second drawdown strictly exceeds 60 L. At second 916 its margins were +2.089 mL and −0.057 mL. Each arm returned 116 positive seconds, but 18 positions differed. The study keeps the original decisions and flags the sensitivity. Nineteen arm comparisons had no measured reserve draw. All met the frozen stock and delivery tolerances. Only this one had changed alarm decisions.

**Both arms of one pair were withheld.** At 4.137 L/s with an 8 m³ tank, the upstream standby branch reported one reverse sample of 0.106832 mL/s, 10.68 times the frozen reverse-flow tolerance. The original independent reader prevented scoring. The repeat added the same veto to the producer and reproduced the same binary. A [separate iteration trace](RESERVE_CV_TRACE_20261222_EN.md) located the cause at the valve's near-zero status tolerances. All three traced binaries matched their original measurements. The result remains unavailable. No zero loss, detector miss or actual leak is inferred.

## Repeatability and effort

Each of two trials scheduled 28 new hydraulic pairs plus one previously acquired Isaac Sim and ROS2 pair. Each completed 27 hydraulic pairs and one archived handoff. Twelve water pairs met detector eligibility. The robot detector remained ineligible. No valid pair was removed for ineligibility. The unscored hydraulic pair retained both arms. The [standalone reader](../../setup/audit_bridge_comparison.py) checks both complete inventories, reconstructs the two known water detectors, integrates decimal delivery deficits and checks robot witness lateness. It covers 191,160 water decisions and 618 robot decisions per trial. The robot result uses per-job deadlines and records one additional late job.

- The repeat matched all 334 selected native, direct, public and score files byte for byte. The earlier checked downstream controls matched all 110 selected files. Paths, timing and launch logs are outside that byte-equivalence claim.
- Summed evaluation wall times were 125.4 and 127.1 seconds. Separate offline verification took 27.2 and 29.0 seconds. Planning, installation and fresh robot acquisition are excluded. Repeating one deterministic matrix on a shared computer does not establish a sample size for independent field inference.
- The first trial is bound to commit `15f9bc7`. [Original outcomes](../evidence/plantarena-bridge-20261222/outcomes.json) and [repeat outcomes](../evidence/plantarena-bridge-20261222/repeat-outcomes.json) retain the two receipt sets. Keep each version's sources with its records. The repeat also requests clarification for approximate quantities, records inactive-source sensitivity and enforces the producer guard. It preserves the detector, thresholds, original reports and failed attempts.
- The [installed release check](../evidence/plantarena-bridge-20261222/release/installed.json) covered 27 calls in a separate directory, including eleven expected refusals or missing prerequisites. The two source exports were identical. The ZIP SHA-256 is `33355c740e2fcda0f847128287b4ef4dce155e805a1fc09b88ffa32e1b78df88`. The release requires separately supplied dependencies, a verified diagnostic DLL for fresh hydraulic runs and an original native pair for portable robot replay. The [checkout tests](../evidence/plantarena-bridge-20261222/release/tests02.txt) include 87 passing checks.

## Guide-only agent trial

An agent with no repository context received the installed guide and a demand of 222.6 litres per minute with storage capacity unknown. The planner kept the original quantity and generated 3.71 L/s exactly. The agent wrote a [new detector](../evidence/plantarena-bridge-20261222/guest02/trend.py). Its first invocation recorded six incomplete pairs because the sandbox denied detector scratch directories. On this Windows host use a writable local scratch directory for TEMP and TMP. Retain the first receipt and choose a fresh output directory for the retry.

The [two receipts](../evidence/plantarena-bridge-20261222/guest02/operator.json) bind the same plan and detector. All six pairs were complete and eligible on retry. The [agent's independent calculation](../evidence/plantarena-bridge-20261222/guest02/rawcheck.txt) found a 139.75–149.41 L reduction in excess loss between 8 and 16 m³. Moving the junction changed the result by at most 9.66 L at fixed capacity. The alarm cleared 545–835 seconds before recovery. These findings describe this operating point. This trial used preinstalled dependencies and one agent. Human installation effort, transport to a different host and a sequestered evaluation remain open.

## Recheck from the acquisition host

The compact receipts accompany the code. The following command also requires the immutable local study trees, including the earlier controls. It runs with the Python standard library.

~~~powershell
python -I -S -B setup/audit_bridge_comparison.py --output bridge-recheck.json
~~~

The independent calculation reads saved decisions without launching monitors. Existing coverage, independent physical checks, explicit recording labels and fixed budgets are development controls. Third-party code remains trusted local code. Formal comparisons still require isolation, held-out families, independent calibration and a frozen population design.
