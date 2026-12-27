# Guest 01 | Water delivery during standby

> I want to spot abnormal water delivery to two equally served customers. We have a pump, a tank and parallel filters. I do not know where the backup line joins.

I used START_HERE.md and the supplied CLI with a prepared environment. My detector in detector.json requires both less than 65% stored and a 30-second drop of 0.3% of capacity (36 L). I chose these thresholds before running. A fast drawdown at lower storage could give early warning. The detector sees only tank storage.

## Planning

I ran the CLI example and plan --help. I edited only stored_volume in example.json, saving as detector.json in UTF-8 without a BOM. Each plan command used a new output name. All four input failures exited 2. The complete messages include the exact briefs.

1. Original wording gave “Specify one filter or two parallel filters.” See original-message.txt.
2. Adding --filters 2 --outlets 2 --reserve-join both gave the same prompt. See plan-message.txt. I kept these options thereafter.
3. Writing “two parallel filters” gave “Specify one customer or two customers sharing a total demand equally.” See plan2-message.txt.
4. Using that customer wording gave “Clarify the unknown quantity in a separate sentence” even though the backup sentence was separate. See plan3-message.txt.
5. I removed the backup sentence and kept --reserve-join both. See plan4-message.txt. The join is unknown in the real brief, although the planner marks the two explicit choices as certain.

I checked both cells in plan4.json before running. Two identical parallel filters connect the pump outlet to the manifold. The reserve connects to either end. Each customer requests 2 L/s. I accepted the defaults of 4 L/s total and a 12 m³ tank initially 75% full, the catalogue pump and level protection, and the scheduled 6–30 minute standby. These are simulation assumptions.

## Commands

Use absolute paths for acquisition Python ($py), base CPython 3.12 ($python), and a fresh sibling output folder ($g). Run from the guide folder with the supplied PLANTARENA_EPANET23_DLL set. Reuse detector.json for a replay. Replace the printed pins for a new run.

```powershell
$cli = "$PWD/setup/water_family.py"
$read = "$PWD/setup/review_water_family.py"
& $py -I -B $cli example --output "$g/example.json"
& $py -I -B $cli plan --help
$brief = 'I want to spot abnormal water delivery to two customers sharing a total demand equally. We have a pump, a tank and two parallel filters.'
& $py -I -B $cli plan --brief $brief --filters 2 --outlets 2 --reserve-join both --candidate "$g/detector.json" --output "$g/plan4.json"
$pin = '8310184618a0a7cddffbd7006e255871dc997ce8e87a4bc494e502d785fd8722'
& $py -I -B $cli run --plan "$g/plan4.json" --plan-sha256 $pin --output "$g/retry"
$receipt = 'dc461fb9ccb6b47578d0a1bc072a215f1dd26d57218d1e797e51626addb8fad4'
& $python -I -S -B $read "$g/retry" --receipt-sha256 $receipt --output "$g/audit.json"
```

## Evidence

Initial directory creation required permission. The first run used results and reported reference:PermissionError in case_001. Both acquisition and independent review exited 3, leaving one failed pair and one verified. Its pin is 261044fa83d2079f2efec8c29b11241dcd553765783c40b5e27e5941b488b395. See unverified-audit.json. The approved retry used the same plan in a new folder. Both attempts emitted a WNTR pkg_resources deprecation warning. Messages and stderr are retained.

The retry and independent reader both exited 0. See retry/report.html and audit.json. Both pairs verified across 42,480 scored decisions. The reader checked recorded evidence without re-executing the detector. No formal rank was issued.

| Reserve | Extra unmet demand | Per outlet | Onset | Recovery | Detector silent during shortage |
| --- | ---: | ---: | ---: | ---: | ---: |
| Downstream | 138.01 L | 69.01 L | 1,170 s | 2,730 s | 927 of 1,560 s |
| Upstream | 141.24 L | 70.62 L | 1,170 s | 2,760 s | 956 of 1,590 s |

Both references had zero shortfall. Values are rounded independently. My detector warned 473 seconds early in each setting with zero false starts and zero clean alarm seconds. It was silent for most of the shortage. This supports an early warning only.
