# PlantArena checked source kit

Run the checked study command without a project checkout. This private development export supports guarded water delivery and recorded robot handoff. A water study uses a separate, hash-pinned local EPANET 2.3 diagnostic with a modified pressure-demand convergence check. The kit launches no robot simulator. It makes no claim about field performance, treatment quality, isolated execution or rankings.

## 1. Set up offline

Verify the archive's SHA-256 against the trusted release receipt, then extract the whole archive. Keep the original file bytes and line endings. Open PowerShell inside the extracted folder. Keep the virtual environment, engine, recordings, detector and study results outside the extracted tree.

You need Windows x64, a working base CPython 3.12 executable, uv, Node.js 22 or later for evaluation, and a local folder containing the 24 original dependency wheels named in wheels-win-py312.json. The wheels directory from the earlier dev6 offline kit works. No wheel or solver DLL is included in this source ZIP. The example paths below assume a separate sibling folder named wheels. Change $python and $env:PLANTARENA_NODE to your own verified absolute paths.

~~~powershell
$python = 'C:\Path\To\Python312\python.exe'
$env:PLANTARENA_NODE = 'C:\Path\To\node.exe'
& $python -I -B install_dependencies.py --wheels ..\wheels --venv ..\venv
if ($LASTEXITCODE) { throw 'Installation failed' }
$py = '..\venv\Scripts\python.exe'
& $py -I -B plantarena.py doctor
~~~

The helper checks artifact names, sizes and SHA-256 values before installing dependencies. It disables package indexes, source builds, dependency discovery, Python downloads and cache reuse. It uses a temporary scratch directory with an initially empty cache. A WNTR pkg_resources warning on stderr can occur with this locked dependency set. Use JSON on stdout for application results. Set TEMP and TMP to writable local paths when necessary.

## 2. Plan without the engine

~~~powershell
& $py -I -B plantarena.py example --output ..\monitor.py
$brief = 'Monitor water delivery through a pump and a 9.625 m3 tank with customer demand 3.91137 L/s'
& $py -I -B plantarena.py plan --brief $brief --output ..\plan.json
$planPin = (Get-FileHash -LiteralPath ..\plan.json -Algorithm SHA256).Hash
~~~

Review the brief, assumptions, units, numerical limits and equipment graph before using the plan. For known demand use 2 through 6 L/s. Supported storage capacity is 8 through 16 m³. Leave unknown values unspecified and add --alternatives to explore supported assumptions. A single service must be clear. Use --service delivery if a water anomaly detection request is ambiguous.

Planning and offline verification do not require the diagnostic DLL. Doctor can report missing water or Node prerequisites and still exit successfully when only planning and verification are available. Look for water_prerequisites set to true before a water acquisition. Keep the original brief, detector and receipt hashes separately. Only attach Python detector code you trust. It runs with your local operating system privileges.

## 3. Opt in to the local water diagnostic

A compatible engine must be obtained separately from the local research operator. Its binary SHA-256 is **2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343**. The checksum binds an isolated Windows x64 diagnostic build of EPANET 2.3 using a demand convergence comparison of 0.00001 ft³/s. Standard library releases and the default WNTR solver do not have this identity. The helper copies the supplied binary, diagnostic provenance, LICENSE and AUTHORS to a new sibling directory. No global installation is performed.

~~~powershell
$source = 'C:\Path\To\Reviewed\diagnostic.dll'
$copy = & $python -I -B provision_engine.py --source $source --output ..\engine | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Check the supplied engine and output directory' }
$env:PLANTARENA_EPANET23_DLL = $copy.engine
& $py -I -B plantarena.py doctor
& $py -I -B plantarena.py evaluate --plan ..\plan.json --plan-sha256 $planPin --detector ..\monitor.py --output ..\water
~~~

Keep all native evidence and the outer receipt. A failed arm, a numerical mismatch or an incomplete record cannot be substituted by a successful retry. A new attempt needs a fresh output directory. The diagnostic checks numerical behavior for a bounded model. An eligible detector does not establish physical or chemical treatment validity.

The detector receives tank inventory once per second. A one-hour reference and matched standby arm use a 60 s warmup and a ten-second service accounting grid. The reader checks customer pressure and delivery at all 3,601 native endpoints. Both arms must pass before service and alarm scoring. The pressure-law prediction never replaces a recorded delivery.

The paired summary is saved as results.json. Look at verified, completed, all_eligible and comparison_available separately. Evidence verification can succeed even when an alarm rule does not meet eligibility. For a direct run without the review step, replace --plan and --plan-sha256 with --brief and supply the same service details. Use a fresh output path.

## 4. Verify later

For a new run, immediately save the outer receipt hash in a trusted location. For a transferred run, use the digest supplied independently by its producer.

~~~powershell
$pin = (Get-FileHash -LiteralPath ..\water\receipt.json -Algorithm SHA256).Hash
& $py -I -B plantarena.py verify ..\water --receipt-sha256 $pin
~~~

## 5. Use a recorded robot handoff

The robot route requires a compatible, complete native pair folder with a manifest.json, both original arms and all original runtime and actor evidence. Obtain the SHA-256 of that manifest from a trusted source separately. Use the same settings as the recording. Keep this archive outside the kit. The following example assumes a three-package campaign with generation 2, a 15-second hold and seed 207. The original PowerShell launcher is present only for source identity verification. The native runner, ROS2 installation, Isaac assets, solver libraries and study archives are excluded.

~~~powershell
$native = 'C:\Path\To\RecordedPair'
$nativePin = 'REPLACE_WITH_TRUSTED_SHA256'
$robot = 'Monitor robot handoff of 3 packages at the inspection station'
& $py -I -B plantarena.py evaluate --brief $robot --service handoff --delay-generation 2 --hold-s 15 --seed 207 --recorded-pair $native --recorded-sha256 $nativePin --detector ..\monitor.py --output ..\robot
~~~

A recorded run contributes no additional physical sample. The portable entry point refuses live robot acquisition. Use only plantarena.py as the entry point. Exit 0 means the command completed, 2 signals invalid input or evidence, 3 requests clarification, 4 means unsupported scope and 5 indicates a withheld or incomplete study. Always inspect the status and any separate eligibility or admission flags.

## Notices

sources.json records the exact SHA-256 of each source and notice file. The source manifest supports local consistency. It cannot establish the authenticity of a ZIP by itself. The notices directory contains exact copies of 54 license and notice files from the pinned dependency wheels, the inventory of those files and the original EPANET 2.2 and 2.3 license and author texts. The 2.2 texts accompany the WNTR dependency context. The 2.3 texts accompany the separately supplied diagnostic. This local export makes no determination of third-party redistribution rights.
