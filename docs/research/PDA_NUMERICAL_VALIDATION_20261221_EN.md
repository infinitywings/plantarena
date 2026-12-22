# When a hydraulic solver changes a detector result

21 December 2026 · Local Windows numerical study · Guarded water delivery

**The stored alarms reproduce. The original shortage timing is unreliable in these trials.** The first alarm on the 16 m³ guest case still starts at 366 s, but the calculated shortage begins at 1,420 s in the convergence checks and at 1,800 s in the original output. The alarm covers 385 of 1,300 affected seconds under the checks and 5 of 930 in the original record. Treat comparisons of physical consequences as withheld on the original standby traces.

## How the discrepancy was isolated

The [structural study](WATER_STRUCTURE_VERIFICATION_20261221_EN.md) kept a single customer, split tank paths and the same pump. Two alternative checked reserve connections were crossed with three demand values. Each design has an uninterrupted reference and a scheduled standby from 360 s inclusive to 1,800 s exclusive. The [guest panel](DEV5_RETURNING_GUEST_20261221_EN.md) instead fixes 3.97 L/s and uses three tank sizes. The two panels use different volume monitors. Repeated acquisitions, paired arms and alternate solver builds do not add topology families.

The modeled customer demands a constant rate *D*. With pressure head *p* in metres the declared relation is zero below 0 m, *D* above 8 m, and *D* × √(*p*/8) in between. The [predeclared structural screen](../evidence/plantarena-controller-20261221/structure/freeze.json) flags an absolute residual above 0.001 L/s during the 3,540 scored seconds. It checks the computed response against the pressure measured at the same time. The [guest guard](DEMAND_LAW_GUARD_20261221_EN.md) applies it separately to both arms.

