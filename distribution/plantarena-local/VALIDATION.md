# Water distribution validation

21 December 2026 · local development evidence · Windows x64

## Result

Two separately built wheel archives and two ZIPs were byte-identical. Two empty virtual environments each installed only the local wheel and the same 24 locked Python dependencies from the machine's uv cache. The installed study source matched the checkout's dev3 source. All six installed test groups passed, including the unsupported-mode, dependency and evidence-integrity controls. [Acceptance receipt](../../outputs/plantarena_install_20261221/acceptance.json) · [First build](../../outputs/plantarena_install_20261221/build01/build.json) · [Private ZIP](../../outputs/plantarena_install_20261221/build01/plantarena-local-water.zip).

| Item | Value |
|---|---|
| Wheel SHA-256 | `6790c1d94884b77300b03040d7ad4034feccd4db98fd117bdd4250766d8d1dd7` |
| Release ZIP SHA-256 | `105d9837a76c31f9a58b727c36b90b14b438c69ffe77fdf3dd153d4490b40cb2` |
| Source manifest SHA-256 | `7812770730ad2e8acee923ba9d1f0cc2076614b7809e12f34a8d9cccbaab7edb` |
| EPANET 2.2 runtime SHA-256 | `87fd7456a0b3ada99938e3e581b487248d9312f87a0e00eef56575169159e01d` |

The standalone CPython 3.12.13 interpreter on this host is under `C:\isaac\python312`. No Isaac Sim, rclpy, MuJoCo or checkout-level sim package could be imported from the isolated environment. The installation tests selected Node v24.22.1 through PLANTARENA_NODE. The system default v20.2.0 was also exercised and refused with an explicit version message. The first installation's [environment inventory](../../outputs/plantarena_install_20261221/clean%20A/evidence01/environment.json) records the interpreter, isolation flag and Python search path. Neither environment inherited the original pilot environment or used an editable install.

## What was exercised

- Both installations ran fresh EPANET 2.2 hydraulics for all five interpretations of one incomplete water-delivery brief on the level-guard layout. The first installation also performed an original-layout clean/clean pair. Total fresh decision opportunities were 77,880. The 22 simulated arms and their replays are development fixtures, not 22 independent topologies.
- The second interpreter verified a relocated copy of the first study, an independently acquired second study and the checkout's [existing water03 study](../../outputs/plantarena_v1_20261221/water03/study.json). All five pair IDs, observation digests, physical metrics, scores summarized by the study, eligibility and every other reported candidate field except wall time matched. All three summaries matched exactly. The added deficit ranged from 0 to 0.72914511757 m³. Four interpretations had an incremental event. The sample detector issued no timely warning.
- The clean/clean control had exactly zero incremental loss. The always-on detector triggered the false-start and occupancy limits and received no detection credit. The suite also checked UTF-8 input with BOM, explicit clarification, rejection of quality and robot studies and unsupported counts, missing Node, a missing judge file, a changed judge file, an altered boundary CSV, a non-water verification request and refused overwriting. The [test log](../../outputs/plantarena_install_20261221/clean%20A/test01.log) and [per-command receipts](../../outputs/plantarena_install_20261221/clean%20A/evidence01) preserve the results. Corruption tests used disposable copies.
- The initial package-cache probe could not recover the original compressed SciPy wheel when using pip-style hash enforcement. The offline installation instead used the 24 exact version constraints with the existing extracted uv cache. Every installed version was checked against the lock and both uv consistency checks passed. The version lock is distinct from a hash-pinned dependency wheelhouse.

## Reproduction and limits

Use the [install guide](README.md) for a fresh build and install. Point PLANTARENA_INSTALL_TEST_OUTPUT to an unused path, set PLANTARENA_NODE if necessary, and invoke `<venv-python> -I -B tests/test_plantarena_install.py`. The script requires the installed wheel and invokes each CLI from a separate directory containing spaces. Run the following read-only checks from the repository with an unused destination for their receipt.

```powershell
python distribution/plantarena-local/acceptance.py outputs/plantarena_install_20261221 outputs/plantarena_v1_20261221/water03 outputs/plantarena_install_20261221/acceptance-repeat.json
```

This is evidence for installability, reprojection and integrity on one Windows host. It leaves an independent machine and blind external-user trial open. The release contains the application and profile/reader assets. Its wheel metadata installs six direct dependencies, with all 24 runtime versions pinned separately. CPython, Node and binary dependencies are external. Only locally trusted detectors and trusted evidence from the local operator are in scope. There is no authentication or sandbox claim. Unsupported robot, active control and chemistry studies must stay outside this release. No whole-plant admission or ranking follows.
