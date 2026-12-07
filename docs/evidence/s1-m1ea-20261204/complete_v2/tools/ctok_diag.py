"""complete_v1 diagnosis (reused unchanged for complete_v2 except the series name): for each body, the C-block motion token (CTokItem) intervals that name it and its boundary
removal tick; whether the token still named the body when it left. Reads only stored outputs."""
import gzip, json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[2])
from sim.materialflow import dry_io
att = Path(sys.argv[1])
base = dry_io.IN['CTokItem'][2]
idexit = dry_io.IN['IdExit'][2]
removals = json.loads((att / 'boundary_removals.json').read_text(encoding='utf-8'))
def code(item):
    return (1 if item[0] == 'A' else 2) * 1000 + int(item[1:]) + 1
intervals = []  # [value, first_tick, last_tick, records]
last = None
with gzip.open(att / 'dry_plc_trace.jsonl.gz', 'rt') as f:
    for line in f:
        r = json.loads(line)
        if r['block'] != 'C':
            continue
        v = r['written'][base]
        if intervals and intervals[-1][0] == v:
            intervals[-1][2] = r['tick']; intervals[-1][3] += 1
        else:
            intervals.append([v, r['tick'], r['tick'], 1])
        last = r
bodies = []
for item, rem in sorted(removals.items(), key=lambda kv: kv[1]['tick']):
    c = code(item)
    named = [iv for iv in intervals if iv[0] == c]
    token_last = max(iv[2] for iv in named) if named else None
    bodies.append({'item': item, 'code': c, 'removal_tick': rem['tick'], 'removal_s': rem['tick'] / 600,
                   'token_last_names_body_tick': token_last,
                   'token_still_names_body_at_removal': bool(named) and token_last >= rem['tick']})
tail = intervals[-1]
out = {
    'series': att.parent.name, 'source': 'dry_plc_trace.jsonl.gz block C records, boundary_removals.json',
    'ctokitem_word': base, 'final_token_interval': {'value': tail[0], 'first_tick': tail[1], 'first_s': tail[1] / 600,
                                                    'last_tick': tail[2], 'last_s': tail[2] / 600, 'records': tail[3]},
    'last_block_c_record': {'frame': last['frame'], 'tick': last['tick'], 's': last['tick'] / 600,
                            'IdExit': last['written'][idexit], 'decoded': last.get('decoded')},
    'bodies_whose_token_outlived_their_removal': [b['item'] for b in bodies if b['token_still_names_body_at_removal']],
    'bodies': bodies,
}
print(json.dumps(out, indent=1))
