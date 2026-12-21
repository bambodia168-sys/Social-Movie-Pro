"""Regression coverage for source timestamp boundary failures on saved episodes."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import audio_sync
import database
import pipeline
import server


class SourceTimingTests(unittest.TestCase):
    def test_small_overruns_and_negative_rounding_are_clamped(self):
        rows = [{"id": "a", "start": -.04, "end": 1.0},
                {"id": "b", "start": 83.2, "end": 84.24}]
        fixed, issues = audio_sync.normalize_source_timings(rows, 84.0)
        self.assertEqual(issues, [])
        self.assertEqual([(r["start"], r["end"]) for r in fixed], [(0.0, 1.0), (83.2, 84.0)])
        self.assertEqual(rows[1]["end"], 84.24)

    def test_invalid_or_wholly_outside_cues_are_preserved_for_review(self):
        rows = [{"id": "a", "start": 27.39, "end": 30.05},
                {"id": "b", "start": 83., "end": 85.},
                {"id": "c", "start": 84.1, "end": 84.2},
                {"id": "d", "start": 10., "end": 10.},
                {"id": "e", "start": 83.99, "end": 84.1}]
        fixed, issues = audio_sync.normalize_source_timings(rows, 84.)
        self.assertEqual(fixed, rows)
        self.assertEqual([i["id"] for i in issues], ["b", "c", "d", "e"])
        self.assertIn("Line 2:", issues[0]["message"])
        self.assertIn("source duration 84.000s", issues[0]["message"])

    def test_real_ffprobe_boundary(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            video=Path(d)/"sample.mp4"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i",
                            "color=black:s=32x32:r=25:d=2","-c:v","mpeg4",str(video)],check=True)
            measured=audio_sync.duration(video)
            fixed, issues=audio_sync.normalize_source_timings(
                [{"id":"last","start":measured-.5,"end":measured+.24}],measured)
            self.assertEqual(issues,[])
            self.assertEqual(fixed[0]["end"],measured)

    def test_nonfinite_timestamp_and_invalid_video_duration(self):
        _, issues = audio_sync.normalize_source_timings([{"start": 1., "end": float("inf")}], 84.)
        self.assertEqual(len(issues), 1)
        with self.assertRaisesRegex(ValueError, "duration"):
            audio_sync.normalize_source_timings([], float("nan"))

    def test_existing_invalid_job_enters_review_before_expensive_stages(self):
        with tempfile.TemporaryDirectory() as d, patch.object(database, "DATABASE", Path(d)/"studio.db"):
            database.init()
            source = Path(d)/"S01E002.mp4"
            source.touch()
            with database.connection() as db:
                db.execute("INSERT INTO projects (id,name,source_dir,output_dir) VALUES ('p','p',?,?)", (d,d))
                db.execute("INSERT INTO jobs (id,project_id,source_path,output_path,status,mode,consent) VALUES ('j','p',?,?,'running','auto',1)", (str(source),str(Path(d)/"out.mp4")))
                db.execute("INSERT INTO segments (id,job_id,start,end,chinese,khmer,timing_warning) VALUES ('a','j',27.39,30.05,'小姐','កញ្ញា','Line 1: Chinese dialogue has no Khmer letters; check the translation.')")
                db.execute("INSERT INTO segments (id,job_id,start,end,chinese,khmer) VALUES ('b','j',83.2,85.0,'你好','សួស្តី')")
            with patch.object(pipeline,"duration",return_value=84.), patch.object(pipeline,"extract") as extract, patch.object(pipeline,"separate") as separate:
                asyncio.run(server.execute("j"))
            extract.assert_not_called()
            separate.assert_not_called()
            with database.connection() as db:
                job=db.execute("SELECT status,stage,error FROM jobs WHERE id='j'").fetchone()
                self.assertEqual(tuple(job)[:2], ("awaiting_review","timing_review"))
                self.assertIn("exact video duration",job["error"])
                self.assertIsNone(db.execute("SELECT timing_warning FROM segments WHERE id='a'").fetchone()[0])
                warning=db.execute("SELECT timing_warning FROM segments WHERE id='b'").fetchone()[0]
                self.assertIn("Line 2:",warning)
                self.assertIn("84.000s",warning)
            server.update_subtitles("j",[server.SegmentPatch(id="b", end=84.24)],"Bearer "+server.TOKEN)
            # A second pass can safely normalize the small overrun, preserving Khmer text.
            async def mock_process(job, rows, report, save):
                fixed, issues=audio_sync.normalize_source_timings(rows,84.)
                self.assertEqual(issues,[])
                return {"segments": fixed, "output": "out"}
            with patch.object(server,"process_job",mock_process):
                asyncio.run(server.execute("j"))
            with database.connection() as db:
                self.assertEqual(db.execute("SELECT status FROM jobs WHERE id='j'").fetchone()[0],"completed")
                self.assertEqual(tuple(db.execute("SELECT end,khmer,timing_warning FROM segments WHERE id='b'").fetchone()),(84.,"សួស្តី",None))
                self.assertEqual(db.execute("SELECT khmer FROM segments WHERE id='a'").fetchone()[0],"កញ្ញា")

    def test_small_overrun_reaches_render_and_persists_normalized_cue(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            source=root/"source.mp4"; source.touch()
            job={"id":"j","source_path":str(source),"output_dir":d,"output_path":str(root/"out.mp4"),"mode":"auto","consent":1}
            rows=[{"id":"a","start":83.2,"end":84.24,"khmer":"កញ្ញា","chinese":"小姐","voice":"male"}]
            async def speak(text,wav,voice):
                wav.parent.mkdir(parents=True,exist_ok=True);wav.write_text("0.4")
            def length(path):
                p=Path(path)
                return float(p.read_text()) if p.suffix==".wav" and p.exists() else 84.
            def normalize(wav,out,slot):
                self.assertLessEqual(slot,.8+1e-8)
                out.parent.mkdir(parents=True,exist_ok=True);out.write_text("0.4")
            with patch.object(pipeline,"extract"),patch.object(pipeline,"separate",return_value=("vocals","bg")),patch.object(pipeline,"speak",speak),patch.object(pipeline,"duration",length),patch.object(pipeline,"normalize_segment",side_effect=normalize),patch.object(pipeline,"mix_timeline"),patch.object(pipeline,"render",return_value="out") as render:
                result=asyncio.run(pipeline.process_job(job,rows,lambda *args:None))
            render.assert_called_once()
            self.assertEqual(result["segments"][0]["end"],84.)
            self.assertEqual(rows[0]["end"],84.24)
            self.assertIn("00:01:24,000",(root/"j/khmer.srt").read_text(encoding="utf-8"))
