# Service coverage distribution check

21 December 2026 · PlantArena Local 0.1.0.dev2 · private Windows x64 release

**The new coverage command verified intact studies and reproduced all 15 frozen blind cells.** All source arms, eligibility decisions and ranking fields remain intact. The supplement is development evidence and grants no benchmark admission.

[User guide](README.md) · [Private release ZIP](../../../outputs/plantarena_install_metrics_20261221/build01/plantarena-local-water-metrics.zip) · [Acceptance receipt](../../../outputs/plantarena_install_metrics_20261221/acceptance.json) · [Blind reconciliation](../../../outputs/plantarena_install_metrics_20261221/clean%20A/archives01/reconciliation.json)

## Scope and provenance

Run `plantarena-local coverage <study-folder> --output <fresh-external-file.json>`. For an independently held receipt, pass `--receipt-sha256 <expected-digest>`. The input study must be a complete fresh EPANET native acquisition, study **plantarena.study.dev3**, profile **0.2.1**, adapter **water.epanet_level_guard@0.3.0**. The frozen code and judge hashes are checked. The original first-release wheel's five-cell guarded study is supported. Unsplit, non-water or older study schemas are excluded. The offline reader uses the approved finite threshold and a 1 Hz decision timeline with 60 s warm-up, 3,600 s horizon, 10 s accounting grid and 20 s recovery dwell. The original blind test threshold was 0.5. Both fresh command tests exercised 0.4 as well.

The second private wheel includes the untouched [service module](../../../sim/profile_demo/service_coverage.py). The distribution adapter calls the original verification path followed by the published Rules.approved, native, service and controls functions on each study. It avoids the blind-archive-only five-directory layout and does not import the participant. The original dev1 builder, package files, studies and old validation receipts were retained. The CLI entry point changes and three files are added. The other 21 packaged files are byte-identical. The release contains 25 runtime assets, a source index and version constraints for 24 dependencies. No new network access, publishing or third-party dependency archives were required.

| Artifact | SHA-256 |
|---|---|
| Service module | `910b6e064a56b4320b067377f68cb2514c1e08abb601263c6d6f65e760e16adc` |
| Wheel | `fb1738be221f582c0d4f924c99d605afb07445c13b29df0957088d2fc7d8f286` |
| Release ZIP | `146d8612c3e33817e1fce2e9646fec428473741111d6e2d1248952bcf1b0c723` |
| Installation acceptance | `20710307e2d4bb9c206cb90c54ec599aea38325b4cc9df048354ecbee55fdeca` |
| Blind reconciliation, identical in both installations | `198de52e34e2dd0214aee1b80aa90c120016c1b2b47d59323b0c32311e7d9c3b` |

## What the tests demonstrate

Two separate builds produced identical wheels and ZIPs. Both were installed offline using uv, the bundled constraints and local package cache into fresh, non-editable CPython 3.12.13 virtual environments. The original EPANET 2.2 runtime and Node v24.22.1 ran the new cases. A deliberately missing Node executable did not prevent coverage of completed studies. The two differently located installations reproduced the same supplement cells.

Each installation passed all eight test groups, recording 31 CLI calls including 17 rejection cases. [Installation A tests](../../../outputs/plantarena_install_metrics_20261221/clean%20A/test01.log) · [Installation B tests](../../../outputs/plantarena_install_metrics_20261221/clean%20B/test01.log). Checks include externally pinned evidence, unsupported layouts and producer versions, missing dependencies, missing reader source identities, missing and changed assets, a mismatched receipt and a late score with updated pair and root digests. The last mutation was rejected by independent temporal validation. Tests also rejected a write inside the input directory and an existing output. Original decisions and study digests were checked again after coverage. The test detector was replaced with an exception-raising stub before offline verification.

[Archive replay](check_archives.py) compared all five blind studies, 15 cells, 10 distinct physical pairs and every block and synthetic control to the pinned original coverage03 report. It also verified five cells from the original dev1 installed study. The blind archive included two right-censored service cells and eight without incremental shortage. Both conditions retain null post-recovery burden. The same base physical pair gave the following detector-specific outcomes.

| Measure | A | B |
|---|---:|---:|
| First new warning lead | 779 s | 1,002 s |
| Qualifying block duration | 1,350 s | 1,350 s |
| Silent seconds inside qualifying blocks | 0 | 988 |
| Incremental shortage in wholly silent blocks | 0 L | 75.72804 L |
| Active after service recovery started | 810 s | 0 s |
| Active after recovery confirmation | 790 s | 0 s |
| Alarm active at horizon | Yes | No |
| Original ineligibility | OCCUPANCY | None |

The 810 s burden is an observed lower bound. Volumes count complete qualifying blocks only. Silence within a partly covered block is timed but never converted to a fractional volume. These are separate diagnostics, not a new score. A repeat is not independent physical coverage.

## Rechecking

The [build instructions](README.md) use the [pinned inputs](inputs.json) and original private build validator. From each isolated installation, set PLANTARENA_INSTALL_TEST_OUTPUT to an unused directory and run `python -I -B tests/test_plantarena_install.py`. Use `python -I -B distribution/plantarena-local/metrics/check_archives.py outputs <fresh-directory>` to recompute the full pinned archive comparison. For the saved runs use `python -B distribution/plantarena-local/metrics/accept_metrics.py outputs <fresh-file.json>` to verify their checksums, inputs, installation logs and test receipts.

These are two independent environments on one physical computer. No new blind participant trial, independent host validation, formal ranking or security isolation was attempted. Without a separately trusted external digest, local self-consistency cannot authenticate the origin of an entire replaced study.
