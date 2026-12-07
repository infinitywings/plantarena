import gzip, json, sys, statistics
from pathlib import Path
A = Path(sys.argv[1]); out = Path(sys.argv[2])
W = 250.0; DT = 1 / 120
res = {}
# dry PLC exchange per block per window
win = {}
with gzip.open(A / 'dry_plc_trace.jsonl.gz', 'rt', encoding='utf-8') as f:
    for line in f:
        r = json.loads(line)
        w = int(r['frame'] * DT // W)
        win.setdefault(w, {}).setdefault(r['block'], []).append(r['exchange_ms'])
res['dry_exchange_ms'] = [{'sim_s': w * W, **{b: [len(v), round(statistics.mean(v), 2), round(statistics.median(v), 2)] for b, v in sorted(d.items())}}
                          for w, d in sorted(win.items())]
# motion client: wall per frame by window (events with frame)
rows = []
with open(A.parent / 'attempt_1_motion_client_trace.jsonl', encoding='utf-8') as f:
    for line in f:
        r = json.loads(line)
        if r.get('frame') is not None and 'wall_s' in r:
            rows.append((r['frame'], r['wall_s'], r.get('event')))
ev = {}
for fr, ws, e in rows:
    ev.setdefault(int(fr * DT // W), {}).setdefault(e, 0)
    ev[int(fr * DT // W)][e] += 1
res['motion_client_events'] = [{'sim_s': w * W, **d} for w, d in sorted(ev.items())]
# wet transactions: count and payload size per window (by response time)
wet = {}
with open(A / 'wet_transactions.jsonl', encoding='utf-8') as f:
    for line in f:
        r = json.loads(line)
        t = (r.get('response') or {}).get('result', {}) or {}
        tm = t.get('time') if isinstance(t, dict) else None
        if tm is None:
            continue
        w = int(tm // W)
        d = wet.setdefault(w, [0, 0, set()])
        d[0] += 1; d[1] += len(line); d[2].add(r['request'].get('operation'))
res['wet'] = [{'sim_s': w * W, 'n': d[0], 'mean_bytes': round(d[1] / d[0]), 'ops': sorted(d[2])} for w, d in sorted(wet.items())]
# event lists over time (cumulative counts by tick window) for the big in-memory logs
def ticks(obj, key='tick'):
    if isinstance(obj, list):
        for e in obj:
            if isinstance(e, dict) and key in e:
                yield e[key]
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from ticks(v, key)
for name in ['reservation_events.json', 'liquid_transfer_events.json', 'controller_events.json', 'handling_reservation_events.json',
             'physical_transfers.json', 'robot_motion_events.json']:
    try:
        d = json.loads((A / name).read_text(encoding='utf-8'))
    except Exception as e:
        res[name] = str(e); continue
    c = {}
    for t in ticks(d):
        if isinstance(t, (int, float)):
            c[int(t / 600 // W)] = c.get(int(t / 600 // W), 0) + 1  # 600 ticks per simulated second
    res[name] = {'per_window_count': [[w * W, n] for w, n in sorted(c.items())]}
out.write_text(json.dumps(res, indent=1), encoding='utf-8')
print('ok')
