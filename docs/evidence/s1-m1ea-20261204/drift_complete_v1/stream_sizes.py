"""Read-only: per 250 s simulated window, decompressed bytes per row/frame of one gzip JSONL stream, and the mean size
(len) of every top-level and second-level container field on sampled rows. Also keeps up to 3 raw sampled rows per
window (for offline re-serialisation timing)."""
import gzip, json, re, sys, time
from pathlib import Path

src = Path(sys.argv[1]); out = Path(sys.argv[2]); every = int(sys.argv[3]) if len(sys.argv) > 3 else 200
W = 250.0
pat = re.compile(rb'"sim_s": ?([0-9.eE+-]+)')
fpat = re.compile(rb'"frame": ?([0-9]+)')
win = {}
keep = {}
t0 = time.time()
n = 0
last_sim = 0.0
with gzip.open(src, 'rb') as f:
    for line in f:
        n += 1
        head = line[:300]
        m = pat.search(head)
        if m:
            sim = float(m.group(1))
        else:
            fm = fpat.search(head)
            sim = int(fm.group(1)) / 120.0 if fm else last_sim
        last_sim = sim
        w = int(sim // W)
        d = win.setdefault(w, {'rows': 0, 'bytes': 0, 'sampled': 0, 'fields': {}, 'frames': set()})
        d['rows'] += 1; d['bytes'] += len(line)
        fm = fpat.search(head)
        if fm and len(d['frames']) < 100000:
            d['frames'].add(int(fm.group(1)))
        if n % every == 0:
            r = json.loads(line)
            d['sampled'] += 1
            if isinstance(r, dict):
                for k, v in r.items():
                    if isinstance(v, (dict, list)):
                        fs = d['fields'].setdefault(k, [0, 0])
                        fs[0] += len(v); fs[1] += len(json.dumps(v, separators=(',', ':')))
                        if isinstance(v, dict):
                            for k2, v2 in v.items():
                                if isinstance(v2, (dict, list)):
                                    fs2 = d['fields'].setdefault(k + '.' + str(k2), [0, 0])
                                    fs2[0] += len(v2); fs2[1] += len(json.dumps(v2, separators=(',', ':')))
            kk = keep.setdefault(w, [])
            if len(kk) < 3:
                kk.append(line.decode('utf-8'))
res = {'source': src.name, 'rows': n, 'read_s': time.time() - t0, 'sample_every': every, 'windows': []}
for w in sorted(win):
    d = win[w]; s = max(d['sampled'], 1)
    nf = len(d['frames']) or None
    top = sorted(((k, v[0] / s, v[1] / s) for k, v in d['fields'].items()), key=lambda x: -x[2])[:25]
    res['windows'].append({'sim_s': [w * W, (w + 1) * W], 'rows': d['rows'], 'mean_row_bytes': d['bytes'] / d['rows'],
                           'distinct_frames': nf, 'bytes_per_frame': d['bytes'] / nf if nf else None,
                           'fields_mean_len_and_json_bytes': [[k, round(a, 1), round(b)] for k, a, b in top]})
out.write_text(json.dumps(res, indent=1), encoding='utf-8')
(out.with_suffix('.rows.jsonl')).write_text(''.join(json.dumps({'w': w, 'row': r}) + '\n' for w in sorted(keep) for r in keep[w]), encoding='utf-8')
print('done', src.name, n, round(time.time() - t0))
