"""Regression coverage for WinError 1314 without administrator privileges."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import sys
import model_manager as mm

def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()

class WindowsCacheTests(unittest.TestCase):
    def test_windows_local_dir_reuses_blob_and_never_creates_symlinks(self):
        payloads={"config.json":b"{}", "tokenizer.json":b"tokenizer",
                  "sentencepiece.bpe.model":b"sentencepiece", "pytorch_model.bin":b"weights"}
        revision="a"*40
        siblings=[SimpleNamespace(rfilename=n,size=len(data),blob_id=git_blob(data),lfs=None)
                  for n,data in payloads.items()]
        siblings.append(SimpleNamespace(rfilename=".gitattributes",size=1,blob_id="b"*40,lfs=None))
        with tempfile.TemporaryDirectory() as d,patch.object(mm,"MODELS",Path(d)),patch.object(mm,"_windows_downloads",return_value=True):
            cache=Path(d)/"hf"/"models--facebook--nllb-200-distilled-600M"
            blobs=cache/"blobs";blobs.mkdir(parents=True)
            (blobs/git_blob(payloads["config.json"])).write_bytes(payloads["config.json"])
            def local_download(**kwargs):
                self.assertIn("local_dir",kwargs)
                target=Path(kwargs["local_dir"])/kwargs["filename"]
                target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes(payloads[kwargs["filename"]])
                return str(target)
            hf=SimpleNamespace(HfApi=lambda:SimpleNamespace(model_info=lambda *a,**k:SimpleNamespace(sha=revision,siblings=siblings)),
                               snapshot_download=Mock(side_effect=OSError(1314,"Windows privilege denied")),
                               hf_hub_download=Mock(side_effect=local_download))
            with patch.dict(sys.modules,{"huggingface_hub":hf}),patch("os.symlink",side_effect=OSError(1314,"Windows privilege denied")):
                mm.download("translation")
                self.assertTrue(mm.installed("translation"))
                self.assertEqual(hf.hf_hub_download.call_count,3)
                hf.snapshot_download.assert_not_called()
                # Reinstall verifies/reuses all four local files.
                mm.download("translation")
                self.assertEqual(hf.hf_hub_download.call_count,3)
                self.assertTrue((blobs/git_blob(payloads["config.json"])).exists())
    def test_reject_same_size_corrupt_download(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            def corrupt(**kwargs):
                p=folder/"model.bin";p.write_bytes(b"bad");return str(p)
            with self.assertRaisesRegex(RuntimeError,"checksum"):
                mm._download_windows_file("r","a"*40,folder,folder/"cache","model.bin",3,
                                          hashlib.sha256(b"yes").hexdigest(),corrupt)
    def test_local_incomplete_bytes_reported(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d);etag="a"*64
            (folder/f"abc.{etag}.incomplete").write_bytes(b"1234")
            (folder/"unrelated.incomplete").write_bytes(b"x"*100)
            self.assertEqual(mm._candidate_size((folder,f"*.{etag}.incomplete")),4)
