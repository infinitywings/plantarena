# PlantArena bridge source kit · 本地研究试用

Start from a short water-delivery brief or a recorded robot handoff. The water route runs a separately supplied EPANET 2.3 diagnostic. The recorded robot route reuses native evidence. This kit is for local development. It provides no field validation, chemical-quality model, isolated submissions, or official ranking.

可用中英文描述一个供水需求，再核对生成的容量、用水量和备用水源连接位置。机器人场景需要另行提供原始录像对应的完整仿真记录，单独的视频或截图不足以复算。所有结果仅用于本地研究。

## 1. Set up offline · 离线准备

Verify the ZIP digest against a release receipt obtained independently. Extract it to an empty folder, open PowerShell there and leave the contents unchanged. Keep every detector, input file, recording, virtual environment and result outside that folder. Use fresh output names for every run.

Requirements are Windows x64, stock CPython 3.12 x64, uv, and the 24 external wheels from the original checked kit listed in wheels-win-py312.json. Evaluation also requires Node.js 22 or later. Planning and verifying existing results use neither Node nor the water library. Supply local paths in place of the examples below.

~~~powershell
$python = 'C:\Path\To\Python312\python.exe'
$env:PLANTARENA_NODE = 'C:\Path\To\node.exe'
& $python -I -B install_dependencies.py --wheels ..\wheels --venv ..\venv
if ($LASTEXITCODE) { throw 'Dependency installation failed' }
$py = '..\venv\Scripts\python.exe'
& $py -I -B plantarena.py doctor
~~~

For **new water studies** use the diagnostic DLL supplied separately by the research operator. It changes only the customer-demand convergence comparison to 0.00001 ft³/s. Its SHA-256 is `2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343`. The helper checks the bytes and copies the diagnostic and notices to a separate directory.

~~~powershell
$source = 'C:\Path\To\Approved\diagnostic.dll'
$copy = & $python -I -B provision_engine.py --source $source --output ..\engine | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Check engine source and output directory' }
$env:PLANTARENA_EPANET23_DLL = $copy.engine
& $py -I -B plantarena.py doctor
~~~

Check `water_prerequisites` before running. A successful doctor command can still report a missing prerequisite. WNTR may emit a pkg_resources warning on stderr. The application writes JSON to stdout.

安装前请从独立渠道核对压缩包摘要。水模型需要单独提供的指定 DLL 和依赖轮包。执行新试验前确认 `water_prerequisites` 为真。请将用户文件和结果保存在解压目录之外。

## 2. Plan a study · 先审阅计划

The following brief specifies one customer, a pump, a filter and a storage tank. Compare the two possible reserve connections. In the downstream arrangement the reserve joins after the filter. In the upstream arrangement it joins before the filter and shares its resistance.

~~~powershell
$brief = 'Monitor water delivery through a pump, a filter and a 9.625 m3 tank. Customer demand is 3.91137 litres per second.'
$plan = & $py -I -B plantarena.py plan --brief $brief --reserve-join both --threshold 0.63 --output ..\plan.json | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Resolve the planning response before evaluation' }
$plan | Select-Object domain, joins, scheduled, origin, plan_sha256
$planPin = $plan.plan_sha256
~~~

Review the original text in `conversion.original`, any unit change in `conversion.rewrites`, origins and assumptions in `parent.intake`, and the selected profiles and hydraulic graphs in `executable`. Only those selected branches run. The English example schedules two pairs. Keep the plan digest in a trusted place.

Customer demand must be constant and exactly representable within 2–6 L/s. Storage capacities range from 8 to 16 m³. With no reserve placement given, the default is downstream. Use `--reserve-join upstream`, `--reserve-join downstream` or `--reserve-join both` to make the choice explicit. A direct statement such as “The reserve joins before the filter” binds one placement. A conflicting choice requires clarification.

**中文示例** 默认容量为 12 m³。此处明确容量未知，用 `--alternatives` 比较 8、12、16 m³ 和两种备用水源接法，共六组成对试验。先核对每秒 4.137 升是否正确换算成 0.004137 m³/s。若希望只比较一种接法，添加 `--reserve-join downstream` 或 `--reserve-join upstream`。

~~~powershell
$zh = '我想监测供水系统的水量是否异常。有一个水泵和储水罐。用户需求为每秒 4.137 升。水箱容积未知。'
Set-Content -LiteralPath ..\request.txt -Value $zh -Encoding utf8 -NoNewline
& $py -I -B plantarena.py plan --brief-file ..\request.txt --alternatives --output ..\plan-zh.json
~~~

With both demand and capacity unspecified, `--alternatives` changes one parameter at a time around the defaults of 4 L/s and 12 m³. That yields five completions per placement. The plan is a sensitivity study within one storage family. It is not a factorial study or a probability distribution. Chemical and microbial quality questions require a different model.

## 3. Attach a detector and evaluate · 接入检测器

~~~powershell
& $py -I -B plantarena.py example --output ..\monitor.py
$study = & $py -I -B plantarena.py evaluate --plan ..\plan.json --plan-sha256 $planPin --detector ..\monitor.py --output ..\water | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Inspect status and the retained evidence' }
$study | Select-Object verified, scheduled, completed, comparison_available, all_eligible
$study.cells | Select-Object key, join, eligible, reasons, decisions
$pin = $study.receipt_sha256
~~~

