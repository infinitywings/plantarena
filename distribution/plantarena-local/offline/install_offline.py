"""Install the exact dev6 wheel with the 24 pinned local wheels. No index or cache."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pins import APP, APP_SHA, INVENTORY_SHA, LOCK_SHA, check, verify_files


def local_requirements(release, wheels, pins):
    # Direct URIs avoid path tokenization on Windows, including spaces.
    rows = [(release / APP, APP_SHA)]
    rows.extend((wheels / name, item["sha256"]) for name, item in pins.items())
    return "".join(f"{path.as_uri()} --hash=sha256:{sha}\n" for path, sha in rows)


def commands(uv, python, dest, requirements):
    opts = ["--no-config", "--offline", "--no-cache", "--no-python-downloads"]
    env_py = str(dest / "Scripts" / "python.exe")
    return [
        [uv, "venv", *opts, "--no-project", "--python", str(python), str(dest)],
        [uv, "pip", "install", *opts, "--python", env_py, "--no-index", "--no-deps",
         "--only-binary", ":all:", "--require-hashes", "--link-mode", "copy",
         "-r", str(requirements)],
        [uv, "pip", "check", *opts, "--python", env_py],
    ]


def install(release, wheels, dest):
    check(os.name == "nt" and platform.machine().upper() in {"AMD64", "X86_64"}
          and sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 12)
          and struct.calcsize("P") == 8 and sys.base_prefix == sys.prefix,
          "Use a Windows x64 CPython 3.12 base interpreter")
    python = Path(sys.executable).resolve(strict=True)
    uv = shutil.which("uv")
    check(uv, "A trusted uv executable must be on PATH")
    check(not dest.is_symlink() and not dest.exists() and dest.parent.is_dir(),
          "Choose a new environment directory with an existing parent")
    release, wheels, dest = release.resolve(), wheels.resolve(), dest.resolve()
    check(not any(p.drive.startswith("\\\\") for p in (release, wheels, dest)),
          "Use local storage, not a UNC path")
    check(not dest.is_relative_to(wheels) and not dest.is_relative_to(release),
          "Keep the environment outside the release and wheelhouse")
    pins = verify_files(wheels, release)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix="uv-local-") as temp:
        scratch = Path(temp)
        cache = scratch / "cache"
        cache.mkdir()
        # Ignore user-level uv and pip overrides. Use a fresh private scratch directory.
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("UV_", "PIP_"))}
        env.update(UV_OFFLINE="1", UV_PYTHON_DOWNLOADS="never", UV_CACHE_DIR=str(cache),
                   PIP_NO_INDEX="1", TEMP=temp, TMP=temp)
        req = scratch / "local.txt"
        req.write_text(local_requirements(release, wheels, pins), encoding="utf-8")
        calls = commands(uv, python, dest, req)
        check(not any(cache.iterdir()), "Expected an empty cache")
        for cmd in calls:
            subprocess.run(cmd, cwd=scratch, env=env, timeout=300, check=True, stdout=sys.stderr)
        py = dest / "Scripts" / "python.exe"
        probe = ("import json, sys, importlib.metadata as m; "
                 "print(json.dumps([sys._base_executable, sys.prefix,"
                 "[(p.metadata['Name'],p.version) for p in m.distributions()]]))")
        base, actual, packages = json.loads(subprocess.check_output(
            [str(py), "-I", "-B", "-c", probe], cwd=scratch, env=env, timeout=45))
        check(python.samefile(base) and dest.samefile(actual), "Unexpected interpreter")
        expected = {pin["name"]: pin["version"] for pin in pins.values()}
        expected["plantarena-local"] = "0.1.0.dev6"
        installed = {re.sub(r"[-_.]+", "-", n).lower(): v for n, v in packages}
        check(installed == expected and len(packages) == len(expected),
              f"Unexpected installed versions: {installed}")
        return {"python": platform.python_version(), "venv_python": str(py),
                "verified_app_sha256": APP_SHA, "runtime_lock_sha256": LOCK_SHA,
                "inventory_sha256": INVENTORY_SHA, "installed": installed,
                "cache_start_entries": 0, "cache_end_entries": len(list(cache.iterdir())),
                "commands": calls, "requirements": req.read_text(encoding="utf-8").splitlines()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("release", "wheels", "venv"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(install(args.release, args.wheels, args.venv), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"Installation failed. {exc}\n")
