# Local water evaluation releases

22 December 2026 · Windows x64 · Private local artifacts

## Choose an evidence path

**Use the offline kit to try the workflow.** The [installed dev6 command](../../distribution/plantarena-local/dev6/README.md) accepts a short description, an incomplete tank specification and a trusted detector. A screened result can have a valid detector receipt and an invalid physical comparison. The original numeric output stays intact. An absent event leaves event metrics undefined.

**Use the diagnostic checkout to investigate hydraulic sensitivity.** The [converged pilot](CONVERGED_WATER_PILOT_20261221_EN.md) ran a separate local modification of EPANET 2.3 on the three assumptions in one reviewed user plan. The original participant module ran in nine independent processes. Six distinct native histories produced 32,400 raw scores and 31,860 scored seconds. The two judgments per capacity reuse a common reference. Counting it twice gives 42,480 paired opportunities, with no extra independent coverage.

The [independent reader](../../setup/audit_converged_water.py) checks the original brief, graph, unchanged detector interface, both judge outputs, input fingerprints, instrument releases, native pressure law and ABI scores. A [first read](../evidence/plantarena-controller-20261221/converged_check01/check01.json) wrongly assumed a single manifest subsystem. The [corrected read](../evidence/plantarena-controller-20261221/converged_check01/check02.json) selects the hydraulic subsystem by resource and preserves the other interfaces. First attempts for missing numeric imports and an integer/float boundary are preserved with the acquisition. The [active-water analysis](ACTIVE_WATER_REFERENCE_20261221_EN.md) includes the high-demand reference's own shortfall. Check-valve switching near zero head remains an open validation issue.

## Offline installation

The local [combined ZIP](../../outputs/plantarena_offline_20261221/PlantArena-Local-dev6-offline-win-x64.zip) is 91,040,914 bytes. It contains the original application wheel, 24 unmodified dependency wheels, the [companion installer](../../distribution/plantarena-local/offline/install_offline.py), dependency digests, original wheel notices and the upstream EPANET 2.2 AUTHORS and LICENSE files. Keep it local. No third-party distribution or rights review is implied. The larger archives are outside Git. The [assembly receipt](../evidence/plantarena-controller-20261221/offline/PlantArena-Local-dev6-offline-win-x64.json) lists each member.

| File | SHA-256 |
| --- | --- |
| Combined offline ZIP | `9f49f1b2da96647d279e27038c0d43019f261b479e617bcccf3b492dd022e94e` |
| Original dev6 wheel | `775bb1ea6260be398618a63300b799c7beef85ae3f1e8719567a9e899b970ffd` |
| Original dev6 small ZIP | `bcdd69e4241c8bbb5dc07282b0d71af15968a5c75172a41655d020d2ab7ca23a` |

Extract into a new writable directory and open **START_HERE.md**. Use an existing 64-bit CPython 3.12 base installation, uv and Node 22 or later. The workstation example uses `C:/isaac/python312/python.exe`. Use a valid absolute interpreter path on other hosts. The separate [wheel acquisition guide](OFFLINE_WHEELHOUSE_20261221_EN.md) is for rebuilding the local directory before assembly.

The combined ZIP was extracted to a fresh path containing spaces. The installer checked all 25 packages using only local files, with no shared cache entries before or after. [Doctor](../evidence/plantarena-controller-20261221/offline/isolated_doctor_01.json) verified all 39 assets. An application-level offline install succeeded. OS-level network isolation was not tested. The package includes neither an untrusted submission sandbox nor live robot acquisition.

The guide's three-capacity example completed with the expected process exit 5. Its [separate guard record](../evidence/plantarena-controller-20261221/offline/extracted%20package%2001/trial.demand.json) found 937 pressure mismatches in 21,240 scored observations using the original solver. The detector report verified, and physical comparison was withheld. The original study receipt is `8ce0637946243aa2d71f952f58072b59d3c6b22d7a773661b788eb79db8cfefa`.

## Limits

All installations and simulations were performed on one Windows host. The owner and guest tests used trusted local code. The study supports diagnostic conclusions about these simulated settings. The [numerical crossover](PDA_NUMERICAL_VALIDATION_20261221_EN.md) and independent equations do not establish performance across unrelated water systems or certify field delivery. A checked local diagnostic has to pass a separate release review before replacing a distributed solver.
