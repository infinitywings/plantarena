# PlantArena Local 0.1.0.dev2 · water service coverage

This private Windows x64 development package adds one command, `coverage`. It reads verified water studies without running the participant, starting EPANET or modifying their scores. The original commands, study modules and Node judge are unchanged. The supplementary metrics do not grant benchmark admission.

## Installation and use

Unpack the ZIP into an empty directory. Compare the wheel to the separately recorded trusted SHA-256. Use a new 64-bit CPython 3.12 environment. Node 22+ is needed for fresh studies. A stored verification or service supplement needs only the installed Python runtime and dependencies.

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install --only-binary=:all: -c requirements-win-py312.lock .\plantarena_local-0.1.0.dev2-py3-none-any.whl
& $py -m pip check
& $py -I -m plantarena_local doctor
```

A populated uv cache also works offline. Use the following in a fresh release directory.

```powershell
uv venv --offline --no-project --python 3.12 .venv
$py = '.\.venv\Scripts\python.exe'
uv pip install --offline --python $py --link-mode copy --only-binary :all: -c requirements-win-py312.lock .\plantarena_local-0.1.0.dev2-py3-none-any.whl
uv pip check --offline --python $py
```

If PATH selects an older Node version, set PLANTARENA_NODE to a compatible executable before doctor or evaluate. The package includes the profile, schema, judge, verification and coverage modules. Python, Node and dependency archives are external. The version lock is for Windows CPython 3.12 x64. Only run detectors you trust locally. This is not an OS sandbox.

```powershell
& $py -I -m plantarena_local example .\detector.py
$brief = 'Monitor delivery from a water pump, filter and a 12 m3 tank'
& $py -I -m plantarena_local plan --brief $brief --alternatives --layout level-guard --output .\plan.json
& $py -I -m plantarena_local evaluate --brief $brief --alternatives --layout level-guard --detector .\detector.py --output .\run
& $py -I -m plantarena_local verify .\run
& $py -I -m plantarena_local coverage .\run --output .\coverage.json
```

An existing guarded study created by dev1 can be checked without a new evaluation. Use the same command and point it to the original folder or an intact copy. The installed console alias is `plantarena-local`. If you recorded the SHA-256 of receipt.json at acquisition, add `--receipt-sha256 <trusted_digest>`. A digest recomputed only after receipt of a study cannot authenticate its origin. Keep the supplement file outside the study. Existing files are refused. The source study stays byte-for-byte intact.

## Version and scope

- Input is a complete, fresh EPANET study envelope **plantarena.study.dev3** with profile schema **0.2.1** and backend **water.epanet_level_guard@0.3.0**. Water studies from a matching checkout and 0.1.0.dev1 or 0.1.0.dev2 water wheels can use this envelope. The study code and guarded reader dependency digests must match the pinned implementation. Old producer revisions, incomplete studies, original unsplit hydraulics, robot data, treatment chemistry and changed schedules are excluded.
- The supplement version is **plantarena.service_coverage.v1**. The unchanged service module is pinned to SHA-256 `910b6e064a56b4320b067377f68cb2514c1e08abb601263c6d6f65e760e16adc`. The wheel applies the published metric kernels to each verified candidate. It does not require the blind-study archive, its five-study catalog or any private reconciliation data.
- Use a one-second clock and a 3,600 s horizon with a 60 s warmup. The treatment is pump unavailability during [360, 1800) seconds or a clean/clean control. Scores strictly above the approved finite threshold are active. Detector inputs are reported storage and public timing only. Diagnostic grade and recovery data stay on the evaluator side.
- Before calculation the reader checks packaged assets, source identities, all study and pair files, measured flows and scores. It calls the original study verifier, reads the two binaries, checks time, pump status, storage, balances, decisions and conditional effects, and verifies the receipt again before writing. It never uses process start times as metric inputs. An intact local archive is evidence under a trusted operator. No cross-party signature is provided.
- Successful coverage exits 0. Invalid, changed, missing or incomplete evidence and output conflicts exit 2. Unsupported completed study types exit 4. The original intake and evaluation commands retain exit 3 for clarification and 5 for incomplete attempts.

## Reading each cell

The console shows a summary and the full JSON contains a block ledger and synthetic controls. Each qualifying 10-second block has at least 0.1 L of incremental unmet demand above the similarly clipped reference block. Reported duration counts whole qualifying bins. The litre partition attributes each block to fully active, partly active or wholly silent. A partially active block does not provide a per-second volume split.

Warning lead is onset minus the first new alarm time during the event. It is positive for early alarms. A carried-over alarm alone gets no early credit. Recovery needs two consecutive below-threshold blocks after treatment ends. Post-recovery burden is measured from the start of the qualifying dwell, with a separate count after confirmation. No incremental effect and right-censored recovery both have null post-recovery burden. A final active alarm has a separate censoring flag. All output retains the original eligibility and no formal rank. Controls are diagnostic illustrations, never participant results.

## Rebuild

At the repository root, use a separate build environment with Python 3.12, setuptools 80.10.2, wheel 0.48.0 and packaging 26.4. Run `python distribution/plantarena-local/metrics/build_metrics.py outputs/my_fresh_build`. The build checks inputs.json before staging, produces a new ZIP and a SHA-256 receipt, and leaves the original dev1 builder and archives unchanged.
