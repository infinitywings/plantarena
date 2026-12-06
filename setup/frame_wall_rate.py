"""Wall milliseconds per physics frame of a native robot cycle series (M1e-a revision 15 report).

  python setup/frame_wall_rate.py <series folder> [...] [--until-frame N] [--output rate.json]

The rate is read from the series' motion-client trace: every event carries the physics frame and the wall stamp at
which the client saw it, so the slope of wall time over frames is the frame loop's own speed, without the startup
before frame 0 and the shutdown after the last frame. Windows: simulated 0-85 s (before the first caps), 85-150 s
(capping), 150 s to the end (robot picks and loads). Total wall time of the attempt is from series.json.
"""
import argparse
import json
from datetime import datetime
from pathlib import Path

WINDOWS = [(0., 85.), (85., 150.), (150., 1e9)]
DT = 1 / 120


def rate(series, until_frame=None):
    rows = []
    with open(series / 'attempt_1_motion_client_trace.jsonl', encoding='utf-8') as f:
        for line in f:
            r = json.loads(line)
            if 'frame' in r and 'wall_s' in r and r['frame'] is not None:
                if until_frame is not None and r['frame'] > until_frame:
                    break
                rows.append((r['frame'], r['wall_s']))
    out = {'series': series.name, 'events': len(rows), 'first_frame': rows[0][0], 'last_frame': rows[-1][0]}
    f0, w0 = rows[0]; f1, w1 = rows[-1]
    out['ms_per_frame'] = (w1 - w0) * 1e3 / (f1 - f0)
    out['windows'] = []
    for a, b in WINDOWS:
        sel = [r for r in rows if a / DT <= r[0] <= b / DT]
        if len(sel) > 1 and sel[-1][0] > sel[0][0]:
            out['windows'].append({'sim_s': [a, min(b, sel[-1][0] * DT)], 'frames': sel[-1][0] - sel[0][0],
                                   'ms_per_frame': (sel[-1][1] - sel[0][1]) * 1e3 / (sel[-1][0] - sel[0][0])})
    s = json.loads((series / 'series.json').read_text(encoding='utf-8'))['attempts'][0]
    if s.get('finished_utc'):
        out['attempt_wall_s'] = (datetime.fromisoformat(s['finished_utc']) - datetime.fromisoformat(s['started_utc'])).total_seconds()
        out['startup_and_shutdown_wall_s'] = out['attempt_wall_s'] - (w1 - w0)
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('series', nargs='+'); ap.add_argument('--until-frame', type=int)
    ap.add_argument('--output'); args = ap.parse_args()
    res = [rate(Path(p), args.until_frame) for p in args.series]
    text = json.dumps(res, indent=1)
    if args.output:
        Path(args.output).write_text(text, encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main()
