"""Offline: per window, time json.dumps of a sampled row (parsed back to Python objects) plus gzip level-1 compression,
as the driver does (gzip.open(..., 'wt', compresslevel=1).write(json.dumps(row)+'\\n')). ms per frame = per-row cost
times rows per frame (capper 2, handling/outbound/q502 1, trace 1/12)."""
import gzip, io, json, sys, time
from pathlib import Path
S = Path(sys.argv[1])
PER_FRAME = {'capper_physics_witnesses': 2, 'handling_physics_witnesses': 1, 'outbound_physics_witnesses': 1,
             'q502_physics_witnesses': 1, 'trace': 1 / 12}
REPS = 60
out = {}
for name, k in PER_FRAME.items():
    rows = {}
    for line in open(S / f'sizes_{name}.rows.jsonl', encoding='utf-8'):
        r = json.loads(line); rows.setdefault(r['w'], []).append(json.loads(r['row']))
    res = []
    for w in sorted(rows):
        objs = rows[w]
        buf = io.BytesIO(); g = gzip.GzipFile(fileobj=buf, mode='wb', compresslevel=1)
        tw = io.TextIOWrapper(g, encoding='utf-8')
        t0 = time.perf_counter(); nb = 0
        for _ in range(REPS):
            for o in objs:
                s = json.dumps(o); nb += len(s)
        t1 = time.perf_counter()
        for _ in range(REPS):
            for o in objs:
                tw.write(json.dumps(o) + '\n')
        tw.flush()
        t2 = time.perf_counter()
        n = REPS * len(objs)
        dumps_ms = (t1 - t0) * 1e3 / n; total_ms = (t2 - t1) * 1e3 / n
        res.append({'sim_s': w * 250, 'row_kb': round(nb / n / 1024, 1), 'dumps_ms_per_row': round(dumps_ms, 3),
                    'dumps_gzip_ms_per_row': round(total_ms, 3), 'ms_per_frame': round(total_ms * k, 3)})
    out[name] = res
tot = {}
for name, res in out.items():
    for r in res:
        tot[r['sim_s']] = tot.get(r['sim_s'], 0) + r['ms_per_frame']
out['total_ms_per_frame'] = [[w, round(v, 2)] for w, v in sorted(tot.items())]
(S / 'time_rows.json').write_text(json.dumps(out, indent=1), encoding='utf-8')
for name in PER_FRAME:
    print(name, [(r['sim_s'], r['row_kb'], r['ms_per_frame']) for r in out[name]])
print('total', out['total_ms_per_frame'])
