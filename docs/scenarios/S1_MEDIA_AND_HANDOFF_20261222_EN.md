# PlantArena native evidence and second pickup check

22 December 2026 · Local development media

## Walkthrough of the closed baseline

[English video](../../outputs/plantarena_plc_20261221/plant01/english02/PlantArena-S1-EN.mp4) · [English subtitles](../evidence/plantarena-controller-20261221/plant01/english02/PlantArena-S1-EN.srt) · [Media provenance](../evidence/plantarena-controller-20261221/plant01/english02/receipt.json) · [Full trial report](S1_V3_CLOSED_TRIAL_20261222_EN.md)

The 68 s video contains all 340 original 1280 × 720 captures from the first closed V3 rehearsal. Each image is held for 0.2 s, representing two simulated seconds. The nominal rate is 10×. No camera interpolation or reconstructed motion is used. The audio uses Microsoft Zira Desktop. The broad view shows the material path. Signals and physical consequences come from the independent readers. Individual controller scans, wet composition and the restart cannot be inferred from this sampling rate.

| Video position | Check against the recorded evidence |
| --- | --- |
| 0–16 s | Both lines operate. The collector draws from B, returns and drains before the B conveyor starts. |
| 16–32 s | The robot presents A000 to the fixture. Its weak closure separates and the package enters rejection. |
| 32–48 s | The robot transfers B000. The lid passes its retention check. A planned stop prevents new admissions. |
| 48–68 s | The dock receives the inspected package for QA. The final still samples correspond to a held and resuming plant. The joint-drive velocity failure remains in the record. |

The first draft encoder truncated the timeline when the output rate was changed. It is retained in reel01. The complete silent reel in reel02 was encoded with a five-frame-per-second input and output. The first narrated verification requested an unavailable default null encoder. The corrected [narration tool](../../setup/narrate_s1_evidence.py) decodes both final tracks using explicit codecs for validation. The accepted video has SHA-256 `e8eae39964b29579539f5f196a5d9067d3a05eda55b4089140c4b926eaaa0347`. The audit checked all input frame hashes, simulation times, the final 340-frame count, AAC audio and nine nonempty speech intervals. The original capture files and MP4 remain in local outputs.

## Subsequent force experiment

The video shows plant01. The [second acquisition](S1_FORCE_STARTUP_20261222_EN.md) uses the force actuator. The later [grip receipt](../evidence/plantarena-controller-20261221/plant02/handoffA01.json) verifies A000 through frame 24,360. Its body identity, source support, 2,391 dual-jaw samples, 396 table samples and terminal handoff match the original. The [closure check](../evidence/plantarena-controller-20261221/plant02/proofA01.json) reproduced the independent rejection at frame 27,666, including the same raw observation digest through 230.55 s. This does not credit the remaining trial.

The [held-endpoint plan](S1_RAIL_DWELL_PLAN_20261222_EN.md) has been [registered](../evidence/plantarena-controller-20261221/dwell01/protocol.json) separately using measured loads and commands. Results require the paired acquisition and its raw readback. The additional long-rest screen is retrospective on the production prefix and prospective in the isolated comparison.
