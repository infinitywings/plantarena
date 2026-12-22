# Where the previous batch remains during the second thermal hold

22 December 2026 · live05 · 76,001 wet observations through 7,600 s · Ineligible

**Both reactors completed their second thermal hold. The previous batch still occupies the downstream path.** The first three energy failures remain in force. At this checkpoint neither second recipe had entered release. No second dose, package, customer delivery or whole-plant qualification is inferred.

[Changeover inventory](../evidence/plantarena-recovery-20261222/joint/live05/inventory10.json) · [Thermal reconstruction](../evidence/plantarena-recovery-20261222/joint/live05/hold11.json) · [Owner observation](../evidence/plantarena-recovery-20261222/joint/live05/live05-prefix11.json) · [Origin history](SECOND_CHARGE_ORIGINS_20261222_EN.md)

## Two different inventory boundaries

The [controller](../../sim/materialflow/release_hold.py) uses a planning allowance of 1.75 kg for the buffer and receiver together. The release interlock reads the receiver alone, along with the discharge, dosing and settling states. Its mass threshold is 1.99775 kg. Substituting the combined inventory into the interlock would create a false hold on line A. The actual release reading remains an open measurement.

| At the second charge | A · R1 to R2 | B · R2 to R1 |
|---|---:|---:|
| Time (s) | 6,000 | 6,060 |
| Receiver alone (kg) | 1.704958 | 1.480471 |
| Buffer plus receiver (kg) | 2.200253 | 1.971141 |
| Difference from the planning allowance (kg) | +0.450253 | +0.221141 |
| Physical inventory including connection and both hoses (kg) | 2.295318 | 2.066208 |
| Inactive hose included above (kg) | 0.035082 | 0.035082 |
| Upstream pipe outside this boundary (kg) | 0.024989 | 0.024989 |

The [inventory reader](../../setup/audit_charge_inventory.py) balances the buffer with its outgoing connection and the receiver with both hoses. The maximum discrepancy in either local account through 6,430 s was below 1.096 × 10⁻⁷ kg for liquid and 8.335 × 10⁻¹⁸ kg for the marker. At the start of the second recipe the retained receiver liquid had marker-equivalent shares of 0.29419 and 0.58930. The nominal stock marker is 2 ppm. These readings cannot identify the age or purity of a finished product.

The first cycle ended with 18 A pots and 16 B pots plus a 0.258567 kg B prime. The first A pot had a share of 0.28391 against 0.29419 in the receiver at grant. The first B opening was a prime with a share of 0.50935 against 0.58930 in its receiver. The first B product pot reached 0.58930. The reader includes settling in the measured dose. Pre-grant and post-quiet liquid together totalled 1.0156 mg on A and 0.9502 mg on B. These gross masses have no recovered-origin credit. Grant checks against actual inventory supplement the separate controller audit of lagged public inputs.

## Second thermal cycle

| Observation | A · R2 | B · R1 |
|---|---:|---:|
| Setpoint (K) | 333.15 | 328.15 |
| First physical observation within ±1 K (s) | 7,156.5 | 7,204.6 |
| First sensor observation within ±1 K (s) | 7,157.5 | 7,205.6 |
| Uninterrupted physical time in band before cooling (s) | 241 | 181 |
| Sensor time in band before cooling (s) | 240 | 180 |
| Cooling began (s) | 7,397.5 | 7,385.6 |
| Temperature at checkpoint (K) | 323.140 | 319.619 |
| Cooling energy from entry (kJ) | −803.28 | −766.55 |
| Recovered origins 1 and 2 in reactor (g) | 75.516 / 162.823 | 36.109 / 77.856 |

The [independent calculation](../../setup/check_changeover_hold.py) includes the sample that starts the dwell and excludes the first cooling sample. Each sensor reached the lower edge 1.0 s after its physical counterpart. The second-charge buffer and receiver totals stayed constant through 7,600 s. Neither line had cooled to the 309.15 K release threshold.

The planning equation aims for stock shares 0.60 and 0.30 after blending. Holding the estimated delivery constant and using the measured charge inventory and marker yields 0.59267 and 0.30409 under perfect mixing. This calculation omits pipe retention and sequential withdrawals. It isolates an assumption worth checking at release. Compare the measured mass and composition immediately before the release command, the contents of each hose and each closed collection interval. The applicable [stand reader](../../setup/audit_recovered_stands.py) separately checks production receipts, priming, remaining liquid and rack limits.

## Evidence and limits

The seventh [archive](../evidence/plantarena-recovery-20261222/joint/live05/rows64301-76000.zip) adds 11,700 rows to the six prior segments. The merged byte stream is 654,067,042 bytes with SHA-256 `451471d1240234117d75ddda99d3eb4480e59d5d7f1ccdcb615debfece8debdb`. The checkpoint retained peak energy residuals of 8.906 J for the recovery phase, 5.884 J for the wet plant and 8.179 J for the complete coupled balance. Each exceeds its 2 J bound. The peak whole-system mass residual was 4.77 × 10⁻⁷ kg. The owner numerical comparison remains separate.

Reproduce in PowerShell from the checkout with CPython 3.12. The readers consume the archives only.

```powershell
python -I -S -B setup/audit_charge_inventory.py
python -I -S -B setup/check_changeover_hold.py
$env:PLANTARENA_WET_OBSERVE = '1'
python -S -B -m unittest discover -s tests -p 'test_charge_inventory.py'
python -S -B -m unittest discover -s tests -p 'test_changeover_hold.py'
```
