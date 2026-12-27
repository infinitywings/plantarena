"""Reproduce the frozen carriage reader with its acquisition-time station source.

Only the geometry run's own manifest identifies the historical station driver.
The rest of the reader's checks and the active checkout stay unchanged. No
recording is imported as code. Run historical reviews serially in this process.
"""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import shutil
import sys

HERE = Path(__file__).resolve().parent
DRIVER = 'sim/materialflow/native_robot_cycle.py'


def archived_driver(root, geometry, reader):
    """Check the station manifest before resolving the one historical dependency."""
    station = root / geometry
    manifest = station.parent / 'manifest.json'
    reader.check(reader.digest(manifest) == reader.MANIFEST, 'station manifest changed')
    expected = reader.read(manifest)['source_sha256'][DRIVER]
    source = station.parent / 'source' / DRIVER
    reader.check(source.is_file() and not source.is_symlink() and
                 source.resolve().is_relative_to(station.resolve().parent) and
                 reader.digest(source) == expected, 'missing or altered archived station source')
    return source


@contextmanager
def historical_inputs(reader):
    """Provide the original directory layout to a byte-pinned historical reader."""
    root = reader.ROOT
    reader.check(reader.digest(root / reader.CONFIG) == reader.PINS[reader.CONFIG],
                 'changed carriage input specification')
    cfg = reader.read(root / reader.CONFIG)
    station = Path(cfg['geometry'])
    wet = Path(cfg['source'])
    paths = [*reader.PINS, reader.V4, station, station.parent / 'manifest.json',
             wet / 'audit02.json', wet / 'prime/ledger.jsonl', wet / 'prime/native_line/line_res.csv']
    driver = archived_driver(root, station, reader)
    with TemporaryDirectory(prefix='plantarena-carriage-') as temp:
        target = Path(temp)
        for name in [*paths, DRIVER]:
            origin = driver if name == DRIVER else root / name
            destination = target / name
            reader.check(origin.resolve().is_relative_to(root.resolve()) and
                         destination.resolve().is_relative_to(target.resolve()), 'unexpected evidence path')
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origin, destination)
        try:
            reader.ROOT = target
            yield
        finally:
            reader.ROOT = root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('review', choices=('carriage', 'variants', 'clocks', 'collector'))
    mode = parser.parse_args().review
    sys.path.insert(0, str(HERE))
    import audit_prime_carriage as base
    import audit_carriage_variants as variants
    import audit_carriage_clocks as clocks
    import audit_collector_motion as collector
    diag = base.ROOT/'outputs/plantarena_diag_20261221'
    plc = base.ROOT/'outputs/plantarena_plc_20261221'
    with historical_inputs(base):
        if mode == 'collector':
            report = collector.report([plc/'live01', plc/'live02'])
        else:
            module, folder = {'carriage': (base,'carriage01'), 'variants': (variants,'variants01'),
                              'clocks': (clocks,'clocks01')}[mode]
            report = module.audit(diag/folder)
    print(json.dumps(report, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
