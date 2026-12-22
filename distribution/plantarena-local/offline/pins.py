"""Frozen artifact selection for Windows x64 CPython 3.12. No package imports."""
from hashlib import file_digest, sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
INVENTORY = HERE / "wheels-win-py312.json"
INVENTORY_SHA = "146447110d7bbbc972143711c30c00071caf415bf6afb3d5c6a31ac27a2307f1"
LOCK = "requirements-win-py312.lock"
LOCK_SHA = "c37ed8660f864a0c6d8ddedb49dfe103c6422300a2ab5994fcef29d0f7772cf5"
APP = "plantarena_local-0.1.0.dev6-py3-none-any.whl"
APP_SHA = "775bb1ea6260be398618a63300b799c7beef85ae3f1e8719567a9e899b970ffd"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def load_pins(path=INVENTORY):
    records = json.loads(path.read_bytes())
    canonical = json.dumps(records, sort_keys=True, separators=(",", ":")).encode()
    check(sha256(canonical).hexdigest() == INVENTORY_SHA, "Unrecognized wheel inventory")
    return {item["url"].rsplit("/", 1)[-1]: item for item in records}


def check_wheel(path, pin):
    check(path.is_file() and not path.is_symlink(), f"Missing regular wheel {path.name}")
    check(path.stat().st_size == pin["size"] and digest(path) == pin["sha256"],
          f"Size or SHA-256 mismatch for {path.name}")


def verify_files(wheels, release):
    pins = load_pins()
    check(digest(release / APP) == APP_SHA, "Unrecognized PlantArena wheel")
    lock = release / LOCK
    check(digest(lock) == LOCK_SHA, "Unrecognized runtime lock")
    requirements = {line.strip() for line in lock.read_text("ascii").splitlines()
                    if line.strip() and not line.startswith("#")}
    check(requirements == {f"{p['name']}=={p['version']}" for p in pins.values()},
          "Runtime lock disagrees with wheel inventory")
    observed = {p.name for p in wheels.iterdir()}
    check(observed == set(pins), f"Missing or unexpected entries: {sorted(observed ^ set(pins))}")
    for name, item in pins.items():
        check_wheel(wheels / name, item)
    return pins
