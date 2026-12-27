# What an early warning missed in the decimal water study

**The guest detector gave a timely warning in all three maintenance cases. At 16 m³ the alarm covered only 5 of 930 affected seconds.** At each capacity the alarm cleared more than 15 minutes before the first qualifying recovery window. The [recomputed supplement](../evidence/plantarena-controller-20261221/coverage01/guest02.json) retains all original detector decisions and eligibility outcomes.

## Three capacities under the same demand

A new-user proxy specified a customer demand of 14.292 m³/h. The reviewed decimal profile preserved exactly 3.97 L/s, or 0.00397 m³/s. Tank volume was unspecified. The guarded development study varied that assumption across 8, 12 and 16 m³. At each capacity the pump entered standby from second 360 to 1800. In each test the first new alarm began at second 366. No case had a subsequent alarm.

| Capacity | Shortage onset | First inactive second | Recovery starts | Confirmed at | Silent gap to recovery | Alarm active during qualifying blocks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 m³ | 1,090 s | 1,642 s | 2,560 s | 2,580 s | 918 s | 552 / 1,470 s (37.55%) |
| 12 m³ | 1,450 s | 1,805 s | 2,770 s | 2,790 s | 965 s | 355 / 1,320 s (26.89%) |
| 16 m³ | 1,800 s | 1,805 s | 2,730 s | 2,750 s | 925 s | 5 / 930 s (0.54%) |

All three warnings were active at shortage onset. The 16 m³ case had the longest lead of 1,434 seconds and the smallest overlap. A comparison based solely on lead time would obscure this reversal.

| Capacity | Net excess unmet volume | Qualifying excess | In wholly silent blocks | Silent share of qualifying excess | Full / partial / silent blocks |
| --- | ---: | ---: | ---: | ---: | ---: |
| 8 m³ | 209.490 L | 209.209 L | 109.831 L | 52.50% | 55 / 1 / 91 |
| 12 m³ | 125.493 L | 125.089 L | 72.980 L | 58.34% | 35 / 1 / 96 |
| 16 m³ | 51.165 L | 50.615 L | 49.585 L | 97.97% | 0 / 1 / 92 |

The three matched neutral controls had no incremental shortage and zero active alarm seconds. The original development decision remains `NO_EVENTS` in these cells. Their coverage fractions, recovery times and clearance leads are undefined. Within each capacity, both neutral arms exactly matched the maintenance reference's input, hydraulic binary, boundary ledger, public observations and scores. The repeated reference does not supply an additional independent sample.

## What ended the alarms

The guest rule watches net tank drawdown at 1 Hz. It activates after six consecutive drops greater than 0.9925 L per sample, a quarter of nominal demand. It clears after five consecutive samples at or below that rate. Reading the original tank volumes and pump commands explains two distinct cases.

- At 8 m³, net drawdown slowed below the threshold for five seconds while the pump was still off. The alarm cleared 158 seconds before pumping resumed. The first wholly silent ten-second block after clearance, [1650, 1660), still had 2.315 L of additional unmet delivery.
- At 12 and 16 m³, the tank began refilling. Five samples later the alarm cleared. During [1810, 1820), the first wholly silent block after that clearance, the customer was still short by 1.706 L and 1.018 L respectively.

The detector uses tank inventory. The service criterion uses the simulated customer's delivered flow. These two signals recover at different times. The gap measures persistence relative to this service definition. An operator might separately latch or acknowledge an alarm, which this detector interface does not model.

## Measurement and limitations

The [offline reader](../../setup/review_decimal_coverage.py) first requires trusted original receipt hashes, an exact file inventory and the [v2 verifiers](../../sim/profile_demo/intake_precision.py). It reuses the unchanged [service coverage definitions](../../sim/profile_demo/service_coverage.py) and checks the same outcomes using decimal arithmetic on the serialized boundary records. Source units, demand literals, both EPANET inputs, profile copies, boundary rows and judge flows must agree. Decimal checks concern the stored input and output values. Hydraulic simulation still uses finite-precision arithmetic.

The 60-second warmup is excluded. Each ten-second block first sums delivery, then applies the positive part of requested minus delivered volume in each arm. A block qualifies if case unmet volume minus reference unmet volume reaches at least 0.1 L. Alarm overlap counts actual positive seconds with no gap filling. Litres stay attached to whole blocks. A partly covered block makes no claim about which seconds accounted for its loss. Recovery begins at the first two consecutive nonqualifying blocks after the intervention and observed onset. Confirmation arrives at the end of that 20-second dwell. Subthreshold deficits can remain.

The new persistence fields follow the first in-event alarm until its first inactive sample, even if a later alarm reappears. This differs from the existing final-alarm statistic when alarms repeat. A warning may also start late and remain active until recovery, so onset coverage and missed seconds are reported separately. When recovery is right-censored, the observed first clear can be reported but its lead to recovery is unknown. The original event matching and eligibility decisions are unchanged.

The [regression tests](../../tests/test_decimal_coverage.py) verified all 2,124 ten-second blocks and 42,480 scored decisions across the six guest pairs. The guest used a strict greater-than comparison for shortage, while the approved definition includes equality. There were no ties. The guest's nonnegative warning-lead convention and the original strictly positive convention agree here because all observed leads are positive. All reference deficits were zero, so the guest's sum of signed increments in silent blocks equals its sum of positive increments. The supplement distinguishes those quantities for other records. No guest program was executed.

Separate pinned archival checks at 2.0000000001 and 5.9999999999 L/s preserved no incremental shortage and unobserved recovery, respectively. The reader refused the original shared-pipe topology, a changed literal with a recomputed receipt, and a wrong external pin. All 13 tests passed with native archive access. The first local calculation and the repeated readback agreed on all values apart from the reader digest after hardening the input checks. The three paired capacities represent one detector, one schedule and one family. They support no population estimate, detector ranking, fresh acquisition claim or production qualification.

## Reproduce on the acquisition host

Use the matching checkout and Python environment with the original WNTR dependencies. Run from the repository root. The original six native pairs are required. The small JSON report alone cannot reconstruct the raw trajectories. Use a fresh output filename.

```powershell
$python = 'outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$g = 'outputs/plantarena_dev4_guest_20261221'
& $python -I -B setup/review_decimal_coverage.py `
  --study "$g/study2" --receipt-sha256 c7e0303313802b4a5ea9cbd24f0f9de80bfdc172bb19b4780c62268fce3f7c3a `
  --clean "$g/clean" --clean-receipt-sha256 486a93838a0f01c783896c013c4ac9ef80beeb4f21522183914c2f227e501891 `
  --guest-sums "$g/GUEST-SHA256SUMS" --guest-sums-sha256 336fdce1953dfc821a9fe6c17d4c8db3d39a37e085f04e654de6e67147705d13 `
  --output outputs/decimal-service-recheck.json
$env:PLANTARENA_DECIMAL_EVIDENCE = (Resolve-Path outputs).Path
& $python -I -B tests/test_decimal_coverage.py -v
```

For another pinned guarded decimal v2 study, supply only `--study`, `--receipt-sha256` and `--output`. The matched clean comparison is optional and requires the original plan, detector and matching reference. The guest checksum comparison is specific to this recorded six-pair audit. The CLI does not run submissions, start EPANET, alter source evidence or change a development verdict.
