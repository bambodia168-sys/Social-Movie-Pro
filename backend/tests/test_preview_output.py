import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from subprocess import run
from fastapi import HTTPException
import database
import server
from dialogue_quality import translation_problem
from model_manager import _download_tls_context
import ssl

class PreviewOutputTests(unittest.TestCase):
    def test_source_and_rendered_are_distinct(self):
        with tempfile.TemporaryDirectory() as d, patch.object(database,"DATABASE",Path(d)/"db"):
            database.init()
            original=Path(d)/"source.mp4"; original.write_bytes(b"source")
            output=Path(d)/"out.mp4"; output.write_bytes(b"rendered")
            work=Path(d)/"j"; work.mkdir()
            (work/"khmer.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nសួស្តី\n",encoding="utf-8")
            with database.connection() as db:
                db.execute("INSERT INTO projects (id,name,source_dir,output_dir) VALUES ('p','p',?,?)",(d,d))
                db.execute("INSERT INTO jobs (id,project_id,source_path,output_path,status) VALUES ('j','p',?,?,'completed')",(str(original),str(output)))
            self.assertEqual(Path(server.media_preview("j",server.TOKEN).path),original)
            self.assertEqual(Path(server.media_preview("j",server.TOKEN,"rendered").path),output)
            self.assertEqual(server.rendered_subtitles("j","Bearer "+server.TOKEN)[0]["khmer"],"សួស្តី")
            output.unlink()
            with self.assertRaises(HTTPException) as err: server.media_preview("j",server.TOKEN,"rendered")
            self.assertEqual(err.exception.status_code,404)

    def test_translation_checks(self):
        self.assertTrue(translation_problem({"chinese":"你好","khmer":"你好"}))
        self.assertTrue(translation_problem({"chinese":"你好","khmer":"Hello"}))
        self.assertTrue(translation_problem({"chinese":"你好","khmer":""}))
        self.assertIsNone(translation_problem({"chinese":"你好","khmer":"សួស្តី"}))

    def test_saved_khmer_clears_only_translation_review(self):
        with tempfile.TemporaryDirectory() as d, patch.object(database,"DATABASE",Path(d)/"db"):
            database.init()
            with database.connection() as db:
                db.execute("INSERT INTO projects (id,name,source_dir,output_dir) VALUES ('p','p',?,?)",(d,d))
                db.execute("INSERT INTO jobs (id,project_id,source_path,output_path,status,stage,error) VALUES ('j','p','source','out','awaiting_review','timing_review','old')")
                db.execute("INSERT INTO segments (id,job_id,start,end,chinese,khmer,timing_warning) VALUES ('a','j',0,2,'小姐','Hello','Line 1: Chinese dialogue has no Khmer letters; check the translation.')")
                db.execute("INSERT INTO segments (id,job_id,start,end,chinese,khmer,timing_warning) VALUES ('b','j',2,3,'你好','សួស្តី','Line 2: Khmer speech does not fit')")
            token="Bearer "+server.TOKEN
            server.update_subtitles("j",[server.SegmentPatch(id="a",khmer="នាង")],token)
            with database.connection() as db:
                self.assertIsNone(db.execute("SELECT timing_warning FROM segments WHERE id='a'").fetchone()[0])
                self.assertIn("does not fit",db.execute("SELECT timing_warning FROM segments WHERE id='b'").fetchone()[0])
                self.assertEqual(db.execute("SELECT error FROM jobs WHERE id='j'").fetchone()[0],"1 dialogue line(s) need timing review.")
            server.update_subtitles("j",[server.SegmentPatch(id="a",khmer="Hello")],token)
            with self.assertRaises(HTTPException):
                server.approve_job("j",token)
            # A saved correction from an older build is also repaired during startup.
            with database.connection() as db:
                db.execute("UPDATE segments SET khmer='នាង' WHERE id='a'")
                db.execute("UPDATE segments SET timing_warning=NULL WHERE id='b'")
            server.startup()
            with database.connection() as db:
                job=db.execute("SELECT status,stage,error FROM jobs WHERE id='j'").fetchone()
                self.assertEqual(tuple(job),("awaiting_review","timing_review",None))
            self.assertEqual(server.approve_job("j",token),{"status":"ready"})

    def test_tls_keeps_certificate_verification(self):
        context=_download_tls_context()
        self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertGreater(len(context.get_ca_certs()),0)

    def test_silent_audio_rejected(self):
        from audio_sync import require_audible_audio
        with tempfile.TemporaryDirectory() as d:
            silent=Path(d)/"silent.wav"
            run(["ffmpeg","-v","error","-y","-f","lavfi","-i","anullsrc=r=48000:cl=mono","-t","0.25",str(silent)],check=True)
            with self.assertRaisesRegex(ValueError,"silent"): require_audible_audio(silent)

    def test_verified_legacy_demucs_cache_is_reused_without_network(self):
        import model_manager as mm
        import sys
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            legacy=root/"torch/hub/checkpoints"/mm.DEMUCS_FILE
            legacy.parent.mkdir(parents=True)
            legacy.write_bytes(b"verified-test-fixture")
            torch=SimpleNamespace(hub=SimpleNamespace(set_dir=lambda path:None))
            pretrained=SimpleNamespace(get_model=lambda name:None)
            with patch.object(mm,"MODELS",root),patch.object(mm,"_valid_demucs",side_effect=lambda p:p.is_file() and p.read_bytes()==b"verified-test-fixture"),patch.object(mm,"urlopen") as download,patch.dict(sys.modules,{"torch":torch,"demucs":SimpleNamespace(),"demucs.pretrained":pretrained}):
                path,_,_=mm._demucs_download("separation")
                self.assertEqual((path/mm.DEMUCS_FILE).read_bytes(),legacy.read_bytes())
                download.assert_not_called()
