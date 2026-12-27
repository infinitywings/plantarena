# Where recovered material went in the second charge

22 December 2026 · live05 · simulation time 0 through 6,430 s · diagnostic only

Both lines drew material from both recovery origins and transferred it into their reactors. At this checkpoint neither line had delivered those tracers to the buffer or filling outlet above the observation threshold. This result gives no credit for finished product, robotic handling or customer delivery. The three original energy failures still disqualify this run.

[Independent ledger](../evidence/plantarena-recovery-20261222/joint/live05/charge10.json) · [Owner checkpoint](../evidence/plantarena-recovery-20261222/joint/live05/live05-prefix10.json) · [Earlier cleaning and admission windows](WET_RELEASE_AND_CIP_20261222_EN.md)

## Material path

The reader tracks signed mass for each of the two extraction origins. Both return intervals together admitted 1.903140 kg and rejected 0.057660 kg. A return interval can contain material from both origins. The first crossings at admission occurred at 3,295.3 and 5,047.3 s. For each downstream meter, the reader subtracts its value at the new charge boundary. A crossing requires an increase greater than 1 mg. Measurements are 100 ms apart. Equal timestamps do not resolve the order between observations.

| Observation | Line A | Line B |
|---|---:|---:|
| Scheduled second charge (s) | 6,000.0 | 6,060.0 |
| Stock command (s) | 6,041.2 | 6,180.5 |
| First stock crossing for both origins (s) | 6,041.4 | 6,180.7 |
| Total stock admitted since schedule (kg) | 11.75652 | 5.56432 |
| Origin 1 and 2 through stock meter (g) | 83.945 / 180.996 | 39.636 / 85.461 |
| Transfer command (s) | 6,280.6 | 6,410.8 |
| First reactor crossing by origin (s) | 6,280.9 / 6,280.9 | 6,411.2 / 6,411.1 |
| Origin 1 and 2 in reactor at 6,430 s (g) | 48.062 / 103.628 | 3.024 / 6.520 |

Line B crossed the detection threshold for the second origin one sample before the first. The quantities at 6,430 s are snapshots during transfer. Adding stock throughput to reactor inventory would double count the same material. The largest per-origin discrepancy across the two line mixing accounts was below 1.6 × 10⁻¹¹ kg. Small signed residuals remain in the evidence.

## Failures retained

The [first reader](../evidence/plantarena-recovery-20261222/joint/live05/charge09-first-reader.zip) rejected the 6,200 s checkpoint on an exact floating-point comparison. The [failure record](../evidence/plantarena-recovery-20261222/joint/live05/charge09-initial-failure.json) shows 6,041.399999996696 s and tick 60,414. The corrected reader requires the same tick, a finite timestamp and agreement within the prior 10⁻⁷ s clock tolerance. The [retry](../evidence/plantarena-recovery-20261222/joint/live05/charge09-retry.json) and [archive check](../evidence/plantarena-recovery-20261222/joint/live05/charge09-archive.json) retain the original observation. The simulation and acceptance limits stayed fixed.

The 2 J bound failed first for phase energy at 2,878.7 s, whole-system energy at 2,879.1 s and wet energy at 3,419.9 s. The [numerical investigation](WET_ENERGY_SCREEN_20261222_EN.md) remains separate. A consistent origin ledger cannot clear these failures.

## Offline reproduction

From the repository root with CPython 3.12, run the following commands in PowerShell.

```powershell
$env:PLANTARENA_WET_OBSERVE = '1'
python -B -m unittest discover -s tests -p 'test_second_charge.py'
python -I -S -B setup/verify_charge_archive.py
```

The [archive check](../../setup/verify_charge_archive.py) reconstructs 64,301 observations from six archived segments and compares the [reader](../../setup/review_second_charge.py) output against the retained ledger. Only the transport digest for a temporary joined archive is excluded. Expect `archive_reproduced=true`, `verified=false` and `whole_testbed_qualified=false`. Preserve those distinctions in subsequent reports.
