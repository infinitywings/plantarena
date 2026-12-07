"""complete_v2 against complete_v1: are the dry PLC trace records equal up to complete_v1's last record? Reads only
stored outputs. Usage: trace_prefix.py <complete_v1 attempt> <complete_v2 attempt>."""
import gzip, json, sys
from pathlib import Path
a, b = Path(sys.argv[1]), Path(sys.argv[2])
fa = gzip.open(a / 'dry_plc_trace.jsonl.gz', 'rt')
fb = gzip.open(b / 'dry_plc_trace.jsonl.gz', 'rt')
n = 0
first_diff = None
keys_compared = None
last_tick = None
for la in fa:
    lb = fb.readline()
    if not lb:
        first_diff = {'record': n, 'reason': 'complete_v2 trace shorter'}
        break
    ra, rb = json.loads(la), json.loads(lb)
    if keys_compared is None:
        keys_compared = sorted(k for k in ra if k not in ('wall_s', 'exchange_ms', 'wall', 'ms'))
    da = {k: ra.get(k) for k in keys_compared}
    db = {k: rb.get(k) for k in keys_compared}
    if da != db:
        first_diff = {'record': n, 'tick': ra.get('tick'), 'block': ra.get('block'),
                      'keys': [k for k in keys_compared if da[k] != db[k]]}
        break
    n += 1
    last_tick = ra.get('tick')
rest = sum(1 for _ in fb)
print(json.dumps({'records_equal': n, 'last_equal_tick': last_tick,
                  'last_equal_s': None if last_tick is None else last_tick / 600,
                  'keys_compared': keys_compared, 'first_difference': first_diff,
                  'complete_v2_records_after_prefix': rest}, indent=1))
