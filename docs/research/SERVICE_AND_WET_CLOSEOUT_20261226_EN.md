# PlantArena progress through 26 December 2026

The guided robot launcher completed a fresh paired acquisition. The separate wet campaign reached 11,500 simulated seconds and traced both recovered sources into both lines' second-batch collections. **The wet energy balance failed. Whole-plant qualification and formal ranking remain open.**

The [22 December progress report](../evidence/plantarena-closeout-20261226/PlantArena-Progress-2026-12-22.pdf) is a historical snapshot at 8,970 s. The terminal evidence below supersedes its running status. The [acceptance matrix](PLANTARENA_V1_ACCEPTANCE_EN.md) lists open release gates.

## One participant file, two domains

The [user guide](../../distribution/plantarena-local/handoff-recovery/START_HERE.md) describes the combined [command](../../setup/recovery_study.py). The [packaged source](../evidence/plantarena-closeout-20261226/kit/PlantArena-recovery-source.zip) was built twice with the same SHA-256, `1a78c09e8c68f098ddce047aa2ab101f034d0f354888151712def99710d4126d`. It omits simulator binaries and separate native recordings. One JSON file supplies different expressions for the two monitored sensors. Rules receive only the authorized signal and its public header.

An [automated first-use trial](../evidence/plantarena-closeout-20261226/guest/experience.md) used the guide and preinstalled dependencies. It provided a new [two-channel rule](../evidence/plantarena-closeout-20261226/guest/mine.json). Both initial English briefs needed rewording. The phrases “Fixed cadence 75 s” and “unspecified routing” were rejected. The first [water run](../evidence/plantarena-closeout-20261226/guest/water/report.html) and its readback returned incomplete coverage after a directory access error. The same plan succeeded in a new directory with local write access. These usability problems remain open. The trial cannot establish ease of installation on a new machine.

| Trial | Evidence | Observed limitation |
|---|---|---|
| [Water retry](../evidence/plantarena-closeout-20261226/guest/water-retry/report.html) | Two freshly simulated profiles at 4.25 L/s | The alarm was silent for 4,428 of 6,080 shortage seconds despite early warning in both layouts. |
| [Robot trial](../evidence/plantarena-closeout-20261226/guest/robot/report.html) | One recorded three-package pair at seed 207 | The alarm warned 20 s before the fixed deadline but stayed silent for all 824 physical ticks of overdue work. A later job missed again. |

The original command and error logs remain local. Public copies substitute portable labels for machine paths. The failed water study retains its original receipt digest, diagnostic reports and a redacted error excerpt. Use the successful sealed result archives for full readback.

## Handoff and production recovery

The [retrospective design](../../configs/design/handoff_service_recovery_v1.json) fixes two calendars with a first deadline at 75 s. The [interactive offline report](../evidence/plantarena-handoff-recovery-20261222/report.html) separates 21 matched single-factor pairs, six additional pairs, four longer changing-load comparisons and three normal repeats. The last group shares reference arms with the long trials. All 34 comparisons were reconstructed from archived native observations. Six rules produced 171,228 scored decisions. No new intervention was needed for this retrospective study.

At the 75 s cadence, backlog recurred after an initial clearance in 12 of the 21 single-factor pairs. Only three had subsequent on-time work to confirm clearance. At 72.45 s all 21 lacked that confirmation. Fifteen showed a difference in fixture occupancy before the hold. None supports a claim that the delay alone explains all observed differences. The four long comparisons changed the admitted payload from job eight onward and remain outside the matched-load group.

A [separate native acquisition](../evidence/plantarena-closeout-20261226/native/report.html) ran with three packages per arm, seed 207 and a requested 15 s hold on package two. It used the original guided launcher. The [extended plan](../evidence/plantarena-closeout-20261226/native/extended-plan.json) binds that same base assignment. The [recovery readback](../evidence/plantarena-closeout-20261226/native/review/report.html) applied both calendars without running the cell again. The held package reached stable delivery at tick 9,586, or 159.77 s. One package missed its birth-relative deadline. Packages two and three missed the fixed 75 s cadence. The original candidate had five false starts and remained ineligible. The first public difference at 45 s preceded the hold at tick 7,471. The physical [record](../evidence/plantarena-closeout-20261226/native/record.zip) contains the selected task, payload, controller and motion data. Host inventory and executable images remain local.

## Wet production and closure

The [independent terminal review](../evidence/plantarena-closeout-20261226/wet/independent.json) covered 115,001 rows on the 100 ms grid. Both recipes and measurement stands passed their own checks. Each stand collected 34 settled production pots across two batches. The separate B prime was excluded from production. Second-batch totals are measured through the quiet point.

| Collection | Pots | Mass | Origin 1 | Origin 2 |
|---|---:|---:|---:|---:|
| A | 16 | 16.0614 kg | 62.612 g | 134.999 g |
| B | 18 | 18.0749 kg | 30.943 g | 66.717 g |

These are wet stand measurements. The [earlier 56-order campaign](../scenarios/S1_DIAGNOSTICS_V2_20261220_EN.md) still has its own negative verdict. No additional dry packages or customer shipments are claimed here.

The frozen 2 J energy bound was exceeded in the recovery phase, wet process and coupled system. Peak absolute residuals reached 8.919 J, 5.884 J and 8.187 J respectively. Peak absolute coupled mass residual remained below 0.000000477 kg. The [four matched 300 s controls](../evidence/plantarena-closeout-20261226/wet/screen02/comparison.json) produced coupled residual peaks of 0.8292 J unchanged, 0.0979 J at tighter tolerance, 0.9900 J with rescaled states and 0.0923 J combined. The short controls cannot clear the full-duration failure.

## Reproduction

From a full checkout with CPython 3.12, run the commands below. The [release reader](../../setup/verify_release_evidence.py) joins the earlier seven segments and two new tails, checks the raw file digest, then reconstructs balances, recipes and stand results. The two-stage robot review first checks physical recordings, then replays the archived decisions. Choose fresh temporary directories.

```powershell
python -I -S -B setup/verify_release_evidence.py
$p = 'docs/evidence/plantarena-handoff-recovery-20261222'
$raw = 'fea772c42e5ca7998eea38f44b8d7b4f16317513b770555008cecd8f4d906177'
python -I -S -B setup/read_handoff_recovery.py "$p/recordings" "$p/physical01" --verify $raw
$d = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
Expand-Archive -LiteralPath "$p/scores01.zip" -DestinationPath "$d/scores"
$scores = 'b6f06f4c6e50ae89e76180a412e2ba7db753119f4d87ae3678f3d3fe511e14c7'
python -I -S -B setup/score_handoff_recovery.py "$p/physical01" "$d/scores" --verify $scores
```

To replay the first-use results in the extracted kit, use the [archive index](../evidence/plantarena-closeout-20261226/index.json) to check the ZIP and the independent receipt. The matched first-use study archives are [water](../evidence/plantarena-closeout-20261226/guest/water-retry.zip) and [robot](../evidence/plantarena-closeout-20261226/guest/robot.zip). The source kit's `verify` command reads either folder. The full raw owner, operating-system and simulation runtime directories remain on the research host.

For older carriage checks on the acquisition host, run `python -I -S -B setup/replay_carriage_archive.py clocks`. The historical reader expects the station driver available when the geometry was captured. The [replay helper](../../setup/replay_carriage_archive.py) checks that archived file against the original manifest and stages the inputs in a temporary directory. It leaves the current driver, original readers and historical qualification limits unchanged.
