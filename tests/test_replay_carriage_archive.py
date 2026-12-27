"""The historical station reader must never substitute a newer or mismatched driver."""
import hashlib
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('carriage_history', ROOT/'setup/replay_carriage_archive.py')
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(match, message):
    if not match:
        raise ValueError(message)


class SourceBinding(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.geometry = Path('capture/geometry.json')
        self.manifest = self.root/'capture/manifest.json'
        self.source = self.root/'capture/source'/replay.DRIVER
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(b'original station')
        self.manifest.write_text(json.dumps({'source_sha256': {replay.DRIVER: digest(self.source)}}))
        self.reader = SimpleNamespace(MANIFEST=digest(self.manifest), read=lambda p: json.loads(p.read_bytes()),
                                      digest=digest, check=require)
        current = self.root/replay.DRIVER
        current.parent.mkdir(parents=True)
        current.write_bytes(b'new station')

    def test_uses_original_and_rejects_changed_snapshot(self):
        self.assertEqual(replay.archived_driver(self.root, self.geometry, self.reader), self.source)
        self.source.write_bytes(b'new station')
        with self.assertRaisesRegex(ValueError,'archived station'):
            replay.archived_driver(self.root, self.geometry, self.reader)

    def test_changed_manifest_and_driver_fail_together(self):
        self.source.write_bytes(b'another station')
        self.manifest.write_text(json.dumps({'source_sha256': {replay.DRIVER: digest(self.source)}}))
        with self.assertRaisesRegex(ValueError,'manifest'):
            replay.archived_driver(self.root, self.geometry, self.reader)

    def test_no_fallback_when_the_original_is_missing(self):
        self.source.unlink()
        with self.assertRaisesRegex(ValueError,'archived station'):
            replay.archived_driver(self.root, self.geometry, self.reader)
