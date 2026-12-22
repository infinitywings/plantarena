# PlantArena offline exam and scheduled studies · 离线评测与本地试验

Choose **bounded JSON** in section 2 to compare passive monitors on existing studies. Choose **trusted local Python** in sections 3–7 to acquire new water records or replay robot evidence. Both modes preserve local study boundaries and provide no official rank.

Start from a short water-delivery brief or a recorded robot handoff. The water route runs a separately supplied EPANET 2.3 diagnostic. The recorded robot route reuses native evidence. This kit is for local development. It provides no field validation, chemical-quality model, isolated submissions, or official ranking.

可用中英文描述一个供水需求，再核对生成的容量、用水量和备用水源连接位置。机器人场景需要另行提供原始录像对应的完整仿真记录，单独的视频或截图不足以复算。所有结果仅用于本地研究。

## 1. Set up offline · 离线准备

Verify the ZIP digest against a release receipt obtained independently. Extract it to an empty folder, open PowerShell there and leave the contents unchanged. The study output parent must be writable for the temporary controller and detector scratch directory. The application probes it, creates a short-lived sibling named `.study-scratch-*`, and removes that working directory after evaluation. Set TEMP and TMP to local writable directories for the surrounding tools as well. Keep every detector, input file, recording, virtual environment and result outside that folder. Use fresh output names for every run.

Requirements are Windows x64, stock CPython 3.12 x64, uv, and the 24 external wheels from the original checked kit listed in wheels-win-py312.json. Trusted local evaluation with a Python detector also requires Node.js 22 or later. Offline exam commands work without Node. Planning and verifying existing results use neither Node nor the water library. Supply local paths in place of the examples below.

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

## 2. Compare bounded JSON monitors · 用同一份证据比较两条规则

Use **exam** for a fixed offline comparison. With original evidence available, the three comparison commands are **freeze**, **run** and **verify**. They do not start a solver, Node, ROS2, an external model or any participant Python. Use the prepared Python environment from section 1. Skip the engine setup. Keep the unmodified study, including native files, available at each step.

用现成数据比较时，先核对原始证据和来源摘要，再冻结参评规则与样本，运行后独立复算。每一组的参考轨迹与工况轨迹都来自既有仿真，不产生新物理试验。只有下文的可信本地模式才运行用户提供的 Python。

| Original source · 来源 | Directory for --fixed or --diagnostic | SHA-256 at freeze |
|---|---|---|
| Fresh bridge 1.1 acquisition | Receipt directory containing plan.json and receipt.json | Original receipt_sha256 |
| Fresh acquisition wrapped by a scheduled study | Inner study directory such as ..\water\study | Original study_receipt_sha256 from the outer report |

The existing study must have threshold 0.5 and at least one verified fixed pair across the selected sources. Use original fresh water evidence or fresh Isaac Sim + ROS2 evidence. A portable replay, a scheduled outer directory, a video and an outer scheduled receipt cannot serve as exam inputs. Keep the original receipt pins from a trusted channel. Computing a replacement pin after copying or editing is unsafe.

**如果手里没有原始证据**，先按第 3、4 节做一次新的供水试验，再回到这里。使用该试验的内层目录和内层摘要。归档机器人回放不可作为新的采集数据。以下命令在解压目录中执行，对原始数据只读。每次新建一个工作目录，保留之前的示例和失败记录。

~~~powershell
$fixed = 'C:\Path\To\FreshBridgeStudy'
$fixedPin = 'REPLACE_WITH_ORIGINAL_BRIDGE_RECEIPT_SHA256'
# After the scheduled water example below, use these two lines instead.
# $fixed = '..\water\study'
# $fixedPin = $study.study_receipt_sha256
$work = (New-Item -ItemType Directory -Path ..\comparison01 -ErrorAction Stop).FullName
$trend = Join-Path $work 'trend.json'
$level = Join-Path $work 'level.json'
& $py -I -B plantarena.py exam example rolling --output $trend
if ($LASTEXITCODE) { throw 'Cannot create rolling rule' }
& $py -I -B plantarena.py exam example inventory --output $level
if ($LASTEXITCODE) { throw 'Cannot create inventory rule' }
Get-Content $trend, $level
~~~

The two optional example commands only write starter JSON. If you supply your own files, set the paths above and skip those commands. The rolling rule looks for a 30-second drop greater than 0.5% of water capacity or 10 consecutive occupied robot samples. The inventory rule uses less than 57.5% of capacity or 20 occupied samples. They are examples without calibration. Freeze **before** inspecting outcomes.

