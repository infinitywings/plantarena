# First-article and service-evaluation evidence

21 December 2026 · Local development only

The [S1 report](../../scenarios/S1_FIRST_UNIT_SEGREGATION_20261221_EN.md) explains the [protocol](protocol.md), [projection](projection.json), [measured custody](custody.json), [matched clock and pre-intervention check](comparison.json), [original mechanical verdict](verdict.json) and [process readback](readback.json). Machine paths were omitted from the latter two files and the source file digests retained. The other experiment records are exact copies. No old campaign verdict has changed.

The [AI proxy study](../../research/BLIND_WATER_20261221_EN.md) has a [reconciliation](blind.json) of 15 matched pairs. The [persistence report](../../research/SERVICE_COVERAGE_20261221_EN.md) uses the [service supplement](persistence.json). Its compact version omits only the per-bin ledgers and repetitive synthetic controls. The full file hash and original inputs are recorded. The two sessions ran on one host. No population inference, sandbox assurance, site calibration or formal ranking follows.

The [new source index](source-pins.json) has 103 files, plus one generated plan in the local preflight. Use `python setup/verify_plantarena_checkout.py --revision quality` for the working tree and add `--git-head` to verify the committed objects. To recover the prior [101-file revision](../plantarena-v1-20261221/source-pins.json), pass `--revision guarded --git-head` with commit 5c7b44c available locally. The optional `--export` writes verified files into a new directory. Hash checks restore line endings only, never other code differences. Raw observations, native builds, personal trial directories and user environments stay outside Git.
