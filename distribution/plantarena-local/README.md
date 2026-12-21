# PlantArena Local · water delivery

This development wheel evaluates a trusted Python detector on a pair of local water-supply simulations. It accepts a brief, shows the resolved assumptions, runs EPANET 2.2 and independently recomputes hydraulic and alarm metrics. No project checkout, cloud credentials, npm packages, GPU, robot simulator or PLC service is required.

## Install on Windows x64

Use CPython 3.12 x64 with Node.js 22 or later on PATH. The packaged runtime constraints match the Windows test environment. The Python wheel contains the application, detector example, machine-readable profile, schema and JavaScript judge. It does not bundle Python, Node.js or dependency wheels. A normal installation requires the Python package index or an appropriate local cache. This wheel is for private development use.

Unzip the release into an empty directory. Compare the wheel hash to a trusted build receipt. The included SHA256SUMS and doctor command detect accidental changes, without authenticating the publisher.

```powershell
Get-FileHash .\plantarena_local-0.1.0.dev1-py3-none-any.whl -Algorithm SHA256
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install --only-binary=:all: -c requirements-win-py312.lock .\plantarena_local-0.1.0.dev1-py3-none-any.whl
& $py -m pip check
& $py -I -m plantarena_local doctor
```

With a populated uv package cache, these are the equivalent offline installation commands. Use a fresh destination.

```powershell
uv venv --offline --no-project --python 3.12 .venv
$py = '.\.venv\Scripts\python.exe'
uv pip install --offline --python $py --link-mode copy --only-binary :all: -c requirements-win-py312.lock .\plantarena_local-0.1.0.dev1-py3-none-any.whl
uv pip check --python $py
& $py -I -m plantarena_local doctor
```

If the correct Node version is installed outside PATH, set `$env:PLANTARENA_NODE` to the full path of its executable. The doctor command verifies the installed assets and loads the EPANET runtime. The `plantarena-local` console command is also available in the environment's Scripts directory.

## Run an evaluation

Use a new path for every attempt. The CLI does not overwrite existing studies.

```powershell
& $py -I -m plantarena_local example .\detector.py
$brief = 'Monitor water delivery from one pump and a 12 m3 tank at 4 L/s'
& $py -I -m plantarena_local plan --brief $brief --layout level-guard --output .\review.json
& $py -I -m plantarena_local evaluate --brief $brief --layout level-guard --detector .\detector.py --output .\run
& $py -I -m plantarena_local verify .\run
```

Read review.json before evaluating. The evaluation regenerates the plan from the brief. Use `--brief-file` for a UTF-8 file. For example, supply a less complete brief and measure how the result changes with missing quantities.

```powershell
& $py -I -m plantarena_local evaluate --brief 'Monitor delivery from a water tank' --alternatives --layout level-guard --detector .\detector.py --output .\sensitivity
```

Each candidate normally has a clean hour and a matching hour with the pump unavailable from second 360 up to second 1800. Use `--normal-control` to obtain two clean arms. The legacy original layout uses a shared tank branch. The optional level-guard layout has independent checked inlet and draw paths, and a high-level switch. Its 3.8 m close and 3.5 m reopening thresholds are engineering assumptions. The two layouts have different physics. Keep their results separate. The original layout has a known full-tank conservation failure at 12 m³ and 2 L/s. Its failed receipt must remain in the study.

## Scope and interpretation

- Supported configurations have a single pump, tank, filter-equivalent resistance, reserve and pressure-dependent customer. Capacity is 8–16 m³ and demand is 2–6 L/s. The parser handles a limited set of English and Chinese briefs. Review defaults. Explicitly state delivery for an ambiguous request with `--service delivery`.
- Python detectors implement `initialize(header)` and `score(frame, state)`. Supply a finite scalar per frame. The input is reported buffer storage at one-second intervals. The decision threshold is strictly greater than 0.5 by default. The detector process has your local user privileges. Only run code you trust.
- Each study keeps inputs, native INP and binary results, scores, decisions, evidence hashes and independent readback. Verification reads stored physics and decisions without rerunning the detector. Keep the whole directory unchanged. This is local consistency checking. No third-party execution isolation, treatment chemistry, robot acquisition or official ranking is provided.
- Exit 0 means success for the requested operation. It does not certify a detector. Inspect study.json for physical excess volume, first consequential interval, timely warnings, clean alarm fraction and eligibility. A null effect remains an outcome. Exit 2 signals invalid input, missing runtime or failed verification. Exit 3 requests clarification, exit 4 means unsupported and exit 5 retains incomplete study results.
- WNTR 1.3.2 can print pkg_resources deprecation warnings. Keep the specified setuptools release. Only Windows x64 on CPython 3.12 has been exercised.

## Build from a project checkout

Create a dedicated build environment with CPython 3.12. Install setuptools 80.10.2, wheel 0.48.0 and packaging 26.4. Run `python distribution/plantarena-local/build.py outputs/my_fresh_build` at the repository root. The build copies an explicit source allowlist into a private namespace, preserves module bytes and checks the wheel's RECORD and every bundled study file. The release ZIP, unpacked release and build receipt are under the chosen build directory. The dependency constraints pin versions. Local checksums cover the wheel and packaged assets. This release provides no detached signature or Python dependency archive.