~~~powershell
$planFile = Join-Path $work 'exam-plan.json'
$dest = Join-Path $work 'results'
$f = & $py -I -B plantarena.py exam freeze --fixed $fixed $fixedPin --monitor trend $trend --monitor level $level --output $planFile | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Check the input study, receipt digest and rules' }
$f | Select-Object status, plan_sha256, submissions, budgets
Get-Content $planFile -Raw | ConvertFrom-Json | Select-Object policy, fixed
~~~

Review the sources, unavailable pairs, monitor definitions and budget. Save the printed plan digest separately. Run with the **same directories in the same order**. Only freeze takes the SHA-256 after each source path. Keep the independent exam receipt digest printed by run.

~~~powershell
$r = & $py -I -B plantarena.py exam run --fixed $fixed --plan $planFile --plan-sha256 $f.plan_sha256 --output $dest | ConvertFrom-Json
if ($LASTEXITCODE -notin 0,5) { throw 'Retain the failed run and examine its status' }
$r | Select-Object status, receipt_sha256, all_monitors_complete
$v = & $py -I -B plantarena.py exam verify $dest --fixed $fixed --plan-sha256 $f.plan_sha256 --receipt-sha256 $r.receipt_sha256 | ConvertFrom-Json
if ($LASTEXITCODE -notin 0,5) { throw 'Evidence verification failed' }
$v.tracks.fixed | Select-Object comparable, planned_input_complete, budget
$v.tracks.fixed.participants | ConvertTo-Json -Depth 8
~~~

Verify checks the input studies and the saved record, re-evaluates rule decisions independently and recomputes primary alarm metrics. Compare each participant's by_domain counts of planned, verified, affected, eligible and timely_and_eligible pairs. Inspect false_starts, occupied_clean_s and water silent_s. Inspect each pair under results\fixed\<name>\result.json. A zero-effect pair contributes to no_effect_or_neutral. Missing or withheld inputs stay visible even when comparable is true on the verified subset. A robot's supplemental calendar always uses 4500, 4347 and 60 ticks, independent of a scheduled wrapper's custom calendar.

先看 planned_input_complete，再看共同可用样本上的 comparable。记录通过复核不代表检测器合格。分场景核对分母、无效应、误报与告警覆盖，不跨域合并分数。保留退出码 5 的不完整结果。不要据此发布排名或推断总体性能。

### Rule limits · 规则边界

Submit 2–16 distinct UTF-8 JSON monitors up to 8,192 bytes each. Use a unique lowercase ID matching [a-z][a-z0-9_]{0,27} and avoid reserved device names. Both channels are required in each document. Only one channel is released per arm. An example file follows.

~~~json
{
  "version": "plantarena.passive_rules.v1",
  "rules": {
    "stored_volume": {"op": "below_fraction", "fraction": 0.575},
    "inspection_fixture_occupancy": {"op": "occupied_for", "samples": 20}
  }
}
~~~

Each rule gets one reading per second and fresh history per arm. Water permits below_fraction and drop_fraction with a fraction in [0,1]. The latter takes an integer lag of 1–120 samples. The fixture permits occupied_for with an integer samples count of 1–120. Either channel accepts constant with integer value 0 or 1 and any or all with 2–4 child expressions in args. The maximum is 15 nodes and four levels per channel. A true rule scores 1.0, otherwise 0.0. Warmup updates history. The fixed alarm threshold is 0.5. No executable code, user callbacks, actions or model calls are accepted by the exam.

规则每秒只能读一个公开信号，每条轨迹重新初始化。每人按同一顺序处理相同输入，执行前扣除该对的预算。主机记录每条赛道每位参与者 300 秒的时间上限，失败后保留证据且不补测。记录不提供硬件级计时证明或隐藏测试集保障。

### Optional disjoint diagnostic · 可选的独立诊断

Use a **second** original source with a different configuration and no shared raw or released arms. For the example below choose a disjoint water standby study. The coverage policy admits only that case type. It can select at most three pairs within six episodes and 21,600 one-second observations. Selection is frozen for all monitors. Keep this track separate from the fixed comparison.

