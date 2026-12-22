# Three robot handoffs, seed 207

I used START_HERE.md and the prepared environment. I declared 75, 150 and 225 s from simulation start, a 1 s propagation tolerance from the guide and the supplied 15 s pickup hold on package 2. One archived pair completed. Verification with the outer receipt reproduced the evaluation, including 618 decisions. This replay adds no new physical trial.

| Package | Due (s) | Reference export (s) | Case export (s) | Fixed schedule |
| --- | ---: | ---: | ---: | --- |
| 1 | 75 | 71.833 | 70.583 | On time |
| 2 | 150 | 144.217 | 157.967 | 7.967 s late |
| 3 | 225 | 216.517 | 230.267 | 5.267 s late |

Only package 2 missed the 75 s budget from its own birth. The hold added 15 s to its service, partly offset by a 1.25 s earlier birth. Only package 3 showed propagation. Its birth shifted 829 ticks later and service took 4 fewer ticks, leaving an export shift of 825 ticks (13.75 s). This diagnostic cannot establish a unique cause.

I recalculated lateness from the ledger's export ticks against 4,500 ticks per package. Reference lateness contributed zero. The case added (9,478 − 9,000 + 13,816 − 13,500) / 60 = 13.233 package-seconds. See `check-01.txt`.

Before replay I chose ten consecutive occupied 1 Hz samples as a simple warning for a prolonged pickup. I kept the default score threshold of 0.5. The detector made one timely hit and was **ineligible**. Across both arms, five false starts in 581 clean seconds gave 30.98 per clean hour (limit 1), and 15 alarm seconds occupied 2.58% of clean time (limit 2%).

All commands succeeded on the first attempt. The guide helped distinguish inner and outer receipts. One confusing detail was that `calendar.native_ledger_sha256` differs from the file hash for `calendar-ledger.json`. The outer receipt matches the actual file. I used that receipt for file checks. See `SHA256SUMS.txt` for local digests.

Supplied recording manifest SHA-256 `591cf457d29587ffcf01a6437a78dd542f58bde2d78b2a521a6bc2a15c6a12de`.
