# PlantArena Local dev6 numerical screening

21 December 2026 · Windows x64 · [Installation guide](../../distribution/plantarena-local/dev6/README.md) · [Acceptance record](../evidence/plantarena-controller-20261221/dev6/acceptance.json)

**The original EPANET 2.2 water delivery result can be physically invalid even when the detector report verifies.** The new wrapper surfaces this distinction in the first fields of the evaluation response. It also saves the numerical check beside the original evidence directory. The modeled filter represents hydraulic resistance only. This testbed cannot establish treatment chemistry or water quality.

## What a user sees

In the fresh 10 m³, 3.97 L/s guarded study, the historical rolling detector remained eligible. The new pressure screen withheld the comparison because 262 case samples disagreed with the specified pressure-dependent delivery law. Both results are visible. The software report alone must not be used as evidence for the size of the physical shortage.

| Evidence | Scored ticks checked | Over tolerance | Disposition |
| --- | ---: | ---: | --- |
| [Fresh scheduled pair](../evidence/plantarena-controller-20261221/dev6/scheduled.demand.json) | 7,080 | 262 | Withheld, exit 5 |
| [Fresh normal pair](../evidence/plantarena-controller-20261221/dev6/normal.demand.json) | 7,080 | 0 | Within tolerance, no event, exit 0 |
| [Returning guest, three scheduled pairs](../evidence/plantarena-controller-20261221/guard01/scheduled01.json) | 21,240 | 937 | Withheld, exit 5 |
| [Returning guest, three normal pairs](../evidence/plantarena-controller-20261221/guard01/clean01.json) | 21,240 | 0 | Within tolerance, no event, exit 0 |

The fresh scheduled case exceeded the limit at seconds 1014 through 1275 inclusive. At the peak, the saved customer pressure was 7.580776 m. Measured delivery was 3.970000 L/s and the configured law predicted 3.864580 L/s. Both normal arms stayed within tolerance. No event existed to measure alarm recall in those arms. The resulting event status is undefined_no_event.

The [read-only guard](DEMAND_LAW_GUARD_20261221_EN.md) reads both native binaries and screens every scored tick in [60, 3600). The original requested demand, the 0 m minimum, 8 m required pressure and 0.5 exponent determine the diagnostic. An absolute difference strictly greater than 0.000001 m³/s withholds the pair. A numerical pass still requires separate physical review. The command does not award physical admission or replace measured delivery with a prediction.

## Installed workflow

Extract the [development ZIP on the acquisition host](../../outputs/plantarena_dev6_20261221/build01/PlantArena-Local-dev6.zip) and use a working absolute path to Windows x64 CPython 3.12. The following example uses the path from this machine. Set PLANTARENA_NODE to a supported Node 22+ executable when needed. The installer requires uv with the 24 dependencies available in its local cache.

~~~powershell
& 'C:\isaac\python312\python.exe' -I -B .\install.py --venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -I -m plantarena_local doctor
& $py -I -m plantarena_local example --rolling detector.py
$brief = 'Monitor water delivery from a 10,000 L tank with demand 3.97 L/s'
$run = & $py -I -m plantarena_local decimal evaluate --brief $brief --layout level-guard --detector detector.py --output trial | ConvertFrom-Json
$exit = $LASTEXITCODE
$run.warning
$run.physical_comparison_status
$run.guard
$run.receipt_sha256
~~~

The example returns exit 5 with the original status verified and comparison status withheld_numerical. A separate incomplete evaluation can also return exit 5. Check both the original status and the numerical status. Store the receipt hash separately from the evidence. The file trial.demand.json lies outside trial and contains the historical report, the numerical status, the affected intervals and the per-arm native witnesses.

~~~powershell
$pin = $run.receipt_sha256
& $py -I -m plantarena_local decimal verify trial --receipt-sha256 $pin
& $py -I -m plantarena_local guard trial --receipt-sha256 $pin --output guard-check.json
~~~

The historical verify route retains its original response and exit behavior. The second command requires the trusted receipt hash, verifies the evidence and writes a fresh numerical report outside the input. The automatic screen uses the local digest of the newly generated study. The separately invoked guard verifies against a digest provided by the caller. Offline checks require neither a detector launch nor a running Node or EPANET process.

The screen covers plantarena.intake.water.v3, schema 0.2.1, water.epanet_level_guard@0.3.0 and the pinned Windows WNTR 1.3.2 engine. A decimal study on the original layout or with an unsupported archive version receives a withheld_unsupported disposition. Guard exits 4 on unsupported scope and 2 for an evidence error. The legacy unprefixed water evaluation retains its historical exit behavior and displays an unsupported comparison warning. The stored grade is retained in all supported completed studies. A missing or mismatched pin, altered native file, occupied output path or missing evidence cannot generate a successful guard report.

## Build and test evidence

The [builder](../../distribution/plantarena-local/dev6/build_dev6.py) first reproduced the pinned dev5 package. The dev6 wheel has 39 assets. Thirty-three of the prior 37 assets are byte-identical, with four edits in the staging directory limited to version checks, installed asset count and entrypoint wiring. The new wrapper calls the unchanged, hash-pinned demand reader in an isolated Python process. The wheel contains no EPANET DLL, substitute solver or other native binary. Doctor identified the previously used WNTR-distributed engine. Both new builds produced identical wheels and ZIPs.

The [installed suite](../../tests/test_installed_dev6.py) passed five groups and 23 CLI calls. The guest's two historical verify results matched the saved JSON, and the two guard files matched the earlier numerical reports byte for byte. Fresh guarded and normal runs reproduced their automatic checks on a separate invocation using externally supplied receipt pins. The test suite also exercised unsupported inputs, rejected bad pins, rejected a truncated native binary, protected existing output files, and rechecked the 618-decision archived robot handoff. The original robot result remained ineligible.

| Artifact | SHA-256 |
| --- | --- |
| Dev6 ZIP, 157,051 bytes | bcdd69e4241c8bbb5dc07282b0d71af15968a5c75172a41655d020d2ab7ca23a |
| Dev6 wheel | 775bb1ea6260be398618a63300b799c7beef85ae3f1e8719567a9e899b970ffd |
| Unchanged guard | bb49d41c45be1907c2acda923f0d4362ed06485c1281a99830105a410840cb7b |
| Acceptance record | 39c6a0f2691877dea10a70286c981751abbb05c74ee083e37b5dd3727620ad62 |

The [acceptance reader](../../distribution/plantarena-local/dev6/accept_dev6.py) reproduced the compact record twice on the acquisition host. It requires the original dev5 release, the guest's unchanged raw evidence and the dev6 builds and installation in outputs/plantarena_dev6_20261221. Run from the checkout with a fresh output file.

~~~powershell
& 'outputs/profile_demo/user_pilot_env/Scripts/python.exe' -I -B distribution/plantarena-local/dev6/accept_dev6.py --output outputs/dev6-rechecked.json
~~~

This is a local developer installation on one Windows machine, with one dependency cache. The new guarded acquisitions repeat existing configurations. There is no new host, independent user, robot acquisition, calibrated physical reference, corrected solver or formal ranking in this evidence.