Only run Python modules you trust. A separate process resets the detector for each arm. This is not a security sandbox. A detector runs with local user privileges. Use a fresh path and `--normal-control` to compare two normal runs without the standby treatment. For direct evaluation use the original planning options and brief in place of both plan arguments. A pinned plan accepts no physical or threshold overrides.

The generated example accepts water inventory or inspection fixture occupancy. To write your own monitor, save a UTF-8 Python file outside the kit. It must expose both callbacks below. This minimal water-only example uses a fraction of reviewed capacity. It is not calibrated.

~~~python
def initialize(header):
    if header["semantic"] != "stored_volume" or header["unit"] != "m3":
        raise ValueError("This monitor requires water inventory.")
    return {"port": header["port"], "capacity": header["scale"]}


def score(frame, state):
    volume = frame["values"][state["port"]]
    return float(volume < 0.55 * state["capacity"])
~~~

The header contains `abi`, `port`, `semantic`, `unit`, `scale` and `sample_period_s`. Water releases stored volume in m³. Handoff releases `inspection_fixture_occupancy` in items with scale 1. Each frame includes a one-based `seq`, a zero-based `time_s` and one released value. Return a finite scalar every second, including warmup. The score must be strictly above the reviewed threshold to count as active. Do not return a Boolean. A two-second wall watchdog applies to each score.

每个场景的两条轨迹分别启动新进程。用户只需要实现 `initialize(header)` 和 `score(frame, state)`。每秒读取一次被允许的信号，返回有限数值。请勿加载不受信任的代码。已确认的计划通过哈希锁定，不能在执行时覆盖阈值或其他参数。

## 4. Verify and interpret · 复算和解释

Store the **outer** receipt digest immediately. For a transferred run, use the original digest from a trusted separate channel. Keep the original input files, source kit and native records.

~~~powershell
& $py -I -B plantarena.py verify ..\water --receipt-sha256 $pin
$study.structural_contrasts
$study.parameter_contrasts
$study.sensitivity_scope
~~~

1. Check `verified`, `scheduled` and `completed`. Missing or withheld outcomes are unavailable. Keep their failures in the denominator.
2. Read the arm checks in each water cell's `numerical` field. Two one-hour episodes have 7,200 decisions including warmup and 7,080 scored opportunities. The scheduled standby is [360, 1800) s. The first 60 seconds are excluded from scoring.
3. Compare `physical.reference`, `candidate` and `excess` in m³. The service view gives litres and seconds. The initial warning can be early yet leave many affected seconds silent. Check `active_s`, `qualifying_s`, `wholly_silent_excess_L` and `recovery_state` under `service`. An undefined recovery does not imply a zero recovery time.
4. Look at `eligible` and `reasons` separately. Alarm occupancy, false starts or no qualifying event can exclude a verified result. `comparison_available` checks recorded consistency, including scores on identical public prefixes. It supplies no proof of isolation or fairness beyond the checks performed.
5. `structural_contrasts` compare upstream minus downstream for matching completions. `parameter_contrasts` report changes within each selected layout. Check `sensitivity_scope` before using the additional `sensitivity` report, which covers downstream water or a handoff only. A single completion provides no evidence about variation across alternatives.
6. In version 1.1, `inactive_case_decision_change` flags different decisions when neither reserve delivered any water. Check the raw stock difference and the detector's distance to its threshold before attributing these changes to the pipe layout.

The Chinese 4.137 L/s example explores a known numerical limit. The 8 m³ upstream standby can record a one-second reverse flow. Both checks withhold the entire pair, keep its hydraulic evidence and report exit 5. In that case use the returned receipt to verify the partial study. No comparison or detector score is available for that pair.

验证时要使用最外层 `receipt.json` 的原始摘要。先区分记录完整、结果可比较和检测器具备评分资格三件事。检查参考组是否已存在缺水，再看新增缺水量、报警覆盖时长、恢复状态和误报。对比上游和下游时只比较相同的参数补全，并注意差值的方向。

## 5. Recorded robot handoff · 已归档的机器人上下料

Use a complete, compatible original pair with both arms, the native files and its independently supplied manifest SHA-256. The example assumes three packages, a hold on package 2 for 15 seconds and seed 207. Reuse the generated dual-domain monitor, or substitute a compatible one. The kit cannot launch Isaac Sim or ROS2.

~~~powershell
$pair = 'C:\Path\To\RecordedPair'
$recordPin = 'REPLACE_WITH_THE_ORIGINAL_MANIFEST_SHA256'
$robot = 'Monitor robot handoff of 3 packages at the inspection station'
& $py -I -B plantarena.py evaluate --brief $robot --service handoff --delay-generation 2 --hold-s 15 --seed 207 --recorded-pair $pair --recorded-sha256 $recordPin --detector ..\monitor.py --output ..\handoff
~~~

Robot outcomes count late packages. A recorded pair contributes no fresh physical sample. An original launch script is preserved to verify source identity only.

退出码 0 表示命令已执行。2 表示输入或证据无效，3 需要澄清，4 超出范围，5 表示试验未完整完成或结果被保留待查。机器人结果按迟交包裹数解释，不能与水量损失直接相加。

## Distribution and limits

`sources.json` records local source integrity. It cannot by itself authenticate the ZIP. The inherited notices cover the 24 locked dependencies and retain the EPANET 2.2 and 2.3 license and author files. This private source export contains no dependency wheels, diagnostic library, simulator assets, study traces or participant modules. Distribution rights for separate components require their own review.
