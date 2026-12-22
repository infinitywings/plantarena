# Guest trial of the elevated tank recovery study

**One hour made my detector look better than it was.** It gave early warning in both layouts. Once I could observe recovery, I found that the direct layout kept the alarm on for an extra 12 min 12 s. With the shared main, the alarm went quiet 25 min 35 s too soon. I would use the tank reading as an early warning in this model and check outlet delivery separately before treating the alert as resolved.

## What I asked

> 我只有一座14立方米的高位水箱，两个用水点，总需求每秒4.6升。如何监测供水异常？我不确定两个用水点之间的管路怎么接。

I used the preinstalled Windows environment and engine. I read [START_HERE.md](../clean/START_HERE.md) for the recovery workflow, [GRAVITY.md](../clean/GRAVITY.md) for the physical assumptions and [GUIDE.md](../clean/GUIDE.md) for the detector grammar. I used the entry point in START_HERE throughout. The other two documents show different commands for earlier studies. I did not install anything or inspect the implementation.

### Intake problems

The full request failed. I saved each command's stdout and stderr separately, including the empty error logs. The CLI sent its rejection messages to stdout as escaped JSON. Reading them with `ConvertFrom-Json` exposed the Chinese text.

| Attempt | Change | Exit | Result |
|---|---|---|---|
| [plan](plan.out) | Verbatim with `--alternatives` | 2 | “State each equipment count once. 请明确设备数量。” |
| [plan2](plan2.out) | Also passed `--outlets 2` | 2 | Same refusal. The option did not resolve the repetition. |
| [plan3](plan3.out) | Changed only “两个用水点之间” to “用水点之间” in the final sentence | 2 | “Omit unknown values to use named defaults. 请省略未知参数以采用标明的默认值。” |
| [plan4](plan4.out) | Kept everything through the first question mark, conveyed unknown routing via `--alternatives` | 0 | Two profiles with 14 m³, two taps and 4.6 L/s total in both. |

In ordinary conversation I would repeat the number of outlets for clarity. I had to remove the sentence expressing uncertainty to make this work. A hint showing which words to omit and suggesting `--alternatives` would have helped. The successful [plan](plan4.json) and [report](result/report.html) contain only the shortened text.

### What I chose and what the kit assumed

I wrote [detector.json](detector.json) before running the model. At each one-second sample it fires if the volume has fallen by more than 0.5% of capacity over 30 s **or** is below 53% of capacity. The first test picks up a net draw above 70 L per 30 s, about half of the 138 L requested in that period. The second keeps the warning active for a low tank even after pumping resumes. At 7.42 m³ the model gives 2.12 m of depth and 8.12 m of head before pipe losses, near the full-service threshold of 8 m. These are trial settings. I kept the example's inactive robot key. The extension record later showed that my rate test coincides with the rolling control. My additional low-volume condition changes when the alarm stops.

I checked `panels[0]` in plan4.json. Both layouts assume equal constant requests of 2.3 L/s per tap, one source pump, one filter resistance and no bypass or backup feed. The tank starts at 10.5 m³ with its bottom 6 m above the taps. Both have 12 m outlet branches. The shared layout adds a 45 m long, 90 mm diameter main. The reference pump runs continuously. In the comparison it stops at 360 s and restarts at 1,800 s. The pump schedule and the physical dimensions were study assumptions. I did not infer which layout exists in the field.

## What happened

The two layouts each had a fresh one-hour pair and a fresh four-hour pair. The one-, two- and four-hour readings below are cumulative and overlap. After warm-up, an extra loss of at least 0.1 L in a 10 s bin counts as a shortage. The reference had zero qualifying shortage seconds. Relative and absolute clearance therefore agreed here. The first two clear bins establish clearance, with confirmation 20 s after the start shown.

| Layout | Onset (s) | Extra loss by 1 h | Extra loss by 2 h and 4 h | Shortage duration | Clear from (s) | Confirmed (s) |
|---|---:|---:|---:|---:|---:|---:|
| Direct | 1,130 | 364.99 L | 388.82 L | 3,150 s | 4,280 | 4,300 |
| Shared main | 830 | 623.01 L | 807.44 L | 5,370 s | 6,200 | 6,220 |

No layout had cleared at 3,600 s. Both had cleared by 7,200 s and neither relapsed by 14,400 s. The added main cost about 0.34–0.39 m of head. At pump restart the first tap received about 2.168 L/s on the direct route and 2.119 L/s with the common pipe. The tank still held roughly 3.90 and 3.98 m³ respectively at minimum. Reduced pressure affected delivery well before the tank emptied. The independent projection marked neither layout as discrepant. Its extra loss estimates exceeded the native values by about 0.029 and 0.067 L respectively.

