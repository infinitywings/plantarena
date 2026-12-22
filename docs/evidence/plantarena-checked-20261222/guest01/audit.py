"""Independent arithmetic from my own CLI outputs, no PlantArena imports."""
import csv
import json
from decimal import Decimal as D
from pathlib import Path

root = Path(__file__).resolve().parent / "water"
cells = json.loads((root / "results.json").read_text(), parse_float=D)["cells"]
assert len(cells) == 3
for size, key in [(8, "capacity_m3_8"), (12, "base"), (16, "capacity_m3_16")]:
    reported = next(c["service"] for c in cells if c["capacity_m3"] == size)
    for role in ["reference", "case"]:
        folder = root / key / "pair" / role
        with (folder / "boundary.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
        assert [int(r["tick"]) for r in rows] == list(range(3600))
        assert all(D(r["demand_m3_s"]) * 1000 == D("3.77") for r in rows)
        # In a 10-second bin the customer requires 37.7 litres.
        delivered = [1000 * D(r["delivery_m3_s"]) for r in rows]
        short = {t: max(D(0), D("37.7") - sum(delivered[t:t+10]))
                 for t in range(60, 3600, 10)}
        total = sum(short.values())
        error = abs(total - reported[role + "_unmet_L"])
        assert error < D("1e-8"), (size, role, total, error)
        print(f"{size} m3 {role} | unmet {total:.10f} L | absolute error {error:.2e} L")
        if role == "reference":
            assert total == 0
            continue
        active = {t for t, _, score in json.loads((folder / "scores.json").read_text())
                  if t >= 60 and score >= 0.5}
        qualifying = {s for t, shortage in short.items() if shortage > D("0.1")
                      for s in range(t, t + 10)}
        lead, silent = min(qualifying) - min(active), len(qualifying - active)
        print(f"  First alarm {min(active)} s, first qualifying bin {min(qualifying)} s,"
              f" lead {lead} s, silent {silent} of {len(qualifying)} s")
        assert lead == reported["warning"]["lead_s"]
        assert silent == reported["silent_s"]
print("All six arms and three warning intervals agree.")