~~~powershell
$diag = 'C:\Path\To\SecondFreshBridgeStudy'
$diagPin = 'REPLACE_WITH_SECOND_ORIGINAL_BRIDGE_RECEIPT_SHA256'
$policy = Join-Path $work 'coverage.json'
& $py -I -B plantarena.py exam example coverage --output $policy
if ($LASTEXITCODE) { throw 'Check the policy output path' }
$plan2 = Join-Path $work 'diagnostic-plan.json'
$dest2 = Join-Path $work 'diagnostic-results'
$f2 = & $py -I -B plantarena.py exam freeze --fixed $fixed $fixedPin --diagnostic $diag $diagPin --policy $policy --monitor trend $trend --monitor level $level --output $plan2 | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Check disjointness, policy grants and both receipt pins' }
$r2 = & $py -I -B plantarena.py exam run --fixed $fixed --diagnostic $diag --plan $plan2 --plan-sha256 $f2.plan_sha256 --output $dest2 | ConvertFrom-Json
if ($LASTEXITCODE -notin 0,5) { throw 'Examine diagnostic failure' }
& $py -I -B plantarena.py exam verify $dest2 --fixed $fixed --diagnostic $diag --plan-sha256 $f2.plan_sha256 --receipt-sha256 $r2.receipt_sha256
~~~

可选诊断必须使用另一组独立的完整数据。若第二份证据来自 scheduled，仍只传内层 study 和该次的 study_receipt_sha256。审阅计划内的 selectors、授权和花费，分开解释 fixed 和 diagnostic_1。两个计划重复利用的固定样本只能计一次。

## 3. Plan a study · 先审阅计划

The following brief specifies one customer, a pump, a filter and a storage tank. Compare the two possible reserve connections. In the downstream arrangement the reserve joins after the filter. In the upstream arrangement it joins before the filter and shares its resistance.

~~~powershell
$brief = 'Monitor water delivery through a pump, a filter and a 9.625 m3 tank. Customer demand is 3.91137 litres per second.'
$plan = & $py -I -B plantarena.py plan --brief $brief --reserve-join both --threshold 0.5 --output ..\plan.json | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Resolve the planning response before evaluation' }
$plan | Select-Object domain, joins, scheduled, origin, plan_sha256
$planPin = $plan.plan_sha256
~~~

Review the original text in `study.conversion.original`, any unit change in `study.conversion.rewrites`, origins and assumptions in `study.parent.intake`, and the selected profiles and hydraulic graphs in `study.executable`. Only those selected branches run. The English example schedules two pairs. Keep the plan digest in a trusted place.

Customer demand must be constant and exactly representable within 2–6 L/s. Storage capacities range from 8 to 16 m³. With no reserve placement given, the default is downstream. Use `--reserve-join upstream`, `--reserve-join downstream` or `--reserve-join both` to make the choice explicit. A direct statement such as “The reserve joins before the filter” binds one placement. A conflicting choice requires clarification.

**中文示例** 默认容量为 12 m³。此处明确容量未知，用 `--alternatives` 比较 8、12、16 m³ 和两种备用水源接法，共六组成对试验。先核对每秒 4.137 升是否正确换算成 0.004137 m³/s。若希望只比较一种接法，添加 `--reserve-join downstream` 或 `--reserve-join upstream`。

~~~powershell
$zh = '我想监测供水系统的水量是否异常。有一个水泵和储水罐。用户需求为每秒 4.137 升。水箱容积未知。'
Set-Content -LiteralPath ..\request.txt -Value $zh -Encoding utf8 -NoNewline
& $py -I -B plantarena.py plan --brief-file ..\request.txt --alternatives --output ..\plan-zh.json
~~~

With both demand and capacity unspecified, `--alternatives` changes one parameter at a time around the defaults of 4 L/s and 12 m³. That yields five completions per placement. The plan is a sensitivity study within one storage family. It is not a factorial study or a probability distribution. Chemical and microbial quality questions require a different model.

## 4. Attach a detector and evaluate · 接入检测器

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

## 5. Verify and interpret · 复算和解释

Store the **outer** receipt digest immediately. For a transferred run, use the original digest from a trusted separate channel. Keep the original input files, source kit and native records.

~~~powershell
& $py -I -B plantarena.py verify ..\water --receipt-sha256 $pin
$study.structural_contrasts
$study.parameter_contrasts
$study.sensitivity_scope
~~~

Water diagnostics stop scoring a pair when either arm fails the numerical or physical gate. The pressure-demand thresholds are 0.00028317 L/s for the direct signal (with 10⁻¹² L/s numerical slack) and 0.001 L/s for its binary projection. Reverse flow above 10⁻⁸ m³/s on a protected branch can also withhold the pair. Check the arm-specific reasons. The 2% maximum clean alarm occupancy and one false start per clean hour apply to pooled development eligibility. No consequential event yields `NO_EVENTS`. A valid local run confers no admission for ranking.