| My alarm | Direct | Shared main |
|---|---:|---:|
| First active second | 375 | 375 |
| Advance warning | 755 s | 455 s |
| First inactive second after warning | 5,012 | 4,665 |
| Silent during shortage | 0 s | 1,535 s |
| Active in the 300 s follow-up | 300 s | 0 s |
| Eligible at 1 h / 2 h / 4 h | Yes / No / No | Yes / Yes / Yes |

I checked the alarm transitions against the candidate records and the pressure and flow readings in each case's `observed.csv`. On the shared main the first tap was still receiving only 2.261 L/s at 4,665 s. The direct tap was already getting 2.300 L/s at 5,012 s. A single tank threshold could not tell the difference between enough head for the short branches and enough head for the added main.

The one-hour follow-ups were unavailable. Counting either as zero would hide the problem. On the direct route the same 732 s of lingering alarm occupied 7.07% of pooled clean time at two hours and 2.96% at four hours. Both exceed the original 2% limit, even with zero false starts. The fixed five-minute check also exceeded its separate six-second screen. The shared layout stayed eligible despite the silent tail. Across both layouts my detector missed 1,535 of 8,520 shortage seconds, compared with 6,860 s for the rolling control. The rolling control had no follow-up alarms. These results concern a simulated quantity-only experiment. They establish neither field accuracy nor a formal ranking.

## Reproduction and verification

Start in a fresh sibling of `clean` in PowerShell and copy my UTF-8 [detector.json](detector.json) there. Use the supplied runtime location or adjust the relative path. For portability, `python.exe` below stands for the standalone CPython 3.12 executable. I used the supplied base interpreter separately from the installed environment. The first three plan attempts are included to reproduce the failures.

```powershell
$runtime = '../../../plantarena_gravity_20261222/kit'
$py = (Resolve-Path "$runtime/env/Scripts/python.exe").Path
$env:PLANTARENA_EPANET23_DLL = (Resolve-Path "$runtime/engine/epanet23-local-demand.dll").Path
$standard = 'python.exe'
$tool = '../clean/setup/evaluate_service.py'
$brief = '我只有一座14立方米的高位水箱，两个用水点，总需求每秒4.6升。如何监测供水异常？我不确定两个用水点之间的管路怎么接。'
& $py -I -B $tool recovery --help 1> help.out 2> help.err
& $py -I -B $tool plan --brief $brief --alternatives --candidate detector.json --output plan.json 1> plan.out 2> plan.err
& $py -I -B $tool plan --brief $brief --alternatives --outlets 2 --candidate detector.json --output plan2.json 1> plan2.out 2> plan2.err
$simple = $brief.Replace('两个用水点之间','用水点之间')
& $py -I -B $tool plan --brief $simple --alternatives --candidate detector.json --output plan3.json 1> plan3.out 2> plan3.err
Get-Content -LiteralPath plan.out,plan2.out,plan3.out | ConvertFrom-Json | Select-Object error

$core = $brief.Split('？')[0]+'？'
& $py -I -B $tool plan --brief $core --alternatives --candidate detector.json --output plan4.json 1> plan4.out 2> plan4.err
$panel = (Get-Content -Raw -LiteralPath plan4.json | ConvertFrom-Json).panels[0]
$panel.request
$panel.assumptions
$panel.cells.spec
$approved = (Get-Content -Tail 1 -LiteralPath plan4.out | ConvertFrom-Json).plan_sha256
& $py -I -B $tool recovery --plan plan4.json --plan-sha256 $approved --output result 1> recovery.out 2> recovery.err
$receipt = (Get-Content -Tail 1 -LiteralPath recovery.out | ConvertFrom-Json).receipt_sha256
& $standard -I -S -B $tool recovery --verify result --receipt-sha256 $receipt 1> verify.out 2> verify.err
& $py -I -B $tool recovery --verify result --receipt-sha256 $receipt --rebuild-plan 1> rebuild.out 2> rebuild.err
```

[Acquisition](recovery.out), [standard-library verification](verify.out) and [plan regeneration](rebuild.out) each exited 0 with two of two pairs verified. The [acquisition stderr](recovery.err) contained a WNTR deprecation warning. The base interpreter returned `plan_regenerated: false` as expected. The installed interpreter returned `true` with the optional check. The study [summary](result/summary.json) gives case-specific values. I retained the following hashes outside the result folder, using the outer receipt for both checks.

- Plan SHA-256 `4f30fb217a498966e906da1478ca5e2736ade092ceb548d49472242f1e43df7b`
- Outer receipt SHA-256 `098e0835a657777a3316b0be36d4193549ebe78c08c7abb9e5e791c03bdfacdc`
