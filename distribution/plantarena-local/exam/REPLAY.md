# Reproduce the water comparison from Git

A short water-supply example tests two passive monitors against the same recordings. Four pairs cover both possible reserve connections. Two fixed pairs use the 11.5 m³ tank. Two separate diagnostic pairs use the 10 m³ tank. A fresh directory receives the planner output, scores, independently reconstructed decisions and a standalone HTML report.

## From the repository root

Use Windows x64 and CPython 3.12 with pip. The replay needs no simulator, uv, graphics card, Node, project environment or prior outputs. Select one command. Use the first to let pip download six hash-pinned wheels from PyPI into a local working directory. Use the second with an existing wheel directory to stay offline. Use the third to check the sources and the original water inputs using only Python's standard library, without scoring.

~~~powershell
py -3.12 -I -B distribution/plantarena-local/exam/replay_water.py --download
py -3.12 -I -B distribution/plantarena-local/exam/replay_water.py --wheels ..\wheels
py -3.12 -I -B distribution/plantarena-local/exam/replay_water.py --inputs-only
~~~

By default the output is a timestamped directory in the working folder. Add `--output ..\trial1` to pick a new short path. Preserve failed directories. The [dependency pins](replay-py312.txt) are a subset of the original Windows wheel list. The offline path was exercised with all six files present. The network path was not tested.

Open **report.html**. Keep **replay.json** with the result. The default requires the exact original plan, then checks all 38 non-cost file hashes against a separately pinned historical receipt. It also checks that all four cost records exist. Time spent on the host can vary, so the final receipt and HTML hashes can differ across repetitions.

## Try a different monitor

Copy the default output's `candidate.json` to a separate location and edit a copy. Supply only a bounded JSON rule. Retain both channel declarations. To reproduce the included lower threshold, run the following from the checkout root using the same dependency folder.

~~~powershell
py -3.12 -I -B distribution/plantarena-local/exam/replay_water.py --wheels ..\wheels --candidate docs/evidence/plantarena-replay-20261222/alternative.json --output ..\lower-threshold
~~~

A changed rule creates a new plan. Its results must pass independent verification. The default comparison count then reads null. Compare the seconds of clean alarm occupancy, seconds of affected service without an alarm, and timely warnings together. See [rule syntax](START_HERE.md) and the [recorded comparison](../../../docs/research/CHECKOUT_REPLAY_20261222_EN.md).

## What this demonstrates

The [water inputs](../../../docs/evidence/plantarena-replay-20261222/water-pairs.zip) contain 110 data files. They include original hydraulic inputs, output records, historical decisions and study receipts. Embedded fields such as `fresh_this_invocation`, `admissible_for_scoring` and `rank_score` belong to the historical acquisitions. The present replay records zero new physical runs, no formal admission and no official ranking. Monitors receive only the permitted projections of each arm. Both examples use known inputs. Use the full kit and its separate simulator requirements for fresh profile generation.

## 中文快速说明

在仓库根目录运行上面三条命令中的一条。第一条允许下载六个固定版本的依赖，第二条从本地依赖目录离线复算，第三条只核对数据和源码。前两条会打印报告路径。默认评测要求 38 项非耗时结果与原记录完全一致。更改检测规则会产生单独的计划。水力数据来自已保存的仿真，本次执行不新增物理试验，也不作正式排名。
