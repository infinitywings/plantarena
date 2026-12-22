# Which deliveries are late depends on when the clock starts

22 December 2026 · PlantArena scheduled studies · Local diagnostic

A robot can complete a package within its individual service budget and still deliver it after the production plan. The [scheduled entry point](../../sim/profile_demo/scheduled.py) now reports both. It preserves the existing primary detector evaluation and adds a separate delivery ledger with explicit deadlines. The [bilingual guide](../../distribution/plantarena-local/scheduled/START_HERE.md) covers installation, example briefs, detector callbacks and verification.

## Start with a short request

~~~powershell
$brief = 'Monitor robot handoff of 3 packages. First due at 75 seconds. One package every 72.45 seconds.'
python -B -m sim.profile_demo.scheduled plan --brief $brief --seed 207 --hold-s 15 --delay-generation 2 --output review.json
$pin = (Get-FileHash review.json -Algorithm SHA256).Hash
python -B -m sim.profile_demo.scheduled example --output monitor.py
~~~

Review the author text, unit conversions, `calendar`, workload and `study.executable`. For a recording, supply its original folder and separately trusted manifest digest. Use fresh output names. On an acquisition machine with the full simulator stack, select `--live-robot` explicitly in place of both recording arguments. An isolated kit only offers the recorded path.

~~~powershell
$run = python -B -m sim.profile_demo.scheduled evaluate --plan review.json --plan-sha256 $pin --recorded-pair $recording --recorded-sha256 $recordingPin --detector monitor.py --output study01 | ConvertFrom-Json
$run.calendar.jobs | Select-Object generation, fixed_due_s, case_export_s, birth_shift_s, export_shift_s
$run.calendar.calendar_case
python -B -m sim.profile_demo.scheduled verify study01 --receipt-sha256 $run.receipt_sha256
~~~

The fixed calendar lives outside the simulated plant, observation stream and detector protocol. The original commissioning profile stays identical if only the calendar changes. The one-second primary rule rounds the physical birth plus 75 seconds and the stable export up to the next integer second. The diagnostic uses native 60 Hz ticks from a common simulation epoch. Deadlines must be strictly inside the observed horizon. An export exactly at its deadline is on time. Unsupported precision, duplicate constraints and contradictions request clarification. Water studies keep their original volume and coverage metrics.

## Reading the ledger

- **Unserved scheduled output** at time t is the positive part of cumulative jobs due minus cumulative jobs delivered. Its area has units of package-seconds. Changes at the same tick are counted together. The ledger also records peak backlog, last clearance and end backlog.
- **Gap against the reference** uses the reference arm's actual export times instead of the calendar. A later birth and a slower service interval are reported separately. Their sum is the export shift.
- **Propagation** flags later generations whose export is delayed by more than the declared tolerance after the designated held generation. The default threshold is one second. A flag describes an observed shift. Other arm-to-arm timing differences can precede the hold.
- **Eligibility** still uses the original released scores, false starts, occupancy and event labels. A more favorable calendar cannot rescue an ineligible detector.

A verified recording of the [recent native pair](BRIDGE_NATIVE_HANDOFF_20261222_EN.md) illustrates the difference. The 15-second hold affected package 2. Its successor was born 13.367 seconds later and took 0.050 seconds less to serve. The third package therefore left 13.317 seconds later. It met its own birth-relative SLA. It missed the fixed schedule by 10.683 seconds. The paired deficit against actual reference deliveries was 26.7 package-seconds. The scheduled deficit was 21.383 package-seconds at a 72.45 s cadence and 13.733 at a 75 s cadence. Primary results and alarms stayed identical. Both deficits cleared within the recorded horizon.

## Historical panel

The [registered comparison](../evidence/plantarena-schedule-20261222/scope.json) explicitly postdates the initial default calendar review. This retrospective comparison uses the [existing policy](../evidence/plantarena-schedule-20261222/calendar/default-policy.json), including a first deadline at 75 s and the median 72.45 s reference cadence calibrated on seed 200. It includes 33 compatible handoff pairs with 135 package generations per arm. All 66 arm trajectory digests differ. Repeated workloads, repeated seeds and shared simulator lineage prevent a population-level interpretation.

