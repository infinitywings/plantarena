"""ms per frame in fixed simulated windows from the motion-client trace (reported, not judged)."""
import json, sys
from pathlib import Path
series = Path(sys.argv[1]); step = float(sys.argv[2]) if len(sys.argv) > 2 else 250.
DT = 1 / 120
rows = []
with open(series / 'attempt_1_motion_client_trace.jsonl', encoding='utf-8') as f:
    for line in f:
        r = json.loads(line)
        if 'frame' in r and 'wall_s' in r and r['frame'] is not None:
            rows.append((r['frame'], r['wall_s']))
out = []
a = 0.
while True:
    sel = [r for r in rows if a / DT <= r[0] <= (a + step) / DT]
    if len(sel) < 2: break
    out.append({'sim_s': [a, round(sel[-1][0] * DT, 2)], 'ms_per_frame': round((sel[-1][1] - sel[0][1]) * 1e3 / (sel[-1][0] - sel[0][0]), 2)})
    a += step
print(json.dumps({'series': series.name, 'window_s': step, 'windows': out}, indent=1))
