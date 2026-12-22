# Recovering the registered handoff timing inputs

The [timing pilot](HANDOFF_EPOCH_CONTROL_20261222_EN.md) is bound to registration `4ef2bf0841336d0d8b9eae14b4ec5795afcaf56eb44c79fd393faeeba1d76649`. It compares ordinary and synchronized dispatch using the same physical configuration. The [reconstruction script](../../setup/restore_epoch_snapshot.py) reads a full local clone containing Git commit `bdeecb43d1815ea64daf2c4c7a090d5a35ee6fe5`. It restores only the experiment inputs and the supporting registration. The operation needs no simulator.

~~~powershell
python -I -S -B setup/restore_epoch_snapshot.py --restore ../epoch-inputs --receipt ../epoch-first.json
if ($LASTEXITCODE) { throw 'Input reconstruction failed' }
python -I -S -B setup/restore_epoch_snapshot.py --verify ../epoch-inputs --receipt ../epoch-check.json
if ($LASTEXITCODE) { throw 'Input verification failed' }
~~~

The original registration declared 56 simulator inputs and eight driver and reader sources. Eight configuration files required their original CRLF line endings. All 64 source hashes matched before any restored file was used. The remaining files are eight campaign descriptions, two enrollment configurations, two historical timing reviews, the frozen design document and the registration itself. The full 78-file inventory matched the working source bytes. [Reconstruction and reread](../evidence/plantarena-epoch-20261222/rebuild01.json) yielded the same digest.

With the pilot Python environment installed, the following additional preflight checks the reconstructed source set in isolation. It reads the fixed order and settings and does not acquire an arm.

~~~powershell
python -I -B ../epoch-inputs/setup/run_handoff_epochs.py check ../epoch-inputs/outputs/plantarena_epoch_20261222/trial01 --protocol 4ef2bf0841336d0d8b9eae14b4ec5795afcaf56eb44c79fd393faeeba1d76649
~~~

The two checks and preflight succeeded on the development host. Runtime licenses, Isaac assets, the controller installation and the original sensor recordings are separate dependencies. A recovered registration cannot establish that any synchronized trial completed.

## Startup liveness control

The [offline timing model](../evidence/plantarena-epoch-20261222/preview/control01/summary.json) exercises four callback sequences at the fixed simulation tick. Timely and already queued joint observations both allow the client to send its first goal. If the client subscribes only after the last original joint observation, the simulator can repeat the cell state while the client still lacks a joint sample. The model times out after 120 wall seconds without issuing a motion command. A separate late-controller control also times out. These are synthetic negative cases with no native run or measurement credit.

The [recorded endpoints](../evidence/plantarena-epoch-20261222/preview/control01/historical.json) contain command, applied target and controller state at least 64 ticks before release in every arm. Client subscription time was not recorded. In the four historical arms matching the trial configuration the empty fixture check ran by tick 712. A later missing input remains possible. The registered study must retain any such failure and stop. A future revision could require explicit client readiness and a complete measured joint set before the rendezvous. Neither a failed start nor a missing joint sample can count as a synchronization success.