| Delivery test | Additional late packages relative to paired references | Pairs with at least one additional late package |
|---|---:|---:|
| Per-birth budget, 1 Hz releases | 24 | 24 of 33 |
| Fixed first due 75 s, then 72.45 s | 91 | 33 of 33 |
| Fixed first due 75 s, then 75 s | 66 | 32 of 33 |

Ten pairs changed their set of missed jobs between the two fixed schedules. At 72.45 s, 67 misses were invisible under the individual budget. All references met the fixed schedules, and all terminal backlogs cleared. Among six recordings with three jobs and a six-second hold on the second, the birth-relative rule found no new misses. The fixed schedules found twelve and five, respectively. The distinction is operationally meaningful even when the final package count is identical.

Twenty-four pairs had at least one later export shift over one second. Of 26 pairs with any job before the hold target, 22 showed an earlier difference, including four above one second. Matched inputs alone do not isolate the exact causal contribution of a hold. Future attribution requires paired no-hold replicates measuring the distribution of these differences. The [complete results](../evidence/plantarena-schedule-20261222/calendar/double01.json) retain the seed, target, signed shifts, per-calendar outcomes and receipt hashes for each pair.

The [comparison script](../../setup/compare_handoff_calendars.py) uses a projection from the original witnesses and an [independent reader](../../sim/profile_demo/calendar_review.py) that checks the native actor sequence, poses, two carries, inspection, stable output, membership and ROS2 client records. Both must agree in integer ticks. No detector is rerun for this analysis. Reproduce on the original host with the archived studies and the pilot dependencies.

~~~powershell
python -I -B setup/compare_handoff_calendars.py --output calendar-recheck.json
~~~

## Usability and negative controls

The [checkout validation](../evidence/plantarena-schedule-20261222/user01/readback.json) contains six recorded handoff evaluations, four paired water studies across both reserve placements, three additional upstream water cases and an invalid detector control. A two-package recording was added to the CLI checks beyond the original roster. All 14 planned pairs across those invocations remain visible. Twelve completed. A known [reverse flow](RESERVE_CV_TRACE_20261222_EN.md) withheld a pair and the invalid module produced an incomplete outcome. Every outer receipt was independently checked offline, including those two unsuccessful outcomes. The 33-pair panel and these checks share recordings. They must not be added together as independent samples.

The [clean installation](../evidence/plantarena-schedule-20261222/release/verified.json) used 24 individually locked local wheels and an initially empty cache. Seven groups covered 40 invocations, including nineteen deliberate negative cases. [Fifty-two checkout tests](../evidence/plantarena-schedule-20261222/cross02.txt) passed. The [first test run](../evidence/plantarena-schedule-20261222/cross01.txt) retained a faulty edit fixture that assumed the last numeric JSON field had a trailing comma. The corrected test targets the named field and proves the bytes actually changed.

A new software agent used only the installed guide, a three-package brief and the recording's acquisition metadata. Its own [ten-sample monitor](../evidence/plantarena-schedule-20261222/guest/watch.py) ran on the earlier seed-207 recording. Planning, evaluation and verification succeeded on the first attempt. The [independent calculation](../evidence/plantarena-schedule-20261222/guest/check-01.txt) reproduced 794 overdue ticks, or 13.233 package-seconds at a 75-second cadence. It identified the third job's propagated shift. The monitor caught the event in time but exceeded both false-start and occupancy limits.

The [operator notes](../evidence/plantarena-schedule-20261222/guest/notes.md) prompted a guide clarification distinguishing file bytes from canonical JSON content. Both [digests](../evidence/plantarena-schedule-20261222/guest/ledger-digests.json) were independently checked. Only the guide and release lock changed after this trial. The final ZIP SHA-256 is `418c9da1c4810da756e792708e6627b9b304c6c7118efc738fd853b470d7d6d3`. Two builds were identical. A second external application extraction repeated all seven test groups.

A single agent in a preinstalled environment cannot establish general user success. The detector is trusted local code. These checks do not establish untrusted submission isolation, cross-host transport, independently held-out structural generalization or official ranking.
