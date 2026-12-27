# Check the water example before installing

This companion to PlantArena Local 0.1.0.dev3 includes a complete recorded example and a small Python reader. Extract into a new directory. From that directory run the command below with Python 3.12. The reader uses the standard library and reads saved data. It never imports the example detector or simulates anything.

~~~powershell
python -I -S -B check_water_blocks.py example/run example/service.json --receipt-sha256 c833dc7118ca292c16d9792f632154cce8114886ca4321c4e01a71214f704d5a
~~~

For a new simulation or an independent check of the hydraulic binaries, follow **README.md** for installation. Use a new output directory. The robot recording is separate. Always use a trusted detector because evaluation executes Python code with your local permissions. The examples here use PowerShell.

## Understand the three scenarios

A first-time AI user had a 10,000 litre tank and a pump but no measured demand. It chose the delivery objective and the level-guard layout, held tank capacity fixed and varied only unspecified demand. The detector raises an alarm after a ten percentage point fall in stored volume and clears it after a three point rebound. It sees no customer delivery labels.

| Assumed demand | Extra unmet demand | Alarm active during qualifying shortage | Eligible |
|---|---:|---:|---|
| 2 L/s | 0 L | Undefined | No event |
| 4 L/s | 170.642 L | 607 / 1,440 s | Yes |
| 6 L/s | 822.168 L | 1,012 / 2,750 s | No, excessive alarm time in healthy conditions |

At 2 L/s there were 1,036 alarm seconds despite no additional shortage. At 6 L/s even the healthy reference spent 2,885 seconds in alarm. These are sensitivity cases. No probabilities were assigned to the demand values.

## Recompute the volume

Ignore seconds 0 through 59 for scoring. Form 354 complete ten-second blocks beginning at second 60 and ending just before 3,600. Within each arm and block, subtract the **sum** of the ten one-second delivered volumes from the required ten-second volume. Clip the resulting block deficit at zero once. Subtract the clipped reference deficit from the clipped case deficit, then sum those signed differences.

For example, if the customer needs 4 L/s, receives 3 L/s for five seconds and 5 L/s for five seconds, the block total is 40 L. The measured block deficit is zero. Clipping each second separately would yield 5 L and change the question being measured.

A block qualifies when the excess is at least 0.0001 m³ (0.1 L). For alarm persistence, count only seconds in qualifying blocks with a score strictly above the frozen threshold. The silent-volume measure counts only qualifying blocks with no active seconds. With no qualifying blocks the coverage fraction is undefined.

## Repeat with the installed CLI

After installing with **README.md**, run the commands below. Keep the hash returned by evaluation outside the study. The **outer** receipt identifies the full intake folder. Coverage also prints the **inner** receipt of the embedded study. Use the outer receipt for both CLI commands against the intake folder. The included example pin applies only to the example as shipped.

~~~powershell
$py = '.\.venv\Scripts\python.exe'
$pin = 'c833dc7118ca292c16d9792f632154cce8114886ca4321c4e01a71214f704d5a'
& $py -I -m plantarena_local verify example/run --receipt-sha256 $pin
& $py -I -m plantarena_local coverage example/run --receipt-sha256 $pin --output new-service.json
& $py -I -m plantarena_local plan --brief 'Check water delivery from a pump and a 10,000 litre tank' --service delivery --layout level-guard --alternatives --output new-plan.json
& $py -I -m plantarena_local evaluate --plan new-plan.json --detector example/monitor.py --output new-study
~~~

If a brief only mentions anomaly detection or does not map to a known service, exit 3 asks for clarification. Use `--service delivery` when the objective is meeting customer demand. If using an offline package cache, check that the pinned packages are already present. A clean computer needs the dependencies specified in **README.md**.

The compact reader checks arithmetic and saved data consistency. Full native verification uses the installed CLI. This development example was collected on one Windows host by an AI proxy. It provides no human usability estimate, calibrated site prediction, authentication of the publisher or formal ranking.
