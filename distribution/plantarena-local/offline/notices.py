"""Inventory bundled notices in the original, pinned dependency wheels without extraction."""
import argparse
from email.parser import BytesParser
from email.policy import default
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pins import check, verify_files

NOTICE = re.compile(r"^(licen[cs]e|copyright|notice|copying|authors)(?:[._-]|$)", re.I)


def inventory(wheels, pins, output):
    records = []
    for name, pin in pins.items():
        with ZipFile(wheels / name) as archive:
            names = archive.namelist()
            metadata, = [p for p in names if p.count("/") == 1 and p.endswith(".dist-info/METADATA")]
            dist = metadata.rsplit("/", 1)[0]
            meta = BytesParser(policy=default).parsebytes(archive.read(metadata))
            paths = {p for p in names if NOTICE.match(p.rsplit("/", 1)[-1])}
            for item in meta.get_all("License-File", []):
                candidates = {f"{dist}/licenses/{item}", f"{dist}/{item}"}
                check(candidates.intersection(names), f"Missing declared license in {name}: {item}")
                paths.update(candidates.intersection(names))
            check(paths, f"No notice files identified in {name}")
            record = dict(name=pin["name"], version=pin["version"], wheel_sha256=pin["sha256"],
                          expression=meta.get("License-Expression"), notices=[])
            for path in sorted(paths):
                data = archive.read(path)
                output.write(f"\n\n===== {name} / {path} =====\n\n".encode())
                output.write(data)
                record["notices"].append(dict(path=path, bytes=len(data), sha256=sha256(data).hexdigest()))
            records.append(record)
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("release", "wheels", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    pins = verify_files(args.wheels, args.release)
    args.output.mkdir()
    with (args.output / "third-party-notices.txt").open("xb") as stream:
        records = inventory(args.wheels, pins, stream)
    (args.output / "notice-index.json").write_text(json.dumps(records, indent=2) + "\n", "utf-8")
    print(json.dumps({"wheel_count": len(records), "notice_count": sum(len(x["notices"]) for x in records),
                      "wheel_bytes": sum(x["size"] for x in pins.values())}))
