# Elevated water delivery and the limits of a one-hour comparison

22 December 2026 · Development evidence · No field calibration or ranking

The same short brief can imply different physical layouts. In eight matched demand and storage settings, the shared main produced 87.21–324.15 L more additional shortage than two separate pipes. Shortage began 200–290 s earlier in every matched comparison. Only one of eight shared layouts confirmed recovery within the hour, compared with six of eight direct layouts.

[English report](../evidence/plantarena-gravity-20261222/report.html) · [Native study](../evidence/plantarena-gravity-20261222/elevated01.zip) · [Revised source kit](../evidence/plantarena-gravity-20261222/revised/PlantArena-gravity-source.zip) · [Guide](../../distribution/plantarena-local/gravity/START_HERE.md)

## What was generated

The [design](../../configs/design/elevated_delivery_v1.json) crosses eight settings with one direct tap, two direct taps and two taps on a shared main. Every supply path traverses the elevated tank. Its floor is 6 m above the outlets. Initial depth is 3 m within a working height of 4 m. Each direct branch is 12 m long with a 120 mm diameter. The shared main adds 45 m of 90 mm pipe. There is no reserve feed or automatic level controller. The observations test a specified change in hydraulic resistance with equal demand shares. They cannot establish a universal penalty for shared pipes.

The [commissioning trials](../evidence/plantarena-gravity-20261222/commission01.zip) are separate. Each primary pair uses the same geometry, total demand and storage in both arms. One arm follows an uninterrupted pump schedule. The other places the pump on standby from 360 to 1,800 s. The first 60 s are warm-up. The ten-second shortage measure sums the positive shortfall for each tap after integrating delivery within the interval. A difference of at least 0.1 L qualifies. Two consecutive clear intervals after restart establish incremental recovery. The public instrument releases stored volume once a second.

All 24 primary pairs passed the native reader. Three reverse-order repeats matched the input, binary, exported observations and scores. Repeats add no independent configurations. The [structural comparison](../evidence/plantarena-gravity-20261222/contrast.json) also identifies two demand and capacity matches with the earlier split-storage family. Changes in reserve, control and flow path limit that comparison to description.

## What the alarm counts miss

The five monitors produced 849,600 scored decisions. Each saw the same observations. The 24 pairs contain 54,000 seconds of qualifying incremental shortage.

| Monitor | Timely and eligible pairs | Silent seconds during shortage | Alarm seconds in clear periods |
|---|---:|---:|---:|
| Rolling drop | 24 | 36,247 | 0 |
| Inventory | 9 | 99 | 5,740 |
| Previous guest rule | 21 | 10,601 | 0 |
| Always on | 0 | 0 | 98,890 |
| Always quiet | 0 | 54,000 | 0 |

The rolling rule often cleared while a shortage continued. The inventory rule was timely in 22 pairs and eligible in 11. Nine met both requirements. Report these dimensions separately. The fixed public and interactive selector study remains a [separate experiment](BOUNDARY_EVALUATION_20261222_EN.md). This new family has yet to enter that assignment.

A [guide-only automated guest](../evidence/plantarena-gravity-20261222/guest.md) supplied an incomplete Chinese brief specifying two taps and 240 L/min. With alternatives enabled, the tool retained 4 L/s total flow and showed an assumed 12 m³ tank. The guest wrote a [new rule](../evidence/plantarena-gravity-20261222/guest-rule.json). Its two identical alarm traces started at 373 s. On direct service, it remained active for 440 s after recovery at 3,160 s and failed the occupancy gate. The shared case had no observed post-recovery interval and passed the original gate. This difference illustrates unequal opportunities to observe persistent alarms.

The [original trial](../evidence/plantarena-gravity-20261222/guest01.zip) preserves the initial CSV interpretation error. The revised guide distinguishes requested flow from the pressure-dependent prediction in `ideal_lps`. Independent CSV calculations are approximate. Use native binary records and ten-second integration for the official check. This trial used a supplied environment and local engine. It provides no estimate of first-time human installation success.

## Numerical and recovery checks

The [independent calculation](../evidence/plantarena-gravity-20261222/reference01.json) solves the same pump, storage and outlet laws with a separate continuous model at 1, 0.5 and 0.25 s. Peak depth difference was 0.1533 mm. The maximum difference in integrated additional shortage was 0.1364 L rounded up. No event bin, recovery, warning or eligibility changed. Three individual alarm samples differed. The lowest native level was 0.1591 m against a 0.15 m bound. These checks establish limited numerical consistency under the assumed laws.

The original hour ended with 13 confirmed recoveries and 11 unresolved. A [separately specified exploratory extension](../../configs/design/elevated_recovery_extension_v1.json) continued the independent model to 14,400 s. All 24 pairs retained their first-hour decisions. The [first attempt](../evidence/plantarena-gravity-20261222/tail01.json) used a wrong configuration key. The [corrected run](../evidence/plantarena-gravity-20261222/tail02.json) agreed on service outcomes at 1 and 0.25 s. Ten unresolved cases subsequently cleared and supplied 300 s of clean observation. One did not.

In case 015, a 10 m³ tank supplies 5 L/s through the shared main. Even the uninterrupted reference crossed the shortage threshold at 6,530 s. By 10,670 s the difference between the two arms had cleared, while absolute shortage persisted. Predicted equilibrium shortfall is 0.1964 L per ten seconds. Post-recovery alarm occupancy is undefined here. A missing or impaired follow-up must remain distinguishable from an observed zero. These four-hour projections confer no new EPANET credit. The one-hour record stays unchanged.

## Reproduce the evidence

Use CPython 3.12 from a checkout. The following PowerShell example creates a fresh review directory outside the evidence. The final projection uses the repository and preserved study files. The source kit includes the first-hour reference calculation. Its revised ZIP has SHA-256 `68af35e730132ace3598748984b2ca8ce1b1a730481dedba93540752d300b48b`. New native runs require the separately provisioned diagnostic engine and dependencies listed in the guide.

```powershell
$proof = 'docs/evidence/plantarena-gravity-20261222'
$dir = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $dir | Out-Null
$zip = "$proof/elevated01.zip"
if ((Get-FileHash $zip).Hash -ne 'fad4f019661e4e3a9b1cdf5bb0b705f58e4b654a371af4be714bff2702b1551f') { throw 'Unexpected archive' }
Expand-Archive -LiteralPath $zip -DestinationPath "$dir/study"
$plan = '6f6ed33c223ce075b331f09582196fc6ee837e55e1cf22aec741a0aa70748356'
$receipt = '13c47fbc98d49dd926b16c8be18087867d4946dda8fd5fd51871210ea2c59aa9'
python -I -S -B setup/service_study.py verify --folder "$dir/study" --plan-sha256 $plan --receipt-sha256 $receipt
python -I -S -B setup/compare_gravity_reference.py "$dir/study" --output "$dir/first-hour.json"
python -I -S -B setup/extend_gravity_reference.py --output "$dir/four-hours.json"
```

Compare the generated files to [reference01.json](../evidence/plantarena-gravity-20261222/reference01.json) and [tail02.json](../evidence/plantarena-gravity-20261222/tail02.json). Preserve failed attempts, the observation horizon and the denominator when interpreting future variants.
