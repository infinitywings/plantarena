# Guest 01 | Water delivery blind pilot

I used the preinstalled Windows kit, its START_HERE guide and the CLI. Doctor found the water prerequisites. The supplied DLL matched the guide. All five CLI calls and my independent audit exited 0 on their first attempt. See attempts.txt and numbered output files.

- The customer did not know storage capacity. I kept brief.txt unchanged and used --alternatives. The plan recognized delivery and 3.77 L/s. It assumed 12 m³ with 8 and 16 m³ bounds, 75% initial fill and a guarded inlet. These are model assumptions.
- The guide did not spell out the detector callbacks. I generated template.py with example to learn the interface. My drawdown.py alarms after 12 consecutive one-second drops each exceeding 0.008% of capacity. It clears on the first smaller or equal drop.
- I pinned the reviewed plan before evaluation and saved the receipt digest separately before verification. The documented WNTR warning stayed on stderr. I used JSON on stdout. The receipt verified, all three pairs completed and were eligible, and comparison was available. No formal rank was issued.

| Assumed tank | Standby unmet | Warning lead | Silent during qualifying shortage |
|---|---:|---:|---:|
| 8 m³ | 182.663 L | 588 s | 669 of 1,510 s |
| 12 m³ | 108.866 L | 858 s | 819 of 1,390 s |
| 16 m³ | 39.817 L | 1,128 s | 629 of 930 s |

No reference alarm or unmet delivery occurred. Each standby alarm began at 372 s and cleared at 1,801 s, before service recovered. An early warning alone would give a misleading all-clear. This exercise only covers the local model.

I ran audit.py against saved CSV and score files. Starting at 60 s, I subtracted each ten-second delivery total from 37.7 L and summed positive deficits. All six totals agreed within 5 × 10⁻¹³ L. I counted bins above 0.1 L and checked alarm timing and silence against the scores. See 06-audit.log, inputs.sha256 and receipt.sha256.
