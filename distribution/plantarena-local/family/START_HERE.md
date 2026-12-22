# PlantArena | Water delivery from a short brief

Use a passive detector to monitor stored water while a pump enters scheduled standby. Compare matched one-hour runs and inspect what happened at each outlet. A pressure-driven EPANET simulation computes the flows. The filter model is a hydraulic resistance. This kit makes no claim about contaminant removal, drinking-water quality, field safety or formal ranking.

## Review a completed study without installing dependencies

Extract a trusted source ZIP into a new folder and open PowerShell there. Keep your data and all outputs **outside** this folder. Check archive hashes against the release note before extraction. For a separate recorded study, extract the evidence ZIP into a sibling folder named `results`. Use stock CPython 3.12 and the expected digest of the original `receipt.json` from a trusted record.

```powershell
$python = 'C:\Path\To\Python312\python.exe'
$pin = '2c71fa4e666ab19ed648a33e2e19dc6e0ad33b01fc0f7a51c5416c6a0e67db81'
& $python -I -S -B setup/review_water_family.py ..\results --receipt-sha256 $pin --output ..\audit.json
```

That digest applies only to the published example with 32 settings and eight separate repeat controls. For your own runs replace it with the value printed at completion. The independent reader uses the standard library. It checks raw inputs, service losses, alarm decisions, paired prefixes and exposure. It does not run a monitor or authenticate the host, planner, elapsed times or presentation.

## Prepare a fresh simulation

Use Windows x64 with base CPython 3.12 x64 and uv. Ask the research operator for the 24 wheels listed in `wheels-win-py312.json` and the project-specific EPANET 2.3 diagnostic DLL. Both are supplied separately. It is a modified research build with SHA-256 `2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343`. The install helper uses only local wheels. The engine helper checks and stages the existing binary with its notices. Choose new locations for all outputs.

```powershell
& $python -I -B install_dependencies.py --wheels ..\wheels --venv ..\env
if ($LASTEXITCODE) { throw 'Check the Python version, wheels and uv.' }
$engine = & $python -I -B provision_engine.py --source 'C:\Path\To\diagnostic.dll' --output ..\engine | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Check the approved DLL and output path.' }
$env:PLANTARENA_EPANET23_DLL = $engine.engine
$py = '..\env\Scripts\python.exe'
```

## Try a short description

```powershell
& $py -I -B setup/water_family.py run --brief 'Monitor water delivery through a pump, filter and tank.' --output ..\first
```

Open `..\first\report.html` locally. Keep the printed `receipt_sha256` outside the result directory. Use that value to run the independent review above with `..\first` in place of `..\results`. The built-in check also regenerates the plan and report. A WNTR dependency warning on stderr is possible. JSON results are written to stdout.

A request for generic water treatment may need clarification. State that you want to evaluate **delivery quantity**. You can specify a tank of 8 to 16 m³ and constant **total** demand of 2 to 6 L/s. Omitted values default to 12 m³ and 4 L/s. The default uses one filter, one outlet and a downstream reserve. The planner supports one or two identical parallel filters and one or two outlets receiving equal demand shares. Alternatives change hydraulic resistance. The geometry and pump curve are fixed catalogue assumptions.

## Add your own detector

```powershell
& $py -I -B setup/water_family.py example --output ..\my-rule.json
```

Edit `..\my-rule.json` in UTF-8 without a BOM. Keep the version and both sensor keys. Only `stored_volume` runs here. For example, replace the entire value of `stored_volume` with the following expression.

```json
{"op":"all","args":[{"op":"below_fraction","fraction":0.72},{"op":"drop_fraction","lag":15,"fraction":0.002}]}
```

A rule returns 0 or 1 once per second. Fractions are relative to tank capacity. A drop compares the current sample with one 1–120 seconds earlier. Insufficient history gives zero for that condition. Combine 2–4 conditions using `any` or `all`. Tree depth is limited to four, node count to 15 and file size to 8,192 bytes. The participant receives stored volume and its scale. A new rule instance starts each arm with no access to case labels, elapsed time, customer delivery, external files or actuators. Each monitor receives the same 7,200 samples per pair and 300 seconds of wall allowance. The first 60 seconds in each arm are warm-up. Use a distinct rule from the two built-in controls.

```powershell
$brief = 'Monitor water delivery. Two customers share total demand of 4 L/s equally.'
$draft = & $py -I -B setup/water_family.py plan --brief $brief --filters both --reserve-join both --candidate ..\my-rule.json --output ..\plan.json | ConvertFrom-Json
if ($LASTEXITCODE) { $draft; throw 'Resolve the request before running.' }
$draft.assumptions
$draft.scheduled
```

Check `panels[0].cells` in `..\plan.json` for each generated profile, equipment graph and operating values. The example produces four settings. For a new run with the reviewed plan use the exact digest. A modified plan needs a new generation step.

```powershell
& $py -I -B setup/water_family.py run --plan ..\plan.json --plan-sha256 $draft.plan_sha256 --output ..\mine
```

Alternatively, pass the same brief and options directly to `run`. An example in Chinese is `监测供水系统的水量是否异常。有一个水泵、两个并联过滤器和一个12立方米的储水罐。两个用户平均分摊总需求每秒4升。备用水源接在过滤器上游。`

## Interpret the report

Standby runs from second 360 through 1,799. The normal reference keeps the same hardware. Each 10-second interval sums positive shortages at each outlet separately. At least 0.1 L of additional unmet demand relative to normal qualifies. Recovery requires two consecutive clear bins after restart. Early warning, clean-period alarm burden and silence during shortage answer different questions. Missing recovery at one hour remains unresolved. A no-effect case cannot earn warning credit.

A verified receipt may include physically **withheld** settings. These have no detector scores. A failed attempt remains unverified. Preserve the directory and choose a new name for future runs. Exit code 2 indicates bad input or a verification error. Code 3 indicates an unverified failure in a recorded run. A local receipt cannot establish an isolated public exam.

Use `study --output ..\panel` in place of `run` to reproduce the registered four-panel design with the included guest JSON. Open `report.html` for the 32 primary settings and `repeat.html` for the eight controls. The independent reader accepts `--contrasts ..\contrasts.json` for this design only. A fresh receipt will differ because native report times and measured costs are recorded.
