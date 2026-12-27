# Checked study source kit

22 December 2026 · Private Windows x64 development export · [User guide](../../distribution/plantarena-local/checked/START_HERE.md) · [Acceptance record](../evidence/plantarena-checked-20261222/kit/acceptance.json)

**The same launcher ran a fresh guarded water evaluation and a recorded robot handoff outside the checkout.** Six installed test groups covered 24 CLI calls, including 10 expected nonzero outcomes. Two separate checkout tests checked the source and archive dependency lists. The water and robot evidence was verified again using its own receipt, with Node and the water solver unavailable to those verification commands.

The [source ZIP on the acquisition host](../../outputs/plantarena_checked_20261222/kit/build01/PlantArena-checked-source.zip) contains 47 members and is 271,809 bytes. It contains no wheel, solver DLL, native runner, robot capture, saved study or detector results. Users bring local dependencies and their own input files. No public release or third-party redistribution clearance is claimed.

## What the portable entry point supports

| Command | Requirements | Scope |
| --- | --- | --- |
| doctor, example, plan | Python environment and intact kit files | Doctor reports capabilities. A missing engine can still permit planning. |
| evaluate, water | Separate pinned local 2.3 diagnostic, supported guarded profile, Node 22+, trusted detector | New reference and case. Both native arms must pass checks before scoring. |
| evaluate, robot | A matched native recording, trusted manifest digest, Node 22+, trusted detector | Offline reprojection of the original evidence. The portable entry point rejects live robot acquisition. |
| verify | Sealed complete study, external receipt digest and matching kit | Original detector, original recording path, Node execution and a running solver are unnecessary. |

The [launcher](../../distribution/plantarena-local/checked/plantarena.py) invokes the checked study driver with portable mode enabled. It validates member bytes before importing the study. The [source table](../evidence/plantarena-checked-20261222/kit/sources.json) includes 30 retained application and configuration files and four checked modules. The study itself binds 31 source digests. All 14 source entries required by the original native robot manifest are present. The historical PowerShell wrapper is included only because its bytes are part of that manifest. The native robot runner and assets are absent.

## Installation and engine selection

Verify the ZIP against the separately held digest before extraction. The [guide](../../distribution/plantarena-local/checked/START_HERE.md) explains how to prepare a sibling environment, generate an example detector, inspect a profile and run the study. Keep the source folder, wheels, virtual environment, engine, recordings and study outputs separate.

The [offline helper](../../distribution/plantarena-local/checked/install_dependencies.py) checks the 24 external Windows CPython 3.12 wheels from the [prior offline inventory](OFFLINE_WHEELHOUSE_20261221_EN.md). Each is rechecked using a direct file URI and SHA-256 during installation. The fresh uv scratch cache began and ended empty. Package indexes, Python downloads and source builds were disabled. The installed interpreter exposed exactly the 24 locked packages with no previous application wheel, checkout sim import, Isaac Sim, ROS2 or MuJoCo package. These application-level offline checks do not establish an OS sandbox. A detector executes under the local operator's permissions.

The diagnostic engine is an explicit opt-in. The [local copy helper](../../distribution/plantarena-local/checked/provision_engine.py) accepts only a regular DLL with the reviewed SHA-256 and writes it to a fresh external directory with its exact LICENSE, AUTHORS and a diagnostic change record. The launcher requires PLANTARENA_EPANET23_DLL to point to that binary for water evaluation. Supplying the unmodified upstream 2.3 binary failed the identity check. The source release includes 54 original wheel license and notice texts together with their index and the EPANET 2.2 and 2.3 notices. There is no binary substitution or system-wide installation.

## Results

Both routes used the same example rolling monitor through the passive ABI. Exact file hashes bind the evidence to this source release.

| Measure | Water delivery | Robot handoff |
| --- | --- | --- |
| Acquisition | Fresh local modified EPANET 2.3 | Recorded Isaac Sim and ROS2 |
| Input | 9.625 m³, 3.91137 L/s | Three packages, seed 207, 15 s hold on package 2 |
| Scored decisions | 7,080 | 618 |
| Additional service consequence | 174.879 L unmet, first incremental block at 1,030 s | One late package, first incremental deadline at 155 s |
| Monitor eligibility | Eligible | Ineligible despite a timely alarm |

The water monitor alarmed at 374 s and cleared at 1,597 s. The additional shortage persisted until 2,630 s. The monitor warned 656 s in advance and covered 567 of the 1,600 affected seconds, or 35.4%. The 103 wholly silent blocks contained 111.417 L of additional shortage. On the recorded robot case, the monitor recorded three false starts on the reference and two on the case. The historical robot result did not increase the independent physical sample count.

The [portable tests](../../tests/test_checked_kit.py) also covered corrupted or missing source files, an ambiguous brief, an unsupported tank exclusion, an altered plan digest, a bad recording digest, an unconfigured water acquisition and an incorrect receipt hash. Both the missing recording and an explicit live-robot switch were refused. The numerical engine was provided only to the configured doctor and fresh water evaluation. An earlier acceptance reader expected the word “Choose” in the existing-environment refusal. The installer emitted “Select”. The reader was corrected to match that message without changing the installation, exported files or study results.

## Reproduction records

| Artifact | SHA-256 |
| --- | --- |
| [Source ZIP](../evidence/plantarena-checked-20261222/kit/build.json) | d3937010cd82063f89336f0e77153e307385b5a6b3c7e268ee6b613d4d14373b |
| Internal source table | d5cb31fa40a0f3ff3ac008c220950531f5bf8dcbba3e8df0097ff98e826b7117 |
| Separate diagnostic DLL | 2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343 |
| Checked driver | e7d535f1c39038db6ee4c1a4d754acbc5a95f59bf7a1514e0f46cc4c0e9d4f63 |
| Native recording manifest | 591cf457d29587ffcf01a6437a78dd542f58bde2d78b2a521a6bc2a15c6a12de |
| Fresh water receipt | b231de0a8a8093509022eeec2517ae5545f524cad04a013a5b0e843e648f17bd |
| Recorded handoff receipt | 6e964355946bb6f5a9dcd67e4123862c8d79f5f1667906172ade5cec2b6b39ef |
| Acceptance record | 421e729d10f16388ad79afbcfccec1871cda95673d56c375fd45ddb221ab01ee |

The [builder](../../distribution/plantarena-local/checked/build_source.py) produced two identical archives from a fixed [selection](../../distribution/plantarena-local/checked/sources.lock.json) and rechecked the notice texts against their original wheels. The [acceptance reader](../../distribution/plantarena-local/checked/verify_install.py) reproduced the compact record twice. Use the following commands on the acquisition host. Set $deployment to the external checked_portable_20261222 directory containing app, v, engine and tests01. The launcher's source kit runs independently. The release builder and acceptance reader require the original build and deployment records.

~~~powershell
$python = 'C:\isaac\python312\python.exe'
& $python -I -B tests/test_checked_kit.py SourceSelection
& $python -I -B distribution/plantarena-local/checked/build_source.py outputs/checked_source_rebuild
& $python -I -B distribution/plantarena-local/checked/verify_install.py $deployment --output outputs/checked_source_recheck.json
~~~

This was a developer validation in one new environment outside the repository on the same Windows host. The underlying settings repeat existing engineering cases. It is not an external-user trial, an independently calibrated field reference, a held-out topology comparison or a formal rank.
