# Guest 01 | Offline comparison

I froze one plan before viewing outcomes. My `sustained` rule keeps the supplied rolling water test (a drop over 0.5% of capacity in 30 s) and also alarms below 58% of capacity to catch sustained low storage. It waits for 18 consecutive occupied robot samples instead of 10 to ignore short holds. Both settings were exploratory.

| Track and domain | Monitor | False starts | Alarm seconds / clean seconds | Silent / shortage seconds | Warning lead | Timely and eligible / affected |
|---|---|---:|---:|---:|---:|---:|
| Fixed water | rolling | 0 | 0/9,290 | 2,177/3,330 | 754 s | 2/2 |
| Fixed water | sustained | 0 | 1,552/9,290 | 0/3,330 | 754 s | 0/2 |
| Fixed robot | rolling | 5 | 15/581 | n/a | 31 s | 0/1 |
| Fixed robot | sustained | 0 | 0/581 | n/a | 23 s | 1/1 |
| Diagnostic water | rolling | 0 | 0/9,430 | 2,209/3,370 | 665 s | 2/2 |
| Diagnostic water | sustained | 0 | 1,375/9,430 | 0/3,370 | 665 s | 0/2 |

All planned pairs were verified, affected and timely for both monitors. Eligibility alone changed. On fixed water both alarms began at 376 s, well before shortage at 1,130 s. Rolling went quiet during about 65% of shortage time, including 193.55 L of wholly silent excess. Sustained stayed active through the shortage and for 792 s downstream and 760 s upstream after recovery. Those long tails exceeded the 2% clean occupancy limit without creating false starts. The separate diagnostic showed the same tradeoff. On robot handoff the longer wait delayed the useful alarm from 125 to 133 s before a miss at 156 s. It removed both rolling violations, false starts and excessive occupancy.

Both tracks had complete inputs and identical order across monitors. Each monitor used 6 fixed episodes, 15,020 ticks and 14,778 scored decisions. The separate coverage selector exhausted its two available pairs, using 4 of 6 episodes and 14,400 of 21,600 ticks, with 14,160 scored decisions. Each monitor used zero model calls and under 0.3 s of reported host time per track against a 300 s limit. No physical runs or official ranking.

## Reproduction

All eight CLI calls passed on the first attempt, including one freeze, one run and an independent pinned verify. See `status.log` for source pins and commands. I also checked the plan, receipt and all 50 receipt entries with Get-FileHash, then recounted alarm starts and water coverage from the saved scores. See `readback01.txt`.

| File | SHA-256 of file bytes |
|---|---|
| plan01.json | `d21c5e752de0e770baa82f84427538179a975d0dd6b9b6fdc66d259cd2050bb5` |
| results01/receipt.json | `e5b3172aa92a953c8266fa1d83cf7d02b2c1d29423b3381d31251c77e99c0e7c` |
| rolling.json | `9113c59be748f5179754eabcd7189e3c51d101d18fc1ca7f90b250380322aa58` |
| sustained.json | `ffa8dc6f364c9efb1eb915ca74e9abdd19f274944a3c03912b0177283742b016` |
| coverage.json | `a471aadadc19e7d0d76c8da1ba0d77b4f8ac29bb25a94922327c8841ea1ad552` |

**Friction.** CLI help shows each flag once. A two-source example would clarify that repeating `--fixed` works at all three stages. The guide could distinguish the scheduled event from the first shortage. Here `active_at_event_start` was false while the score was 1 at first shortage.
