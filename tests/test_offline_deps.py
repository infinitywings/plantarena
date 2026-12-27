"""Offline dev6 checks. Set PLANTARENA_OFFLINE_TEST to enable the fresh Windows install."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "distribution/plantarena-local/offline"
sys.path.insert(0, str(SOURCE))
import fetch
import install_offline
import notices
import pins
sys.path.remove(str(SOURCE))


class OfflinePins(unittest.TestCase):
    def test_inventory_matches_lock_and_target(self):
        inventory = pins.load_pins()
        self.assertEqual(len(inventory), 24)
        self.assertEqual(sum(p["size"] for p in inventory.values()), 90753067)
        runtime = (SOURCE.parent / pins.LOCK).read_text("ascii").splitlines()
        self.assertEqual({line for line in runtime if line and not line.startswith("#")},
                         {f"{p['name']}=={p['version']}" for p in inventory.values()})
        for name, item in inventory.items():
            self.assertRegex(name, r"-(?:cp312-cp312-win_amd64|(?:py2\.)?py3-none-any)\.whl$")
            self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(item["url"].startswith("https://files.pythonhosted.org/packages/"))
            self.assertTrue(item["url"].endswith("/" + name))

    def test_inventory_substitution(self):
        with tempfile.TemporaryDirectory() as directory:
            changed = Path(directory) / "pins.json"
            changed.write_text(pins.INVENTORY.read_text().replace("wntr", "other"))
            with self.assertRaisesRegex(ValueError, "inventory"):
                pins.load_pins(changed)

    def test_missing_wrong_and_duplicate_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            wheels = root / "wheels"
            wheels.mkdir()
            (root / pins.APP).write_bytes(b"app")
            (root / pins.LOCK).write_bytes(b"project==1\n")
            wheel = wheels / "project-1-py3-none-any.whl"
            wheel.write_bytes(b"abc")
            entries = {wheel.name: {"name": "project", "version": "1",
                                    "size": 3, "sha256": pins.digest(wheel)}}
            with patch.object(pins, "load_pins", return_value=entries), \
                    patch.object(pins, "APP_SHA", pins.digest(root / pins.APP)), \
                    patch.object(pins, "LOCK_SHA", pins.digest(root / pins.LOCK)):
                self.assertEqual(pins.verify_files(wheels, root), entries)
                wheel.write_bytes(b"xyz")
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    pins.verify_files(wheels, root)
                wheel.unlink()
                with self.assertRaisesRegex(ValueError, "Missing"):
                    pins.verify_files(wheels, root)
                wheel.write_bytes(b"abc")
                (wheels / "extra.whl").write_bytes(b"abc")
                with self.assertRaisesRegex(ValueError, "unexpected"):
                    pins.verify_files(wheels, root)
                (root / pins.APP).write_bytes(b"bad")
                with self.assertRaisesRegex(ValueError, "PlantArena"):
                    pins.verify_files(wheels, root)
                (root / pins.APP).write_bytes(b"app")
                (root / pins.LOCK).write_bytes(b"project==2\n")
                with self.assertRaisesRegex(ValueError, "runtime lock"):
                    pins.verify_files(wheels, root)

    def test_no_cache_no_remote_resolution(self):
        commands = install_offline.commands("uv", Path(sys.executable), ROOT, ROOT / "local.txt")
        for command in commands:
            for flag in ("--offline", "--no-cache", "--no-config", "--no-python-downloads"):
                self.assertIn(flag, command)
        for flag in ("--no-index", "--require-hashes", "--no-deps", "--only-binary"):
            self.assertIn(flag, commands[1])
        rows = install_offline.local_requirements(ROOT / "my data", ROOT / "wheel house",
                                                  pins.load_pins()).splitlines()
        self.assertEqual(len(rows), 25)
        for row in rows:
            self.assertRegex(row, r"^file:///\S*%20\S*\.whl --hash=sha256:[a-f0-9]{64}$")

    def test_fetch_rejects_redirect(self):
        with self.assertRaisesRegex(ValueError, "redirect"):
            fetch.NoRedirect().redirect_request()


@unittest.skipUnless(os.environ.get("PLANTARENA_OFFLINE_TEST"),
                     "Provide a fresh Windows evidence folder and the two local inputs")
class OfflineInstall(unittest.TestCase):
    def test_clean_windows_install(self):
        release = Path(os.environ["PLANTARENA_OFFLINE_RELEASE"]).resolve()
        wheels = Path(os.environ["PLANTARENA_OFFLINE_WHEELS"]).resolve()
        trial = Path(os.environ["PLANTARENA_OFFLINE_TEST"]).resolve()
        trial.mkdir()
        dest = trial / "isolated env"
        env = dict(os.environ, TEMP=str(trial), TMP=str(trial), MPLCONFIGDIR=str(trial / "mpl"),
                   UV_PYTHON_DOWNLOADS="never", UV_OFFLINE="1", PIP_NO_INDEX="1")
        cmd = [sys.executable, "-I", "-B", str(SOURCE / "install_offline.py"),
               "--release", str(release), "--wheels", str(wheels), "--venv", str(dest)]

        def invoke(tag, args, expected):
            run = subprocess.run(args, env=env, cwd=trial, timeout=450, capture_output=True)
            (trial / (tag + ".stdout")).write_bytes(run.stdout)
            (trial / (tag + ".stderr")).write_bytes(run.stderr)
            self.assertEqual(run.returncode, expected, run.stderr[-1600:])
            return run

        report = json.loads(invoke("install", cmd, 0).stdout)
        self.assertEqual(report["verified_app_sha256"], pins.APP_SHA)
        self.assertEqual(report["cache_start_entries"], 0)
        self.assertEqual(report["cache_end_entries"], 0)
        self.assertEqual(len(report["installed"]), 25)
        self.assertTrue(all(x.startswith("file:///") for x in report["requirements"]))
        self.assertIn(b"new environment", invoke("refused-replace", cmd, 2).stderr)
        doctor = json.loads(invoke("doctor", [report["venv_python"], "-I", "-B", "-m",
                                             "plantarena_local", "doctor"], 0).stdout)
        self.assertEqual(doctor["status"], "ready")
        self.assertEqual(doctor["distribution"], "0.1.0.dev6")
        self.assertEqual(doctor["assets"]["files"], 39)
        self.assertEqual(doctor["runtime"]["wntr"], "1.3.2")
        self.assertEqual(doctor["runtime"]["engine_sha256"],
                         "87fd7456a0b3ada99938e3e581b487248d9312f87a0e00eef56575169159e01d")
        index = notices.inventory(wheels, pins.verify_files(wheels, release), io.BytesIO())
        self.assertEqual(len(index), 24)
        self.assertTrue(all(row["notices"] for row in index))


if __name__ == "__main__":
    unittest.main()