1. **File precision.** Replaying through the installed EPANET 2.2 toolkit reproduced all twelve original binaries when the original filenames were used. At every step we also queried double-precision delivery and pressure before advancing. The discrepancy was already present in the doubles. In the high-demand downstream standby at second 851 the pressure was about 7.559 m. Reported delivery was almost 6 L/s while the equation gave 5.832 L/s. The outlet agreed with reported delivery. Merely checking node conservation missed the problem.
2. **Iteration history.** All 3,614 original departures occurred after one iteration. The 2.2 implementation initializes a new demand estimate from the full demand in [hydraul.c](https://github.com/OpenWaterAnalytics/EPANET/blob/v2.2/src/hydraul.c). The upper branch has a very steep gradient at the full-demand boundary in [hydcoeffs.c](https://github.com/OpenWaterAnalytics/EPANET/blob/v2.2/src/hydcoeffs.c). The original [hydraulic stopping test](https://github.com/OpenWaterAnalytics/EPANET/blob/v2.2/src/hydsolver.c) can accept very little flow change without checking the magnitude of this particular pressure-law residual. A small update can therefore coexist with an appreciable flow error.
3. **Causal control.** We rebuilt the two official release tags locally. In a third, isolated copy of 2.2 we changed only the eligibility to finish before the second iteration. The [independent source and trace review](../evidence/plantarena-controller-20261221/pda_review01/review01.json) verified the difference, all observed state times, iterations, original failures, physical balances and alarm arithmetic. The rebuilt 2.2 output files differed from the installed binaries. Their iteration counts agreed on 43,212 endpoints and maximum direct delivery disagreement was below 9.2 × 10⁻⁹ L/s.
4. **Release comparison.** The [2.3 release notes](https://github.com/OpenWaterAnalytics/EPANET/blob/v2.3/ReleaseNotes2_3.md) describe updated pressure-demand convergence tests. Its [solver](https://github.com/OpenWaterAnalytics/EPANET/blob/v2.3/src/hydsolver.c) checks a demand deviation of 0.0001 ft³/s, about 0.00283 L/s. That allows a larger residual than this study. A second diagnostic copy tightened only that convergence comparison to 0.00001 ft³/s. The separate deficit reporting threshold and the study limits were unchanged.
5. **Independent physics.** A [standby equilibrium calculation](RESERVE_EQUILIBRIUM_20261221_EN.md) solved the head and flow equations without running EPANET. It recovered the standby failure windows and found the large departures before the reserve opened. Integrating from the observed starting tank level also reproduced a material discrepancy in standby shortfall. Pump-on validation and field calibration remain open.

## Observations over the structural panel

Each complete setting has 12 arms, 43,212 hydraulic endpoints and 42,480 scored seconds. The count below concerns the original 0.001 L/s limit. It applies to this study's declared law.

| Implementation | Hydraulic accuracy | Completed arms | Seconds outside limit | Maximum residual, L/s |
| --- | ---: | ---: | ---: | ---: |
| Installed 2.2 | 10⁻⁴ | 12 | 3,614 | 0.167849 |
| Installed 2.2 | 10⁻⁵ | 12 | 890 | 0.167849 |
| Installed 2.2 | 10⁻⁶ | 12 | 890 | 0.167849 |
| Installed 2.2 | 10⁻⁸ | 2 | Incomplete | Ten convergence warnings |
| Rebuilt official 2.2 | 10⁻⁴ | 12 | 3,614 | 0.167849 |
| Diagnostic 2.2, minimum two iterations | 10⁻⁴ | 12 | 0 | 0.00000255 |
| Rebuilt official 2.3 | 10⁻⁴ | 12 | 77 | 0.002765 |
| Diagnostic 2.3, stricter local test | 10⁻⁴ | 12 | 0 | 0.000283 or less |

The [installed sweep](../evidence/plantarena-controller-20261221/pda03/report.json) used a text option for 10⁻⁵ and direct toolkit settings for 10⁻⁶ and 10⁻⁸. The 2.2 [text parser](https://github.com/OpenWaterAnalytics/EPANET/blob/v2.2/src/input3.c) enforces a lower bound of 10⁻⁵. API settings were read back after opening. The report header is generated before those calls. The saved direct CSV does not itself attest to the selected option. All ten failed arms retain warning time and partial measurements.

In the high-demand downstream pair the original version reported 822.168 L incremental shortage. The minimum-two copy found 757.887 L. The main change is in the reference. Its original shortage was about 0.0002 L, while the diagnostic copy yielded 78.199 L. The case shortage changed from 822.168 to 836.086 L. Subtraction matters. An alarm that starts at 362 s in both runs has a different physical warning lead.

The [version comparison](../evidence/plantarena-controller-20261221/versions01/report.json) uses *recovery* internally for the first two quiet blocks after standby. If there is no event this field is only a search boundary. Use the independent reader's *shortage_recovery_s*, which remains null in that case. An unresolved recovery also remains undefined. Do not count an alarm on a no-event trace as a true positive.

## How much the returning guest result changes

The same drawdown rule and budgets were applied to the recorded signals from each variant. A [separate reader](../evidence/plantarena-controller-20261221/guest_pda_review01/review02.json) reconstructed all 43,200 original detector values and then the same logical detector over the other traces. These checks did not call the participant. The original onset differences are not explained by changed detector scores. In the 16 m³ case all alarm values remained identical.

| Capacity | Original extra loss | Local 2.3 diagnostic | Original onset | Diagnostic onset | Original active coverage | Diagnostic active coverage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 m³ | 209.490 L | 219.953 L | 1,090 s | 910 s | 552 / 1,470 s | 735 / 1,650 s |
| 12 m³ | 125.493 L | 141.317 L | 1,450 s | 1,170 s | 355 / 1,320 s | 635 / 1,600 s |
| 16 m³ | 51.165 L | 71.408 L | 1,800 s | 1,420 s | 5 / 930 s | 385 / 1,300 s |

The alarm started at 366 s in all three standby cases. Clearance changed from 1,642 to 1,645 s for 8 m³ and stayed at 1,805 s for 12 and 16 m³. The warning still ended before service recovered. Controls had no event. The [independent local-limit check](../evidence/plantarena-controller-20261221/limit_review01/review01.json) verified all 129,636 endpoints in 18 pairs spanning the two panels. Onset, recovery, affected block count and alarm overlap agreed with both the minimum-two copy and official 2.3. The largest unmet-volume difference was 0.00378 L versus minimum-two and 0.06363 L versus official 2.3. Four low-demand structural pairs retained roughly 0.00004 L numerical residue each without a qualifying event. The three neutral guest pairs had exactly zero excess.

## Decision and reproduction

Keep the original outcomes, release identities and [coverage analysis](DEV4_SERVICE_COVERAGE_20261221_EN.md). Separate trace reproducibility, solver consistency, service consequences and a detector's eligibility. A guard failure withholds physical comparison. A successful guard is only one piece of the admission evidence. Neither diagnostic library is installed, packaged or recommended as a general solution. An independently calibrated reference, additional operating ranges and matched solver versions are required before physical rankings.

The [first comparison](../evidence/plantarena-controller-20261221/pda01/report.json) failed the original binary check because the absolute input filename entered the file header. The [second comparison](../evidence/plantarena-controller-20261221/pda02/report.json) left the per-arm working directory too early. The last unassigned file and both scripts are preserved in their respective acquisition folders. The third run kept each original filename and the same directory throughout that arm. The [guest review setup error](../evidence/plantarena-controller-20261221/guest_pda_review01/review01.json) is also preserved.

Reproduction on the acquisition host requires the archived suites, the two release source trees and binaries, Windows x64, WNTR 1.3.2, and the original Python environment. The [release driver](../../setup/pda_version_trial.py) pins both upstream commits. In `outputs/plantarena_plc_20261221/epanet_sources`, the trees are `v2.2` and `v2.3`. Clean release libraries were built with CMake, Visual Studio 2022 x64 Release and the epanet2 target into `build2.2` and `build2.3`. No installation was performed. The [guest comparison](../../setup/pda_guest_trial.py) and [diagnostic branch](../../setup/pda_local_limit.py) require the exact existing library copies in versions01. The local-limit run uses the name original_23 only for its API selector. Its own binary and single source change are bound to a [distinct build receipt](../evidence/plantarena-controller-20261221/limit01/build.json).

Run the following on a copy of the acquisition archive with unused output filenames. The three offline readers use no external simulator. Their input archives and fingerprints are fixed by design.

```powershell
$py = 'outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$d = 'outputs/plantarena_plc_20261221'
& $py -I -S -B setup/audit_pda_versions.py --output "$d/pda_review01/recheck02.json"
& $py -I -S -B setup/audit_guest_pda.py --output "$d/guest_pda_review01/recheck03.json"
& $py -I -S -B setup/audit_pda_limit.py --output "$d/limit_review01/recheck02.json"
```

The raw hydraulic binaries, direct CSVs, reports, unsuccessful attempts and local build trees remain on the host. Compact receipts prove neither field fidelity nor unseen-family performance.
