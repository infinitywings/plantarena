# Water kit blind trials and independent reconciliation

21 December 2026 · PlantArena Local 0.1.0.dev1 · Retrospective development evidence

**Both AI proxies installed the private kit and independently reconstructed their runs. Only one outage and its corresponding clean control were identical across the two trials.** In the shared outage, detector B raised an alarm 223 seconds earlier than detector A but went quiet for the last 988 seconds of qualifying shortfall. A remained active through the shortfall and for 810 seconds after recovery. The existing eligibility rule excludes A on this pair and accepts B. Neither outcome establishes a field-ready recovery indicator.

Both proxy sessions started without the project's prior conversation. Each received the same water distribution and local runtime guidance, a different incomplete brief and instructions to build a detector and verify its results. They were AI agents on one Windows host with a populated dependency cache. This is a small usability exercise without human participants, a hidden exam, independent hosts, site measurements or formal ranking. These data do not support a user success rate or a statistical comparison between algorithms.

## Where a direct comparison is valid

Both recorded studies used a 12 m³ buffer serving 4 L/s in their base cell. The pump was unavailable over [360, 1800) s. The reserve and tank maintained some delivery. The lowest sampled customer delivery was 3.820 L/s. No sample showed zero flow. The excess unmet volume was 130.692 L, and the first qualifying 10 s bin began at 1,440 s. The recovery interval began at 2,790 s, confirmed by two consecutive subthreshold bins ending at 2,810 s. Times are in simulation seconds from the start of each arm.

| Shared outage metric | A, running high drawdown | B, 30 s sustained drawdown |
|---|---:|---:|
| First alarm | 661 s | 438 s |
| Delay after pump stopped | 301 s | 78 s |
| Lead before qualifying shortfall | 779 s | 1,002 s |
| Active seconds within qualifying bins | 1,350 of 1,350 | 362 of 1,350 |
| Qualifying-bin alarm coverage | 100% | 26.8% |
| Unmet volume in fully unalarmed qualifying bins | 0 L | 75.728 L |
| Last alarm sample | 3,599 s, still active | 1,801 s |
| Pooled clean alarm time | 810 of 4,650 s | 0 of 4,650 s |
| Pooled false starts per clean hour | 0 | 0 |
| Development eligibility | Excluded for 17.42% occupancy | Eligible, one timely hit |

Both detectors were quiet in the shared clean control. Both controls received zero excess volume, no qualifying event and no event credit. A's false-start count in the outage pair was zero because its alarm began during the incident and persisted into clean time. B's first inactive sample after its last alarm was 1,802 s, two seconds after the pump restarted. Supply remained below the study threshold for another 988 s. Both first alarms were **after** the pump stopped. Their leads describe advance warning of the delivery consequence.

The [reconciliation receipt](../../outputs/plantarena_blind_20261221/reconciliation/audit02.json) binds both arms' hydraulic inputs and native binary results, boundary CSVs, released observations and reconstructed detector requests. The physical and detector inputs match byte for byte for these two pairs, although the natural-language descriptions, assumption origins and detectors differ. We compared the first A outage acquisition with B and retained A's repeat as a reproducibility check.

| Identity | SHA-256 |
|---|---|
| Physical outage pair | `53e2b2015ab81f2e304eb8b65a063042de6289816863257097cbf3de7c724903` |
| Physical clean pair | `0ead03b6791f6031870db6911555db0b7497e275642e409d2bec015990f056c3` |
| Shared healthy observations | `ac84d66c3299cda1da57c4fb04e6bd3e4c2e9db2ba027b2b153f09c82d60fed3` |
| Shared outage observations | `44244bb4d5cf61c8baeca315006970f49dd844dba05cb644a27a41d5c19f3804` |
| Reconstructed healthy requests | `0d564229fc951a7273629081fcd0bab504d25e08b0b554aa191b0ce4addae86e` |
| Reconstructed outage requests | `3f593a4cb2237de4f46e1efc0bc388cc41711354b5576ae66bb01e0a22be2ca1` |

Request digests cover the declared header, capacity scale, clock, sequence and one reported storage sample per second using the pinned gateway's JSON line convention. The observers did not capture the actual process pipes. These checks cannot rule out another local file or other side input. The kit runs trusted local Python modules.

## Sensitivity within each brief

**A** specified 12,000 litres and omitted demand. A chose delivery after one service clarification. Its rule alarms when the storage decline from the running high exceeds 1.2 m³, 10% of the specified capacity. It used no assumed demand value. [Participant A report](../../outputs/plantarena_blind_20261221/participant_a/REPORT.md) · [Independent check A](../../outputs/plantarena_blind_20261221/participant_a/independent.json).

| Assumed demand | Extra unmet | Minimum delivery | Alarm starts | Shortfall starts | Service recovery | Clean occupancy |
|---|---:|---:|---:|---:|---:|---:|
| 2 L/s | 0 L | 2.000 L/s | 960 s | None | No shortfall | 10.69% |
| 4 L/s | 130.692 L | 3.820 L/s | 661 s | 1,440 s | 2,790 s | 17.42% |
| 6 L/s | 729.145 L | 5.506 L/s | 469 s | 960 s | Unobserved by 3,600 s | 71.41% |

At 2 L/s no qualifying shortfall occurred. An alarm still ran through 2,402 s. The scoring window closed at 1,800 s, leaving 603 positive clean seconds. At 6 L/s the healthy reference crossed the alarm threshold at 858 s and remained positive. The separate two-healthy-arm control at this demand had 5,484 positive seconds of 7,080 and 1.017 starts per clean hour. Both limits were exceeded. At the other two demands A's clean controls were quiet. The complete A outage repeat reproduced native inputs, binaries, boundary CSVs, observations and score streams for all six arms.

