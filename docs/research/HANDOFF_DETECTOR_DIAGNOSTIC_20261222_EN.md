# A detector can see a delay even when the service rule sees no failure

22 December 2026 · Retrospective, bounded observations on previously measured trials

**The 18-sample rule raised an alarm in all three distinct held windows and had no false starts outside them. There were zero late jobs under the primary birth-relative rule.** No timely-detection rate is defined for this set. The same physical histories had late jobs under fixed factory schedules.

## Establish the physical outcome first

The [separate timing pilot](HANDOFF_EPOCH_RESULTS_20261222_EN.md) ran with no detectors. This subsequent diagnostic used its original [physical recordings](../evidence/plantarena-epoch-20261222/controlled/portable/review.json) and independent receipt. All 24 measured jobs reached a stable destination within the original per-job deadline of 75 seconds from birth, rounding each endpoint upward to a whole second. The smallest observed slack was two seconds.

For example, in synchronized block A the second held job was born at tick 4,902 and reached stable export at tick 9,035. Its birth-relative observed deadline is 157 s and its observed export is 151 s. Under the fixed 75 s cadence the deadline is tick 9,000 and the same job is 35 ticks late. A fixed 72.45 s cadence also identifies a delay to the following job. The [frozen diagnostic plan](../evidence/plantarena-epoch-20261222/secondary/default-plan.json) retains the original relative rule as primary and both calendars as supplementary outcomes. It cannot retrospectively select the label that gives more credit.

## Reuse and exposure

The first plan reuses the two exact JSON monitors from the [water example](CHECKOUT_REPLAY_20261222_EN.md). A second [guest plan](../evidence/plantarena-epoch-20261222/secondary/guest-plan.json) substitutes the [previous guest's JSON](../evidence/plantarena-fixed-20261222/guest/sustained.json) through the same interface. Three separate thresholds were known before scoring each corresponding recording set. The data had already been studied.

The [reader and launcher](../../setup/diagnose_recorded_handoffs.py) restore the selected native evidence and project only binary fixture occupancy at each one-second release. The latest pose at or before the release is admissible. Each monitor starts fresh for each episode. Its first sample initializes history and its first scored opportunity is at 1 s. No labels, job identity, schedule, clock or feedback reach the monitor. Each comparison grants every participant eight episodes, 2,408 releases, 2,400 scored opportunities, no model calls and a 300-second host limit. Same-tick delivery is a virtual timing contract.

The eight native arms produce six distinct public streams. The synchronized A and B reference streams match, and their held streams match as well. The four physical pairs therefore produce three distinct ordered pairs of released inputs. All episodes count against budget. One synchronized pair contributes to the distinct-input summary. Its repeat must reproduce the exact scores. Both plans have byte-identical rolling score files.

| Rule | Starts in held windows | False starts | Clean seconds with an alarm | Timely rate |
|---|---:|---:|---:|---|
| 10 occupied samples | 3 of 3 | 15 | 45 of 1,716 | Undefined |
| 18 occupied samples | 3 of 3 | 0 | 0 of 1,716 | Undefined |
| 20 occupied samples | 0 of 3 | 0 | 0 of 1,716 | Undefined |

The window runs from the floored inspection time through the ceiling of stable export. A start within it can reflect ordinary service. In synchronized A the 10-sample rule first triggered at second 126 in the target window in both the reference and held cases. The 18-sample rule triggered at second 134 in the held case only. Increasing the threshold by two seconds suppressed that signal entirely. Both the [default review](../evidence/plantarena-epoch-20261222/secondary/default-review.json) and [guest review](../evidence/plantarena-epoch-20261222/secondary/guest-review.json) preserve the no-event classification and absence of formal eligibility. These results illustrate detector behavior on known inputs.

## Reproduce in a clean checkout

An additional CPython 3.12.13 run on Windows exposed a [clock-resolution failure](../evidence/plantarena-epoch-20261222/diagnostic-clock/reproduction.log). The monotonic clock advanced in 15.625 ms increments. A score pass shorter than that could measure zero and trigger an incorrect timeout message. The corrected host timing uses a 100 ns performance counter on this machine. Both a stalled clock and a late submission still invalidate the attempt. The plan, measurement and verification paths ran in new directories. All four score files and all participant summaries [matched the original plans](../evidence/plantarena-epoch-20261222/diagnostic-clock/verification.json). The new calls took 1.47 to 4.72 ms per monitor. Original plans have separate source identities and can be verified only against their original receipt digests. The [12 passing controls](../evidence/plantarena-epoch-20261222/diagnostic-clock/retest01.log) include the clock failure and the read-only archive path.

Use Python 3.12 and the standard library. The commands below require fresh basenames under `outputs/plantarena_epoch_20261222/secondary`. Each output is new. A change to the detector needs a new plan.

~~~powershell
$tool = 'setup/diagnose_recorded_handoffs.py'
$rule = 'docs/evidence/plantarena-fixed-20261222/guest/sustained.json'
$f = python -I -S -B $tool freeze --candidate $rule --output external-plan.json | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Plan rejected' }
$r = python -I -S -B $tool run --plan external-plan.json --plan-sha256 $f.plan_sha256 --output external-run | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Run interrupted' }
python -I -S -B $tool verify --plan external-plan.json --plan-sha256 $f.plan_sha256 --run external-run --receipt-sha256 $r.receipt_sha256 --output external-review.json
~~~

Omit `--candidate $rule` at freeze to restore the 20-sample comparison. The [controls](../../tests/test_recorded_handoff_diagnostic.py) include an isolated checkout and a verification pass with the producer monitor disabled. The original offline measurements, score files and reservations remain intact. No live detector was attached to the timing experiment. These diagnostics confer no hidden-family, production or ranking credit.
