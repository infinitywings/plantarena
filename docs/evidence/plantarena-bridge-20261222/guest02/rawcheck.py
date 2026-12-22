"""Recompute ten-second water shortages and alarm coverage from raw CSVs and score logs."""
import csv
import json
from math import fsum
from pathlib import Path

for join in ("downstream", "upstream"):
    for size, key in ((8, "capacity_m3_8"), (12, "base"), (16, "capacity_m3_16")):
        root = Path("water2") / join / key / "pair"
        def deficits(arm):
            with (root / arm / "boundary.csv").open(newline="", encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            assert [int(r["tick"]) for r in rows] == list(range(3600))
            litres = [(float(r["demand_m3_s"]) - float(r["delivery_m3_s"])) * 1000 for r in rows]
            return {t: max(0.0, fsum(litres[t:t+10])) for t in range(60, 3600, 10)}

        baseline, case = deficits("reference"), deficits("case")
        increments = {t: case[t] - baseline[t] for t in case}
        selected = [t for t in case if increments[t] > 0.1]
        alarms = json.loads((root / "case" / "scores.json").read_text(encoding="utf-8"))
        assert [r[0] for r in alarms] == list(range(3600))
        active = {t for t, _, score in alarms if score > 0.5}
        impaired = {s for t in selected for s in range(t, t+10)}
        silent_litres = fsum(increments[t] for t in selected if active.isdisjoint(range(t, t+10)))
        print(join, size, "L ref,case,extra", fsum(baseline.values()), fsum(case.values()), fsum(increments.values()),
              "warning first,last,count", min(active), max(active), len(active),
              "affected first,last,count", min(impaired), max(impaired), len(impaired),
              "active overlap", len(impaired & active), "L in wholly silent bins", silent_litres)
