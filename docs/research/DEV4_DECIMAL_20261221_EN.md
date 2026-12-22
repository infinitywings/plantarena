# PlantArena Local dev4 installation and portability

21 December 2026 · Windows x64 · [Verified receipt](../evidence/plantarena-controller-20261221/dev4/acceptance.json) · [Install and run](../../distribution/plantarena-local/decimal/README.md)

The new **decimal** command lets a researcher run the [exact-demand water study](INTAKE_PRECISION_20261221_EN.md) from an installed wheel. A reviewed 3.97 L/s request and a direct 14.292 m³/h request reproduced the same hydraulic pair and alarm decisions in two fresh installations. The original water, coverage and recorded robot commands retain their earlier input formats.

## Run from the extracted release

On the acquisition host the [ZIP](../../outputs/plantarena_dev4_20261221/build01/PlantArena-Local-dev4.zip) is 140,087 bytes. It contains the wheel, Windows dependency lock, current and earlier command guides, source hashes and checksums. Use CPython 3.12, a Node.js executable version 22 or later, and the 24 locked dependencies. The offline commands below assume uv has the corresponding packages in its local cache. Only use trusted local detectors.

~~~powershell
uv venv --offline --no-project --python 3.12 .venv
$py = '.\.venv\Scripts\python.exe'
uv pip install --offline --python $py --link-mode copy --only-binary :all: -c requirements-win-py312.lock .\plantarena_local-0.1.0.dev4-py3-none-any.whl
uv pip check --offline --python $py
& $py -I -m plantarena_local doctor
& $py -I -m plantarena_local example --rolling monitor.py
& $py -I -m plantarena_local decimal evaluate --brief 'Monitor water delivery from a 10,000 L tank with demand 14.292 m3/h' --layout level-guard --detector monitor.py --output demo
~~~

Use PLANTARENA_NODE to select the supported executable if needed. Keep the printed receipt_sha256 outside the evidence directory. Supply it to the decimal verify command for a later check. The [guide](../../distribution/plantarena-local/decimal/README.md) shows the plan, review and verify sequence. Select the original commands without the decimal prefix for historical intake.v1, service coverage and robot handoff. Coverage is available for the previous guarded water studies. Decimal v2 has its own profile and independent readback.

## Evidence

Two fresh builds produced byte-identical wheels and ZIPs. Each build first reproduced the [dev3 package](../../distribution/plantarena-local/intake/VALIDATION.md) from its pinned source tree. Thirty of its 33 assets remained byte-identical. The three changed assets are the module entrypoint, release metadata checks and coverage distribution version. The two decimal modules from commit f3705432b828730d3d18c0b8a92f263b4220269a and the new entrypoint bring the total to 36 assets.

| Artifact | SHA-256 |
| --- | --- |
| ZIP | 368634280a3df2d1157eaff914311c21f2196d1401a96348439b2a78d0365f50 |
| Wheel | c815fe5f86483ea1697d9ac98564433f308282c3c66d61c6f88ec9e3401e2136 |
| Package source table | 8f55f634e04252a41a2baa42a7585f469308dbe88d4cbb69f03890ba499ef663 |
| Compact acceptance record | 9f810b3c34600d0463b36887bd43e3fe094d782def55e6ebc7a7855bf6f10552 |

The two environments each installed the release from its separately extracted ZIP. Both used CPython 3.12.13, Node 24.22.3, WNTR 1.3.2, EPANET 2.2 and the pinned NumPy, pandas and JSON Schema packages. The checkout package sim and optional isaacsim, rclpy and mujoco modules were absent from the isolated interpreters. Five groups passed in each installation, comprising 31 CLI calls per environment with 17 deliberate refusals. Every retained process log records the requested command, expected and actual exit, stdout and stderr.

| Matched check in each installation | Decisions per installation | Result |
| --- | ---: | --- |
| New guarded water study, 10 m³ and 3.97 L/s | 7,080 | 165.076221 L additional unmet demand. First consequential interval at 1,270 s. Eligible detector with one timely warning. |
| Historical command, fresh guarded water study at 4 L/s | 7,080 | 170.642188 L additional unmet demand. Previous guarded coverage reader passed. |
| Recorded three-package handoff, seed 207, 15 s hold on package 2 | 618 | One additional late handoff. A timely warning occurred, but false starts and occupancy excluded the detector. No fresh robot trial. |

Installation A took the reviewed plan and the trusted plan hash. B used the direct path with an equivalent cubic-metre-per-hour demand. Their original briefs and plan digests differ. The native input and binary digests, released series, physical outcomes, scored opportunities and alarm counts agree with the earlier checkout evidence. All 27 files of A's complete decimal output were copied to a different directory in B. B independently verified the moved study against A's original receipt with Node unavailable. File inventories stayed identical before and after verification.

The negative checks covered an altered literal that maps to the same binary float, an incorrect receipt hash, a changed plan pin, a forbidden override, a missing Node executable, ambiguous rates and unavailable live robot acquisition. A modified decimal input remained invalid after recomputing its top-level receipt. Both installations also rejected incompatible use of the historical coverage and verification commands with a decimal v2 plan.

**Limits.** These checks establish clean installation and local portability on one Windows host with a populated cache. The four fresh water acquisitions repeat earlier physical configurations. The recorded robot route reprojects an existing native archive and preserves its eligibility result. None of these repeats expands independent physical coverage. A second host, external users, live robot installation, isolated submissions and formal rankings remain open.

## Recheck

Build with the same Python 3.12 toolchain as the earlier release, including setuptools 80.10.2, wheel 0.48.0 and packaging 26.4. Use an unused output path. The second command reads the original acquisition directories under outputs/plantarena_dev4_20261221, the dev3 release, earlier decimal receipt and archived robot evidence.

~~~powershell
python -I -B distribution/plantarena-local/decimal/build_dev4.py outputs/dev4_new_build
python -B distribution/plantarena-local/decimal/accept_dev4.py --output outputs/dev4_rechecked.json
~~~

The [installed integration test](../../tests/test_decimal_dev4.py) accepts PLANTARENA_DEV4_ARM set to A or B, PLANTARENA_DEV4_DEST pointing at a fresh directory, and PLANTARENA_DEV4_ARCHIVES pointing at the original outputs directory. Run it with the installed interpreter and the flags -I -B. Use the [acceptance reader](../../distribution/plantarena-local/decimal/accept_dev4.py) to inspect the original installation and relocation proofs, or open the [A test log](../../outputs/plantarena_dev4_20261221/clean%20A/test01.log) and [B test log](../../outputs/plantarena_dev4_20261221/clean%20B/test01.log) on that host.
