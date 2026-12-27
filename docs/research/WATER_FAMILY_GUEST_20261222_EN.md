# First use with an incomplete water brief

A fresh agent received the [English guide](../../distribution/plantarena-local/family/START_HERE.md), an installed environment and a short request. It had no access to experiment records or source code for guidance. The trial used an automated guest on the same host. A new human participant and an independent machine remain untested.

> I want to spot abnormal water delivery to two equally served customers. We have a pump, a tank and parallel filters. I do not know where the backup line joins.

## What happened

The [original note](../evidence/plantarena-family-20261222/guest01/NOTE.md) records four unsuccessful planning attempts. The guest selected two parallel paths, rephrased equal service, removed the final sentence and explicitly requested both reserve positions. The first acquisition returned a permission error when restoring the source working directory. The complete first attempt remains local under `outputs/plantarena_family_20261222/kit/guest01/results`. Its [unverified audit](../evidence/plantarena-family-20261222/guest01/unverified-audit.json) and receipt identity remain in the checkout. The original failure includes a machine-local path.

A retry with the same plan in a new directory passed. The [guest detector](../evidence/plantarena-family-20261222/guest01/detector.json) combined a low stored volume condition and a 30-second drop. It warned 473 seconds before onset with no clean alarm seconds for both joins. It was inactive for 927 of 1,560 qualifying seconds downstream and 956 of 1,590 upstream. The extra unmet volumes were 138.01 L and 141.24 L respectively.

## Guided entry

The separate [guided launcher](../../setup/guided_water.py) retains both the original and translated text, character offsets and uncertainty labels in [interpretation.json](../evidence/plantarena-family-20261222/guest01/interpretation.json). It treats unspecified plural parallel filters as two identical paths for this diagnostic. An explicit unknown backup location schedules both joins. The phrase “equally served” never supplies the missing distinction between a total rate and a per-customer rate. Conflicting counts, placements and rate meanings still require clarification. The launcher switches to a new writable working directory before the solver starts. The frozen study and its original release remain unchanged.

Use the existing checkout or add the guided script under `setup/` in a separate copy of the original source kit. Use the environment and diagnostic from the guide. The following commands assume the checkout root, with the Python interpreter and approved engine already configured.

```powershell
$brief = 'I want to spot abnormal water delivery to two equally served customers. We have a pump, a tank and parallel filters. I do not know where the backup line joins.'
$rule = 'docs/evidence/plantarena-family-20261222/guest01/detector.json'
& $py -I -B setup/guided_water.py run --brief $brief --candidate $rule --folder ..\new-water
```

Save both printed digests separately. Use the first command below to authenticate the interpretation and re-create the plan. The second command checks native evidence and decisions without the producer or the simulator.

```powershell
& $py -I -B setup/guided_water.py verify --folder ..\new-water --interpretation-sha256 $mapping --receipt-sha256 $receipt
& $python -I -S -B setup/review_water_family.py ..\new-water\study --receipt-sha256 $receipt
```

The exact original text ran under the restricted execution environment after the change. All twelve raw input, binary and direct CSV files matched the manually clarified retry. The service and alarm summaries agreed, including all 42,480 decisions. This is an author regression check using the known brief. A fresh blind evaluation of the revised entry is still needed.

[Reviewed retry](../evidence/plantarena-family-20261222/guest01/reviewed.zip) · [Guided run](../evidence/plantarena-family-20261222/guest01/guided.zip) · [Original and revised checksums](../evidence/plantarena-family-20261222/guest01/comparison.json) · [Independent readback](../evidence/plantarena-family-20261222/guest01/guided-recheck01.json)