1. Check `verified`, `scheduled` and `completed`. Missing or withheld outcomes are unavailable. Keep their failures in the denominator.
2. Read the arm checks in each water cell's `numerical` field. Two one-hour episodes have 7,200 decisions including warmup and 7,080 scored opportunities. The scheduled standby is [360, 1800) s. The first 60 seconds are excluded from scoring.
3. Compare `physical.reference`, `candidate` and `excess` in m³. The service view gives litres and seconds. The initial warning can be early yet leave many affected seconds silent. Check `active_s`, `qualifying_s`, `wholly_silent_excess_L` and `recovery_state` under `service`. An undefined recovery does not imply a zero recovery time.
4. Look at `eligible` and `reasons` separately. Alarm occupancy, false starts or no qualifying event can exclude a verified result. `comparison_available` checks recorded consistency, including scores on identical public prefixes. It supplies no proof of isolation or fairness beyond the checks performed.
5. `structural_contrasts` compare upstream minus downstream for matching completions. `parameter_contrasts` report changes within each selected layout. Check `sensitivity_scope` before using the additional `sensitivity` report, which covers downstream water or a handoff only. A single completion provides no evidence about variation across alternatives.
6. In version 1.1, `inactive_case_decision_change` flags different decisions when neither reserve delivered any water. Check the raw stock difference and the detector's distance to its threshold before attributing these changes to the pipe layout.

The Chinese 4.137 L/s example explores a known numerical limit. The 8 m³ upstream standby can record a one-second reverse flow. Both checks withhold the entire pair, keep its hydraulic evidence and report exit 5. In that case use the returned receipt to verify the partial study. No comparison or detector score is available for that pair.

验证时要使用最外层 `receipt.json` 的原始摘要。先区分记录完整、结果可比较和检测器具备评分资格三件事。检查参考组是否已存在缺水，再看新增缺水量、报警覆盖时长、恢复状态和误报。对比上游和下游时只比较相同的参数补全，并注意差值的方向。

## 6. Declare a fixed delivery calendar · 固定生产日程

Keep the original robot workload, intervention and per-package service rule intact. The extra calendar measures delivery against a common schedule anchored at simulation time zero. The example uses three packages, a hold on package 2 for 15 seconds and seed 207. Planning works without a recording.

~~~powershell
$robot = 'Monitor robot handoff of 3 packages. First due at 75 seconds. One package every 72.45 seconds.'
$robotPlan = & $py -I -B plantarena.py plan --brief $robot --service handoff --delay-generation 2 --hold-s 15 --seed 207 --propagation-tolerance-s 1 --output ..\robot-plan.json | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Check robot service and exact seconds' }
$robotPlan.calendar.fixed_due_ticks
$robotPlanPin = $robotPlan.plan_sha256
~~~

The English brief and the Chinese example below yield delivery ticks **4500, 8847 and 13194**, or 75, 147.45 and 219.9 seconds. The default first due time is 75 s. The default cadence is 72.45 s, the median of 15 adjacent reference spacings at seed 200. The one-second propagation tolerance is a diagnostic assumption.

~~~powershell
$briefZh = '机器人上下料交接，3个包裹。首件交付期限为75秒。之后每72.45秒交付一件。'
Set-Content -LiteralPath ..\robot-zh.txt -Value $briefZh -Encoding utf8 -NoNewline
& $py -I -B plantarena.py plan --brief-file ..\robot-zh.txt --service handoff --delay-generation 2 --hold-s 15 --seed 207 --output ..\robot-zh.json
~~~

Review the top-level `request`, `calendar_text`, `calendar`, and the nested bridge 1.1 `study`. Numeric clauses include their original text and offsets. `calendar_text.spacing` records any separator inserted after a comma before a package count. The workload and its 75-second per-birth deadline are independent of the fixed calendar.

Use `--first-due-s`, `--cadence-s` and `--propagation-tolerance-s` instead of calendar sentences, or supply equivalent values. A contradictory option requires clarification. Each value must be positive, represent a whole number of 60 Hz ticks and fit the observed horizon. The last deadline must strictly precede the end. For example, 72.45 s gives 4347 ticks. The value 72.451 s cannot be represented exactly and is refused. The public detector remains at 1 Hz.

可在需求里写明首件期限和后续交付节拍，也可以在规划命令中指定秒数。日程以仿真起点为零点，按 60 Hz 记录。每件从生成到交付的原有 75 秒服务预算仍用于原评分。固定日程用于研究延迟如何积累，不改变机器人运动、取件等待或检测器时钟。若末件期限超出观测区间，重新审阅计划后再运行。

