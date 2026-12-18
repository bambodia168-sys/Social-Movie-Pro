import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from subprocess import run
import model_manager as mm
from audio_sync import waveform
from pipeline import video_encoding_options
from speaker_suggestions import pitch
import math

class UpgradeTests(unittest.TestCase):
    def setUp(self):
        mm.state.clear();mm._plans.clear();mm._samples.clear()
    def tearDown(self):
        self.setUp()
    def test_progress_real_bytes_not_double_counted(self):
        with tempfile.TemporaryDirectory() as d, patch.object(mm,"MODELS",Path(d)):
            partial=Path(d)/"partial"; final=Path(d)/"complete"
            partial.write_bytes(b"x"*25);final.write_bytes(b"x"*25)
            mm.reserve(["whisper"]);mm._update("whisper",status="downloading")
            mm._plans["whisper"]=[(100,[partial,final])]
            model=mm.list_models()[0]
            self.assertEqual(model["downloaded_bytes"],25)
            self.assertEqual(model["percent"],25)
            self.assertFalse(model["installed"])
            final.write_bytes(b"x"*100)
            self.assertEqual(mm.list_models()[0]["percent"],100)
            self.assertFalse(mm.list_models()[0]["installed"])
    def test_unknown_total_indeterminate(self):
        mm.reserve(["whisper"]);mm._update("whisper",status="downloading")
        mm._plans["whisper"]=[(None,[])]
        self.assertNotIn("percent",mm.list_models()[0])
    def test_queue_continues_after_failure(self):
        seen=[]
        def fake(key):
            seen.append(key)
            if key=="whisper": raise RuntimeError("network")
        with patch.object(mm,"download",fake):
            mm.reserve(["whisper","translation"])
            self.assertTrue(mm.busy())
            asyncio.run(mm.install_many(["whisper","translation"]))
            self.assertEqual(seen,["whisper","translation"])
            self.assertEqual(mm.state["whisper"]["status"],"failed")
            self.assertEqual(mm.state["translation"]["status"],"installed")
            self.assertFalse(mm.busy())
    def test_waveform_real_audio(self):
        with tempfile.TemporaryDirectory() as d:
            audio=Path(d)/"tone.wav"
            run(["ffmpeg","-v","error","-f","lavfi","-i","sine=f=220:d=2",str(audio)],check=True)
            output=waveform(audio,80)
            self.assertEqual(len(output["peaks"]),80)
            self.assertAlmostEqual(output["duration"],2,places=1)
            self.assertEqual(max(output["peaks"]),1)
    def test_pitch_and_export(self):
        self.assertAlmostEqual(pitch([2000*math.sin(2*math.pi*200*i/4000) for i in range(800)]),200,delta=15)
        self.assertEqual(video_encoding_options("h264",False,"","source"),["-c:v","copy"])
        self.assertIn("17",video_encoding_options("h264",False,"libx264","high"))
        self.assertIn("7",video_encoding_options("h264",False,"","compact"))
