# A first use of the installed PlantArena workflow

21 December 2026 · Private Windows kit · AI proxy on the same host

A fresh agent session received the [dev3 ZIP](../../outputs/plantarena_intake_install_20261221/build01/plantarena-local-intake.zip), its digest, local tooling locations and a short brief. It had no prior project conversation and was instructed to use only the kit, its user guide and its own work area. This is a usability check under a restricted brief. We did not run a controlled human study or isolate a hostile process.

> I want anomaly detection for water treatment. A pump sends filtered water into a 10,000 litre tank. I want to know whether customers still get enough water when conditions change, though I don't know demand.

## Outcome

The first command returned exit 3. The agent selected delivery, retained the 10 m³ tank and chose the checked inlet and outlet layout. This required one service clarification. It supplied no fixed demand. The plan proposed 4 L/s and sensitivity values of 2 and 6 L/s. It wrote a causal [storage detector](../../outputs/plantarena_user_20261221/guest_a/monitor.py) using a 10 percentage point drawdown to alarm and a 3 point rebound to clear. It ran all six hydraulic arms, then verified the external receipt and computed a service report.

| Demand | Added unmet demand | Lead | Active / affected seconds | Lost volume in wholly silent blocks | Decision |
|---|---:|---:|---:|---:|---|
| 2 L/s | 0 L | Undefined | 0 / 0 | 0 L | No event |
| 4 L/s | 170.642 L | 649 s | 607 / 1,440 | 65.672 L | Eligible |
| 6 L/s | 822.168 L | 413 s | 1,012 / 2,750 | 402.991 L | Excessive occupancy |

At the lowest demand, a 1,036 s case alarm coincided with no additional shortage. At the highest demand, 2,885 reference seconds were already in alarm. The agent's favorable base-case result does not survive every plausible demand. Demand measurement is a material clarification before judging this monitor.

The [independent host audit](../../setup/audit_intake_first_use.py) reproduced the turning-point state machine from measurements. It checked every decision, including warm-up, for 21,600 samples and 21,240 scored opportunities. Its [receipt](../evidence/plantarena-controller-20261221/first_use01.json) binds the participant detector, original study and supplementary report. This uses the same hydraulic family as earlier development, with no claim of unseen-family performance.

## What went wrong and what changed

- An initial folder permission failure redirected extraction into the launch workspace. The agent moved its own six new kit files to the intended folder, checked them and removed the empty temporary folder. It found an unsuitable default Python and used a local 3.12 interpreter and a copy of the 24 pinned dependency cache entries. A new machine still needs these dependencies for a fresh simulation. See the [preserved setup log](../../outputs/plantarena_user_20261221/guest_a/bootstrap-failures.txt).
- The first independent calculation clipped each second before adding ten samples. At 4 L/s this changed the total by about 0.0000011 L, enough to fail the check. The [first discrepancy](../../outputs/plantarena_user_20261221/guest_a/check.err) and [corrected independent calculation](../../outputs/plantarena_user_20261221/guest_a/check2.out) remain. The [new guide](../../distribution/plantarena-local/first-use/START_HERE.md) includes a numerical example and distinguishes the intake receipt from the nested study receipt.
- A second interpreter reproduced every coverage cell but failed an initial byte-equality check on the complete JSON. The only differing field was the Python version (3.12.14 versus 3.12.13). The original output is retained. The [relocation check](../evidence/plantarena-controller-20261221/example01/recheck02.json) verifies all fields and reports that difference explicitly. It also rejects an incorrect receipt.

## Try it

Download the [private kit with the recorded study](../../outputs/plantarena_plc_20261221/example01/PlantArena-Local-dev3-with-example.zip) and extract it to a new directory. The [build receipt](../evidence/plantarena-controller-20261221/example01/receipt.json) records its content digest and the original package pin. The wheel is byte-identical to the tested dev3 wheel. The supplemental archive includes the participant's monitor, input, output, complete hydraulic evidence and coverage data. The lightweight checks require Python 3.12 and no third-party packages.

```powershell
python -I -S -B check_water_blocks.py example/run example/service.json --receipt-sha256 c833dc7118ca292c16d9792f632154cce8114886ca4321c4e01a71214f704d5a
```

This path independently verifies block arithmetic against the saved boundaries and scores. Use the installed CLI for the separate native and scoring review. It reproduced all three cases without Node on the verification path. The [package builder](../../distribution/plantarena-local/first-use/build_example.py) accepts the original local outputs directory and a new destination. The developer's [original kit validation](../../distribution/plantarena-local/intake/VALIDATION.md), [participant report](../../outputs/plantarena_user_20261221/guest_a/report.md) and raw command records are retained.
