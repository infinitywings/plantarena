# Rebuilding the coupled trial's exact inputs

22 December 2026 · PlantArena development snapshot · S1 endpoint damping

The original [preflight manifest](../evidence/plantarena-band-20261222/manifest.json) identifies 128 input files. The control accepts only manifest SHA-256 `c5f20e8539bd237e91e58875a99c798ffed6bdfef52d13c35833e6422f1d2318`. A fresh checkout with automatic line-ending conversion can change these hashes without changing any instructions.

## Reconstruct and inspect

Use a clone with the full history through commit `3216aa9324e9a4a59d5dd74819da8a2b6bb28c7b`. Select a new destination. This operation uses Git and standard Python. It only reconstructs the inputs. It launches no simulator, installs no runtime and writes nothing to the live plant.

~~~powershell
python -I -S -B setup/restore_band_snapshot.py --restore ../s1-inputs --receipt ../s1-first.json
if ($LASTEXITCODE) { throw 'Reconstruction failed' }
python -I -S -B setup/restore_band_snapshot.py --verify ../s1-inputs --receipt ../s1-second.json
if ($LASTEXITCODE) { throw 'Verification failed' }
~~~

The [source map](../evidence/plantarena-band-20261222/sources.json) binds every original path. The [reader](../../setup/restore_band_snapshot.py) fetches 123 specific Git blobs at the frozen commit. Sixty-six are byte-identical to the acquired files. Fifty-seven require LF to CRLF conversion, with no other edits. The remaining five text inputs come from the original acquisition snapshot. They include the rehearsal schedule, carriage scene, generated controller program, plan constants and build receipt. Only these five generated sources are retained with the manifest. Simulation logs and external runtimes remain separate.

The [first reconstruction](../evidence/plantarena-band-20261222/rebuild01.json) and an independent directory reread reproduced 2,259,247 source bytes. The complete inventory including the two manifest files has SHA-256 `8e60a141d8da3ded18c7a7f2b292c48f16531c2eadb9b020429c14fa94cd8102`. The verifier rejects an existing restore destination, altered or missing files, extra files, unsafe paths and unrecognized text transforms.

The [registered comparison](S1_BAND_PLAN_20261222_EN.md) also requires native runtime dependencies and physical records. A restored source snapshot supplies no proof of custody, numerical convergence, timing or qualification.
