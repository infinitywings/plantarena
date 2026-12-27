# PlantArena Local 0.1.0.dev4

Use **plantarena-local decimal evaluate** for a water delivery study that keeps the specified customer demand through the profile, EPANET input and scoring records. This development kit also runs the older water study, its service coverage reader and recorded robot handoff studies. Only run Python detectors you trust. The kit provides local consistency checks without submission isolation or formal rankings.

## Install from this directory

Use Windows x64, CPython 3.12 and Node.js 22 or later. This archive contains the application, a dependency lock and the earlier command guide. The interpreter, Node and the dependencies are external. The commands assume uv and its populated local package cache. Confirm the ZIP and wheel hashes against an independently supplied release record. The hashes inside the archive alone cannot establish trust.

~~~powershell
uv venv --offline --no-project --python 3.12 .venv
$py = '.\.venv\Scripts\python.exe'
uv pip install --offline --python $py --link-mode copy --only-binary :all: -c requirements-win-py312.lock .\plantarena_local-0.1.0.dev4-py3-none-any.whl
uv pip check --offline --python $py
& $py -I -m plantarena_local doctor
& $py -I -m plantarena_local example --rolling monitor.py
~~~

If doctor finds an older Node, set PLANTARENA_NODE to the absolute path of a supported node.exe. WNTR 1.3.2 may print a deprecated pkg_resources warning on stderr. Keep the pinned setuptools release. Read JSON on stdout. Use fresh output paths for each run.

## Run immediately

~~~powershell
$brief = 'Monitor water delivery from a 10,000 L tank with demand 3.97 L/s'
& $py -I -m plantarena_local decimal evaluate --brief $brief --layout level-guard --detector monitor.py --output demo
~~~

The reference and scheduled standby simulations each cover one hour. Only tank volume at 1 Hz goes to the detector. The first 60 seconds warm up the monitor. The judge uses 10-second blocks of measured delivery and requested demand. The operational quantity is **extra unmet volume in m³**. Multiply by 1,000 for litres. Check cells[0].eligible as well as status. A verified result can show a detector failing eligibility or no additional shortage.

## Review first and check later

~~~powershell
$review = & $py -I -m plantarena_local decimal plan --brief $brief --layout level-guard --output plan.json | ConvertFrom-Json
$review.candidates
$review.file_sha256
~~~

Open plan.json to check the service, assumptions, budget, controls and full graph. Confirm the flow strings in candidates[0].flow and the customer demand in the SI profile. After review, retain the printed plan digest. A plan cannot be combined with new settings.

~~~powershell
$run = & $py -I -m plantarena_local decimal evaluate --plan plan.json --plan-sha256 $review.file_sha256 --detector monitor.py --output reviewed | ConvertFrom-Json
$run.receipt_sha256
& $py -I -m plantarena_local decimal verify reviewed --receipt-sha256 $run.receipt_sha256
~~~

Keep the receipt hash separately. Later verification takes the entire evidence directory. It recomputes physical consequences and alarm timing without calling Node, the detector or a new hydraulic solver. It also compares the exact demand in both saved hydraulic.inp files, both one-second boundary ledgers and the judge intervals. The decimal reader checks recorded inputs. It does not increase the numerical accuracy of an instrument or the solver.

## Scope and compatibility

- Use a constant customer demand of 2–6 L/s. Equivalent forms include 0.00397 m³/s, 238.2 L/min and 14.292 m³/h. A plain decimal --demand-lps is also supported. A rate requiring more than 11 significant digits in L/s needs clarification. Conflicting measurements, pressure specifications, pump ratings and unsupported chemistry cannot be silently substituted.
- A missing service can be clarified with --service delivery. Add --alternatives to vary unspecified demand or storage within the model envelope. A fixed demand remains fixed. The guarded layout uses checked inlet and discharge pipes. The original layout can fail conservation when full. A failed execution retains its evidence.
- The decimal command supports plan, evaluate and verify for water delivery only. These plans have version plantarena.intake.water.v2. Use the older commands without the decimal prefix for plantarena.intake.v1 and study.dev3 data, including level-guard coverage. Use the wheel installed above for all commands in [the earlier guide](LEGACY.md).
- The robot route consumes compatible recorded pairs with a separately supplied manifest hash. No robot simulator or controller launches. The solver and robot recordings are external to this wheel. A previously acquired pair adds no fresh physical sample.
- A trusted detector implements initialize(header) and score(frame, state). Inspect monitor.py as a working example. A fresh process starts for each arm. There is no shared timer or physical truth in the detector input. A trusted local module has the operator's OS permissions.
- Exit codes are 0 for success, 2 for invalid invocation or evidence, 3 for clarification, 4 for unsupported requests and 5 for incomplete evaluations.