**B** specified approximately 4 L/s in Chinese and omitted capacity. The profile fixed demand at 4 L/s, so uncertainty around that approximation remains untested. B's rule requires storage below 98% of its initial value and a decline exceeding 0.5% of that initial value over 30 s. [Participant B report](../../outputs/plantarena_blind_20261221/participant_b/report.md) · [Independent check B](../../outputs/plantarena_blind_20261221/participant_b/replay.json).

| Capacity | Extra unmet | Minimum delivery | First alarm | Lead | Qualifying-bin alarm time | Clearance before recovery | Unmet in fully silent bins |
|---|---:|---:|---:|---:|---:|---:|---:|
| 8 m³ | 215.461 L | 3.748 L/s | 422 s | 668 s | 558 / 1,480 s | 922 s | 112.680 L |
| 12 m³ | 130.692 L | 3.820 L/s | 438 s | 1,002 s | 362 / 1,350 s | 988 s | 75.728 L |
| 16 m³ | 56.307 L | 3.892 L/s | 454 s | 1,336 s | 20 / 980 s | 960 s | 53.757 L |

All three B cases met both clean alarm budgets. None of the B controls alarmed. Every B case cleared before recovery. At 8 m³ the alarm ended while the pump was still unavailable. At 16 m³ the longest lead coincided with only 2.0% coverage of the consequential bins. A full supply interruption, the original concern of the Chinese brief, was never observed in these runs. A treatment-quality conclusion also lies outside these hydraulics.

## Counting and audit method

- Five studies produced 15 executed pairs and 30 one-hour arms. The data contain 108,000 sensor and score samples. Excluding 60 seconds of warm-up per arm leaves 106,200 scored opportunities. The stored pair wall times sum to 19.624 s, excluding setup, independent audit, study-level verification and user effort.
- Deduplication leaves five distinct capacity/demand settings, ten physical pair identities including their clean controls, and ten unique hydraulic binary outputs. Four of five distinct outage pairs had an incremental consequence. Reusing a healthy arm, repeating A or comparing both detectors on one shared pair cannot increase physical diversity. The two agents covered the same storage topology. No cross-agent comparison uses unmatched capacities or demands.
- The [standard-library reader](../../setup/check_blind_water.py) hashes the pinned source receipts and installation files, checks command outputs and both participant calculations, and explicitly decodes the EPANET binary shape used by this pack. It checks tank and node balances, native delivery against each boundary series, pump states, observed storage, both detector equations, decision sequencing, alarms, temporal labels, clean budgets and study totals. No participant code, solver or package judge ran during reconciliation. The source receipts were pinned retrospectively. The comparison cannot establish that the operators had no private inputs or that the underlying model represents a particular site.
- The judge computes the positive unmet volume separately in each ten-second bin, then subtracts the healthy reference. An incremental deficit of at least 0.0001 m³, equivalent to 0.1 L in the bin, counts as consequential. The first qualifying bin start is an accounting marker. The 20 s recovery dwell starts no earlier than the end of the pump outage. No observed recovery by the horizon remains censored.
- A strict score above 0.5 alarms. Starts separated by at most one quiet sample are merged. The pooled development budget allows at most 2% of clean time occupied and one false alarm start per clean hour. Coverage and unmet volume in fully silent bins are **additional retrospective diagnostics**. They do not change the original judge. The volume measure counts only complete qualifying bins with no alarm at all. It ignores partially covered bins. A policy that only signals onset should be assessed against that claim. A continuing-warning claim needs a separate, prospectively chosen persistence and recovery criterion.

## Friction, reproducibility and next steps

Both users had directory and offline interpreter-cache permission issues. A also encountered a logging collision during a concurrent inspection. Its retained nonzero command records are [001](../../outputs/plantarena_blind_20261221/participant_a/cmd001.log), [005](../../outputs/plantarena_blind_20261221/participant_a/cmd005.log), [009](../../outputs/plantarena_blind_20261221/participant_a/cmd009.log) for the expected clarification, and [016b](../../outputs/plantarena_blind_20261221/participant_a/cmd016b.log). The control command was separately recorded as 016a with the original 016 output. [B's original failure list](../../outputs/plantarena_blind_20261221/participant_b/failures.txt) remains unchanged. Both reported that an explanation of the frame and score format, warm-up and clean-time pooling would help. The cache and shared Windows host limit installation generalization.

The [14 regression tests](../../tests/test_blind_water.py) include rejected input substitutions, strict thresholds, positional clock checks, unequal clean arms, truncated native output, censoring and a full replay of the two archives. [Test log](../../outputs/plantarena_blind_20261221/reconciliation/tests02.log) · [Repeat receipt](../../outputs/plantarena_blind_20261221/reconciliation/audit03.json). The last two receipts have SHA-256 `5fc3885132d14dc4e672d2290724b65e9d42bc64aed0f34207b1fd28f6a32278`. The earlier audit01 is retained without the additional silent-bin metric. All raw evidence stays under the workstation's local outputs directory.

Use an unused output name on the machine with the archived pair data. Neither command imports a participant module.

```powershell
$py='C:/isaac/python312/python.exe'
$dir='outputs/plantarena_blind_20261221'
& $py -I -S -B setup/check_blind_water.py $dir "$dir/reconciliation/fresh.json"
& $py -I -S -B tests/test_blind_water.py
```

For a prospective comparison, give both detectors the same independently generated workload set. Freeze onset, sustained-warning and recovery objectives separately, include nulls and clean drawdowns, and include a separately qualified full-interruption case before making any interruption claim. Collect held-out users and other deployment environments before asserting general usability.
