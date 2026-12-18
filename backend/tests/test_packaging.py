import hashlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location("stage_media", Path(__file__).resolve().parents[2] / "scripts/stage-media.py")
stage_media = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage_media)

class PackagingTest(unittest.TestCase):
    def test_verified_archive_only_stages_expected_files(self):
        blob = io.BytesIO()
        with zipfile.ZipFile(blob, "w") as archive:
            for name in ["ffmpeg", "ffprobe", "THIRD_PARTY_NOTICES.txt", "../unsafe"]:
                archive.writestr(name, "fixture")
        data = blob.getvalue()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                stage_media.stage(data, "0" * 64, root, "mac", "arm64")
            stage_media.stage(data, hashlib.sha256(data).hexdigest(), root, "mac", "arm64")
            self.assertEqual({p.name for p in (root / "mac/arm64").iterdir()},
                             {"ffmpeg", "ffprobe", "THIRD_PARTY_NOTICES.txt"})
            self.assertFalse((root / "unsafe").exists())

    def test_missing_required_asset(self):
        blob = io.BytesIO()
        with zipfile.ZipFile(blob, "w") as archive:
            archive.writestr("ffmpeg.exe", "fixture")
        data = blob.getvalue()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                stage_media.stage(data, hashlib.sha256(data).hexdigest(), Path(tmp), "win", "x64")
