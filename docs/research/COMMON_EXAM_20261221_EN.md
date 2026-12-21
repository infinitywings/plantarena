# What a timely alarm misses

21 December 2026 · Fixed development exam · Known water and robot traces

The rolling monitor warned before the physical consequence on all five affected pairs. Four met the false-alarm requirements. In the 16 m³ tank it warned 1,409 seconds before the first qualifying shortage, then fell silent after just 17 of 980 affected seconds. A timely start tells us when a monitor first noticed a change. Operators also need to know how much of the disruption remained visible and how often the monitor interrupted healthy production.

[Plan](../evidence/plantarena-exam-20261221/trial02/plan.json) · [Independent readback](../evidence/plantarena-exam-20261221/reader/audit01.json) · [Exact comparison](../evidence/plantarena-exam-20261221/compare02.json) · [Repeat readback](../evidence/plantarena-exam-20261221/reader/repeat01.json)

## What was held constant

We reused five pairs from the guarded EPANET study and one three-package Isaac Sim and ROS2 pair. All six pairs came from the [earlier native acquisitions](PLANTARENA_V1_STUDY_20261221_EN.md). Five had a physical outcome. The 2 L/s case stayed in the study with no qualifying shortage. The screen retains its NO_EVENTS exclusion.

We froze the [protocol](../evidence/plantarena-exam-20261221/trial02/protocol.md), pair and observation hashes, code, participant sources, grant and budget before collecting these scores. A missing threshold argument was caught in preflight. The [first plan](../evidence/plantarena-exam-20261221/plan01.sha256) was [withdrawn unscored](../evidence/plantarena-exam-20261221/trial01/withdrawn.json). Both executions used the same [second pin](../evidence/plantarena-exam-20261221/plan02.sha256).

Each monitor ran in a fresh local Python process per arm. It received one scalar each second with its public semantic, unit, scale and sequence. No feedback was sent between arms. All received the same 12 arms, 36,616 inputs and 36,014 scored opportunities after warm-up. Each alarm required a score strictly above 0.5. Replies had a two-second watchdog and each participant had a 600-second wall budget. A valid response was treated as available at its current simulation tick. Reported wall durations include scoring and file handling. Clock resolution permits some zero-duration observations.

## Read the outcomes separately

| Monitor | Eligible pairs of six | Early on affected pairs of five | Both early and eligible | Active seconds during 6,450 s of qualifying shortage | Shortfall in entirely silent bins |
|---|---:|---:|---:|---:|---:|
| Displacement from first sample | 4 | 0 | 0 | 485 | 910.373 L |
| Always quiet | 5 | 0 | 0 | 0 | 1,130.199 L |
| Rolling drawdown or fixture dwell | 4 | 5 | 4 | 1,445 | 762.477 L |

These water totals pool time across the five selected pairs. They give longer disruptions more weight. The rolling monitor was active for 22.40% of qualifying seconds. Entirely silent ten-second bins accounted for 67.46% of the 1,130.199 L qualifying shortfall. No part of a mixed bin was attributed proportionally. The shortfall is unmet demand under the model. There was no zero-flow interval. See the [coverage definitions](SERVICE_COVERAGE_20261221_EN.md).

| Water capacity and demand | Rolling lead | Active / qualifying seconds | Shortfall in entirely silent bins |
|---|---:|---:|---:|
| 12 m³, 4 L/s | 1,063 s | 281 / 1,350 | 89.732 L |
| 8 m³, 4 L/s | 718 s | 393 / 1,480 | 148.476 L |
| 16 m³, 4 L/s | 1,409 s | 17 / 980 | 53.757 L |
| 12 m³, 2 L/s | No event | 0 / 0, undefined fraction | 0 L |
| 12 m³, 6 L/s | 596 s | 754 / 2,640 | 470.512 L |

On the robot pair, the second package was observed leaving at 158 s with a birth-relative deadline of 157 s. Its reference left at 146 s with a deadline of 158 s. The rolling monitor warned 31 s before the case deadline. Its five false starts in 579 clean seconds amount to 31.09 per clean hour and its 14 active seconds occupied 2.42% of clean time. The respective limits were one per hour and 2%. The rate is based on a short exposure. No fixed production schedule or population inference follows from it.

## Reproduction and limits

The [offline reader](../../setup/audit_common_exam.py) independently rebuilt native observations, events, decisions, exposure, service and eligibility without importing the detectors or the producer. Across the three submissions it verified 109,848 responses, including 108,042 scored. A separate [comparator](../../setup/compare_common_exam.py) found exact equality on every prefix, input, decision, sequence and virtual availability tick, plus 18 byte-identical reports. Only the measured duration fields were excluded from equality. The repeat contributes zero new physical pairs. All 38 producer, reader and comparison tests passed on the evidence host. Failures, even alongside a report, invalidate the trial for readback.

From the project root, use the pilot Python 3.12 environment and the retained local native studies, source bytes and score ledgers. Use unused output filenames. The Git evidence directory contains small receipts and hashes. Full traces remain in local storage.

```powershell
$py = 'outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$d = 'outputs/plantarena_exam_20261221'
& $py -I -B setup/audit_common_exam.py "$d/trial02" --output "$d/new-first.json"
& $py -I -B setup/audit_common_exam.py "$d/repeat02" --output "$d/new-repeat.json"
& $py -I -B setup/compare_common_exam.py "$d/trial02" "$d/repeat02" "$d/plan02.sha256" "$d/new-comparison.json"
& $py -B -m unittest discover -s tests -p 'test_common_exam*.py'
```

This exercise relies on a trusted organizer, external pin and trusted code. The processes retain local OS permissions. The ledgers cannot independently authenticate elapsed time, state reset or protection against unauthorized file access. These known cases support reproducibility and expose disagreement between measures. They confer no hidden-test, formal ranking, independent-host or whole-plant admission. Future protocols should freeze a separate interactive allowance and verify isolation before accepting untrusted submissions.
