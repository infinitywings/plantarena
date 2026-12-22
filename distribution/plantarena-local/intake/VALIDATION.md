# PlantArena Local 0.1.0.dev3 · installed intake and independent review

21 December 2026 · Windows x64 · Local development only

**Two clean installations reproduced the reviewed studies, direct evaluation, both independent readers and the water service supplement.** Robot handoff was verified and rescored offline from an existing pair. No native robot, ROS2, PLC or factory simulation was started. No ranking or system admission was granted.

[Private release ZIP](../../../outputs/plantarena_intake_install_20261221/build01/plantarena-local-intake.zip) · [Install and usage guide](README.md) · [Acceptance receipt](../../../outputs/plantarena_intake_install_20261221/acceptance.json) · [Relocation check](../../../outputs/plantarena_intake_install_20261221/relocation.json)

## What changed

The wheel includes the reviewed [intake](../../../sim/profile_demo/intake.py) and [independent reader](../../../sim/profile_demo/study_fairness.py) at source commit `5dca76457ec558b742d0e0c9e84d426a558424cd`. The CLI supports a new plan, evaluation from a reviewed file or a direct brief, externally pinned offline verification and a separate coverage report. It retains the study.dev3 model, score functions, thresholds, passive detector contract and classification of failed attempts. Approval and verification concern consistency of local evidence. They provide no external signature or containment for untrusted Python modules.

Both builds independently recreated the exact dev2 wheel before staging dev3. The original dev1 and dev2 ZIP hashes were verified again. Twenty-three existing assets remain identical. The new entry point selects the reviewed intake. The dev2 coverage adapter's distribution version check was changed only in the staging copy. The service-coverage kernel, physical readers, study, profile and scoring modules are unchanged. The package contains 33 pinned assets and 24 separately installed dependencies. It excludes the original recordings, robot runtime, environment and setup runner.

| Artifact | SHA-256 |
|---|---|
| ZIP | `3d5ac33418f68f9c649fd2ae5d0058ab40c4e447b25c6e391aa850c24c058d62` |
| Installed wheel | `408c652e7a149453f848c0ef6c9e8e233d50dd93cfa3e3f16fc7ebd626ae9b88` |
| Packaged source table | `a3778f947982fe5766bfa4200a50f6bb263485b744b0c8a30f57686a00938dc2` |
| Original intake module | `5e36f7f12c4a0452480de4813cd134ac459736f0448c37288834c56d3c5dab65` |
| Independent reader | `989d8968d4b9bb3e25583634867f4c58f00013f6b185931e8f8cd7d95f557bce` |
| Acceptance receipt | `b990107ea58c69b4384201ccafeca962c0359c385856ffbedd753a5274eae762` |
| Relocation receipt | `7bfbd04c9d63669f9e049638ed635d03f51f8b6daf9c54e11be701540e2c2b68` |

## Exercised paths

Each isolated installation used CPython 3.12.13, EPANET 2.2 from WNTR 1.3.2, Node 24.22.1 for new evaluation and no editable checkout. The modules sim, isaacsim, rclpy and mujoco were absent from the import path. Installations used the same host and local uv cache. They demonstrate a repeatable installation on this machine. A new host and an external user still require separate trials.

- Each passing suite exercised **7 groups, 48 CLI calls and 29 deliberate rejections**. The command and complete stdout and stderr were retained for each call. [A log](../../../outputs/plantarena_intake_install_20261221/clean%20A/test02.log) · [B log](../../../outputs/plantarena_intake_install_20261221/clean%20B/test01.log) · [A command records](../../../outputs/plantarena_intake_install_20261221/clean%20A/evidence02/logs) · [B command records](../../../outputs/plantarena_intake_install_20261221/clean%20B/evidence01/logs).
- Reviewed water input with 12 m³ explicitly supplied produced three demand candidates. Fresh direct evaluation reproduced the same base cell. A separate clean original-layout control retained a zero effect and excluded an always-on detector. Each final suite checked 35,400 water decisions. The shared service-coverage reader retained confirmed recovery, no shortage and right-censored recovery. The original dev1 water study and three prior blind metrics cells independently matched their stored evidence.
- For the 3-package recording at seed 207, generation 2 and a 15 s hold, the original pair manifest digest was `591cf457d29587ffcf01a6437a78dd542f58bde2d78b2a521a6bc2a15c6a12de`. The reader checked both original software snapshots, runtime hashes, exact settings, member identities, poses, deadlines and all 618 opportunities. There was one additional late handoff. The detector had a timely warning but was excluded for false starts and occupancy. Reprojection adds zero fresh physical pairs. This robot profile is the external-topic tending cell only. A pinned PowerShell launcher is copied for original manifest checks and is never invoked.
- Each environment rejected ambiguous scope, missing assets, unavailable live robot requests, wrong plans, overrides, unsupported equipment, incompatible recordings, bad receipt pins and a forged report even after the outer receipt was updated. A wrong eligibility result cannot be inferred from a successful verification exit. The original development decisions are retained in the study.
- Environment B also verified a relocated copy of environment A's complete water and robot intake directories with separately supplied outer receipt digests and Node unavailable. Every file matched. The resulting [coverage report](../../../outputs/plantarena_intake_install_20261221/clean%20B/moved%20evidence/coverage.json) was byte-identical to the one computed in A.

## Retained failure

The [initial A suite](../../../outputs/plantarena_intake_install_20261221/clean%20A/test01.log) expected “Monitor chlorine in a water distribution tank” to be immediately unsupported. The frozen resolver returned clarification before service selection. The corrected tests retain this case, separately check an explicit quality request and reject forcing chlorine into delivery. No runtime or wheel change was made between those attempts. The first suite's original logs and study files remain in evidence01. Its observations are excluded from final counts.

For a fresh checkout, follow the [build instructions](README.md). Run [the installed test suite](../../../tests/test_intake_install.py) with the clean interpreter using `-I -B`, PLANTARENA_DEV3_TEST_OUTPUT set to a fresh folder and PLANTARENA_DEV3_ARCHIVES set to the existing project outputs root. Use PLANTARENA_NODE for the tested Node executable. The archived acceptance reader is `python -B distribution/plantarena-local/intake/accept_intake.py outputs/plantarena_intake_install_20261221 <fresh-file.json>`. Its [pinned input list](inputs.json) documents the dependency boundary.
