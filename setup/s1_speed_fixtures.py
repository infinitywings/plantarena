"""Bind the history codec to archived, immutable rows from before the optimization."""
import gzip
import hashlib
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from sim.materialflow.s1_delta import Writer, PARENTS, records, restored


def exercise(attempt, dest):
    dest.mkdir(exist_ok=False)
    results = {}
    for name, key in PARENTS.items():
        writer = Writer(dest/name)
        history, counts, originals = [], [], []
        with gzip.open(attempt/name, 'rb') as stream:
            for n, line in enumerate(stream):
                # Sample through the end, including both orders' completion transitions.
                if n % (2400 if key == 'control' else 200) and n < (81000 if key == 'control' else 6750):
                    continue
                row = json.loads(line)
                old = row[key]['order_history']
                if history != old[:len(history)]:
                    raise ValueError('Unexpected historical mutation')
                history.extend(old[len(history):])
                row[key]['order_history'] = history
                counts.append(len(history))
                originals.append(line)
                writer.write_row(row)
        writer.close()
        if set(counts) != {0, 1, 2} or list(restored(dest/name)) != originals:
            raise ValueError('Missing transition or unequal bytes ' + name + ' ' + str(set(counts)))
        if [json.loads(line) for line in originals] != list(records(dest/name)):
            raise ValueError('Decoded fields differ')
        results[name] = dict(rows=len(counts), history_sizes=sorted(set(counts)),
                             sha256=hashlib.sha256(b''.join(originals)).hexdigest())
    with (dest/'verified.json').open('x') as f:
        json.dump(results, f, indent=2)
    return results


if __name__ == '__main__':
    print(exercise(root/'outputs/s1_closed_loop_20261212/trial02/short/run01/attempt_1', Path(sys.argv[1])))