## 7. Replay and verify · 回放与复算

Use a complete original pair with both arms, native evidence and an independently supplied manifest digest. Use exactly the workload and seed in that recording. The example uses the dual-domain `monitor.py` generated in section 4. The portable kit does not launch Isaac Sim or ROS2.

~~~powershell
$pair = 'C:\Path\To\RecordedPair'
$recordPin = 'REPLACE_WITH_THE_ORIGINAL_MANIFEST_SHA256'
$robotResult = & $py -I -B plantarena.py evaluate --plan ..\robot-plan.json --plan-sha256 $robotPlanPin --recorded-pair $pair --recorded-sha256 $recordPin --detector ..\monitor.py --output ..\handoff | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Inspect the recorded workload or retained errors' }
& $py -I -B plantarena.py verify ..\handoff --receipt-sha256 $robotResult.receipt_sha256
$robotResult.calendar.jobs
$robotResult.calendar.extra_package_seconds
~~~

Compare `primary_new_misses` with `fixed_new_misses`. A delivery is late only if it occurs strictly after its deadline. Later generations appear in `propagated_generations` only when their export shift exceeds the stated tolerance. The shift does not prove a unique cause. Inspect the birth shift separately from the elapsed-service shift. The deficit area in package-seconds measures how many packages are outstanding and for how long. The raw checked ledger is stored in `calendar-ledger.json`. Reusing a recording adds no physical observation.

**Which hash should I use?** Keep the outer `receipt_sha256` for verification. The ledger also has two useful digests.

| Field | Input to SHA-256 | Use |
|---|---|---|
| Entry for `calendar-ledger.json` in the outer `receipt.json` | Exact file bytes, including line endings and indentation | Check a copied file with Get-FileHash |
| `calendar.native_ledger_sha256` in the report | Parsed JSON serialized as UTF-8 with sorted keys, no added spaces and Unicode preserved | Check whether two ledgers contain identical values |

The two digests usually differ. The following optional check verifies both against the same ledger without loading the detector.

~~~powershell
& $py -I -B -c "from pathlib import Path; import json, hashlib; p=Path('../handoff'); f=p/'calendar-ledger.json'; h=lambda x:hashlib.sha256(x).hexdigest(); data=f.read_bytes(); canon=json.dumps(json.loads(data),sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode(); print('File matches',h(data)==json.loads((p/'receipt.json').read_bytes())[f.name]); print('Values match',h(canon)==json.loads((p/'results.json').read_bytes())['calendar']['native_ledger_sha256'])"
~~~

复核使用最外层的 `receipt_sha256`。核对文件字节时读取 `receipt.json` 内的文件摘要。报告中的 `native_ledger_sha256` 对规范化后的 JSON 内容计算摘要，忽略缩进和换行。两者通常不同。

**Retrospective diagnosis** accepts a verified bridge 1.1 handoff directory and that directory's own receipt hash. It computes a calendar offline without rerunning either physics or detector code. For the example above the nested `study` directory is itself such a bridge study. Use the inner hash for `diagnose` or an eligible `exam` input. Ordinary `verify` still requires the outer hash.

~~~powershell
& $py -I -B plantarena.py diagnose ..\handoff\study --receipt-sha256 $robotResult.study_receipt_sha256 --first-due-s 75 --cadence-s 72.45 --propagation-tolerance-s 1
~~~

Keep retrospective and predeclared analyses separate. Record all explored schedules. Never select a detector or deadline based on the most favorable calendar from the test set.

复核计划运行时使用最外层 `receipt_sha256`。单独的 `diagnose` 读取 bridge 1.1 的结果和对应摘要，例如上例中内层 `study` 和 `study_receipt_sha256`。历史诊断不增加新实验。对照首件超期、后续工件延迟、累计缺口和末次交付时间，保留所有试过的日程，避免按结果选择期限。

Exit 0 means the command completed. Exit 2 signals invalid input or evidence, 3 requests clarification, 4 indicates unsupported scope and 5 indicates an incomplete or withheld run. A successful verification can reproduce an ineligible detector.

## Distribution and limits

`sources.json` records local source integrity. It cannot by itself authenticate the ZIP. The inherited notices cover the 24 locked dependencies and retain the EPANET 2.2 and 2.3 license and author files. This private source export contains no dependency wheels, diagnostic library, simulator assets, study traces or participant modules. Distribution rights for separate components require their own review.
