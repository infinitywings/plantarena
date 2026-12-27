# PlantArena Local dev5

Describe a water delivery service, leave unknown sizes unspecified, attach a trusted Python detector and verify the evidence. The decimal command runs fresh EPANET simulations. The original commands still support recorded robot handoff, original water studies and their guarded coverage reader. This development kit runs locally under your OS permissions. Only use trusted code and data.

## Install on Windows x64

Verify the release ZIP against the digest supplied separately. Extract it and open PowerShell in the extracted folder. Use a **full path to a working base installation of 64-bit CPython 3.12**. For example, if the Python launcher is installed, run py -0p to list paths, then set $python below to one of the actual python.exe paths. A PATH shortcut such as python3.12.exe may refer to an interpreter that was moved or removed. The helper verifies the interpreter before and after creating the environment.

~~~powershell
$python = 'C:\Path\To\Python312\python.exe'   # replace with your verified absolute path
& $python -I -B -c "import sys,struct; print(sys.executable,sys.version_info[:3],struct.calcsize('P')*8)"
& $python -I -B .\install.py --venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -I -m plantarena_local doctor
& $py -I -m plantarena_local example --rolling monitor.py
~~~

Confirm Python 3.12 and 64 bits. The offline installer requires uv on PATH and a populated cache of the 24 packages in requirements-win-py312.lock. It passes the exact running interpreter to uv. It refuses to replace an existing environment. The archive excludes Python, uv, Node and these dependencies. Doctor and evaluation require Node.js 22 or later. Use $env:PLANTARENA_NODE to specify an absolute node.exe path if needed. WNTR 1.3.2 may emit a pkg_resources deprecation warning on stderr. Keep the pinned setuptools version.

## Try an incomplete brief

~~~powershell
$brief = 'I want to test an anomaly detector for water delivery. There is a pump and one storage tank, and customer demand is 14.292 m³/h. I have no tank size yet.'
$plan = & $py -I -m plantarena_local decimal plan --brief $brief --layout level-guard --alternatives --output plan.json | ConvertFrom-Json
$plan.explicit_unknowns
$plan.candidates
~~~

Review plan.json. The unknown tank capacity generates three candidates of 12, 8 and 16 m³. The flow stays at 3.97 L/s in each candidate. Without --alternatives, the planner uses the declared default of 12 m³. The supported range is 8 to 16 m³ and 2 to 6 L/s. Explicit rates must be exactly representable in the hydraulic input format with up to 11 significant digits in L/s. Pick fresh output paths for each run.

~~~powershell
$result = & $py -I -m plantarena_local decimal evaluate --plan plan.json --plan-sha256 $plan.file_sha256 --detector monitor.py --output study | ConvertFrom-Json
$result.cells
$result.receipt_sha256
& $py -I -m plantarena_local decimal verify study --receipt-sha256 $result.receipt_sha256
~~~

For a direct run, use the same brief and flags in the evaluate command.

~~~powershell
& $py -I -m plantarena_local decimal evaluate --brief $brief --layout level-guard --alternatives --detector monitor.py --output direct
~~~

The physical output is additional unmet demand in m³. Multiply by 1,000 for litres. Each reference and scheduled standby arm spans one hour. The detector sees only tank inventory at 1 Hz. The judge starts after a 60 s warmup and computes shortfall after aggregating each 10 s block. Look at the eligible field as well as the physical results. Keep the trusted receipt hash separately. Offline verification reads the original records without executing the detector, Node or the solver.

## Unknowns and exclusions

Use short, separate statements such as “Tank capacity is unspecified.” or “Customer demand is unknown.” A missing service can be clarified with --service delivery. An absent tank or pump is unsupported. A stated capacity combined with “I have no tank size yet” needs clarification. Remove the obsolete statement when providing the value. The parser recognizes bounded English and Chinese phrases. Review the plan for any ambiguity. The solver represents filtration as a hydraulic resistance and cannot establish chemical treatment quality.

New decimal plans use plantarena.intake.water.v3 and retain the original brief, the missing fields and their text positions. The decimal verify command accepts v2 evidence from dev4. Existing v2 plans are checked for contradictory claims before use. Use plan, evaluate and verify without the decimal prefix for the historical intake.v1 and recorded robot route. Use coverage only for historical level-guard studies. See LEGACY.md for those command examples. Use the installation steps in this document for the current wheel.

The reference detector in monitor.py implements initialize(header) and score(frame, state). Replace it with a compatible trusted module. The robot path requires a compatible native pair and its separately supplied manifest digest. No live robot, PLC, chemical process model, isolated submission sandbox or official ranking is included. Exit 0 indicates success, 2 invalid input or evidence, 3 clarification, 4 unsupported scope and 5 incomplete execution.
