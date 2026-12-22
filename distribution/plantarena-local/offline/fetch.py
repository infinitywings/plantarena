"""Optional online acquisition only. The separate installer never imports this file."""
import argparse
import hashlib
from pathlib import Path
import sys
from urllib.request import HTTPRedirectHandler, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pins import check, check_wheel, load_pins


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("Unexpected redirect from pinned artifact URL")


def fetch(directory, opener):
    pins = load_pins()
    directory.mkdir(exist_ok=True)
    check(not (set(p.name for p in directory.iterdir()) - set(pins)), "Use a dedicated directory")
    failed = []
    for name, pin in pins.items():
        target = directory / name
        try:
            if not target.exists():
                with opener.open(pin["url"], timeout=90) as response:
                    blob = response.read(pin["size"] + 1)
                check(len(blob) == pin["size"] and hashlib.sha256(blob).hexdigest() == pin["sha256"],
                      f"Invalid upstream file {name}")
                with target.open("xb") as out:
                    out.write(blob)
                del blob
            check_wheel(target, pin)
            print("verified", name, pin["size"], pin["sha256"], flush=True)
        except (OSError, ValueError) as exc:
            failed.append(name)
            print(f"{name}: {exc}", file=sys.stderr, flush=True)
    check(not failed, f"Incomplete wheelhouse: {failed}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        fetch(args.directory, build_opener(NoRedirect))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Acquisition failed. {exc}\n")
