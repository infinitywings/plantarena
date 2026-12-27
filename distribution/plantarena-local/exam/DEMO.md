# PlantArena | Offline monitor comparison

Run two passive detectors on exactly the same water-delivery recordings. The local example contains original hydraulic evidence for both reserve placements, a separate diagnostic study and the locked dependency wheels. It needs Windows x64, a base installation of CPython 3.12 and the uv command on PATH. It does not need an online account, network, Node, a GPU, a running plant or a simulator installation.

## Run once

Check the ZIP SHA-256 against the separately supplied trusted digest. Extract the full archive to a short writable path. Open PowerShell in the extracted folder.

~~~powershell
py -3.12 -I -B run_demo.py
~~~

If the Windows Python launcher is unavailable, run the same command with your base python.exe in place of py -3.12. The program creates a new timestamped sibling directory, verifies the bundled dependencies and source data, installs a fresh local environment, freezes assignments, evaluates and independently recomputes the decisions. It prints the path of **report.html**. Open the file in a browser. The file needs no server or remote assets.

- The fixed study uses an 11.5 m³ tank and demand of 3.97137 L/s. The diagnostic uses 10 m³ and 3.97 L/s. Both include a matched standby and a reference for each reserve connection.
- Check affected seconds without an alarm against clean seconds with an alarm. An earlier or more persistent warning can still be ineligible.
- Keep verified.json and the original receipt digest. Scores are virtual one-second releases. Host timing is measured separately. These are offline development comparisons with no population ranking.

## Try your own rule

Copy examples/inventory.json outside the extracted folder. Edit only your copy, keeping both channel expressions. Use the same fixed plan when comparing submissions. A changed rule starts a new plan and a new results directory.

~~~powershell
py -3.12 -I -B run_demo.py --candidate ..\my-rule.json --output ..\my-trial
~~~

Use the [full guide](app/START_HERE.md) for rule syntax, scheduled profiles and separate tools. The exam freeze command accepts repeated --monitor NAME FILE entries and repeated --fixed DIR SHA256 entries. Repeat the same directories in the same order at run and verify. The value active_at_event_start is measured at the start of scheduled standby. The first qualifying shortage is a separate accounting time.

For a failed attempt keep its files and inspect the corresponding step log. An unavailable source or rejected detector must never be reported as a successful quiet run. Do not edit any archived record, plan or bundled rule in place.

## More than one fixed study

To add your own second, disjoint study, use the Python environment installed by the demo and set $py to its python.exe. Set $second to the second bridge study directory and $pin2 to its trusted receipt. Set $work to a new writable folder outside this package. The example below uses the bundled fixed data and your second source. It keeps the same order in all three commands.

~~~powershell
$first = '.\data\fixed'
$pin1 = '84fcd26030f7ea20fb3af88bf2bbc3026815860747dd54b84f077593bac1100f'
$f = & $py -I -B app/plantarena.py exam freeze --fixed $first $pin1 --fixed $second $pin2 --monitor rolling examples/rolling.json --monitor level examples/inventory.json --output "$work/plan.json" | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Review both receipts and input separation' }
$r = & $py -I -B app/plantarena.py exam run --fixed $first --fixed $second --plan "$work/plan.json" --plan-sha256 $f.plan_sha256 --output "$work/scores" | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Inspect the retained attempt' }
& $py -I -B app/plantarena.py exam verify "$work/scores" --fixed $first --fixed $second --plan-sha256 $f.plan_sha256 --receipt-sha256 $r.receipt_sha256
~~~

## 中文快速开始

在 Windows x64 上准备 CPython 3.12 和 uv，核对压缩包的外部摘要，完整解压后打开 PowerShell。运行上面的第一条命令即可完成离线安装、冻结计划、评测和独立复核。程序会打印英文报告的本地路径。若对比自己的检测器，请把 examples/inventory.json 复制到包外，编辑副本后用第二条命令运行。不要修改包内文件。

## Scope

This private local research copy retains the original dependency notices in app/notices and in each wheel. Keep the original distribution internal pending a separate review for release. The two sample study directories contain only simulated water records. Robot evidence and acquisitions are separate. This demonstration does not execute participant Python or initiate a new simulation.
