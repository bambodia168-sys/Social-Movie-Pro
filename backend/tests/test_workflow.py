import os
import tempfile
import unittest
import asyncio
from pathlib import Path
from unittest.mock import patch
from subprocess import run
from subtitles import parse_srt, export_srt
from voices import VOICES
from pipeline import render, probe, video_encoding_options
from audio_sync import mix_timeline
from quality import validate_output

class TestWorkflow(unittest.TestCase):
    def test_srt_roundtrip(self):
        text="1\n00:00:01,250 --> 00:00:02,000\nសួស្តី\n"
        rows=parse_srt(text)
        self.assertEqual(rows[0]["start"],1.25)
        self.assertEqual(export_srt([dict(rows[0],khmer=rows[0]["text"])]).strip(),text.strip())
    def test_bad_srt(self):
        with self.assertRaises(ValueError): parse_srt("1\n00:00:02,000 --> 00:00:01,000\nx")
    def test_encode_selection(self):
        self.assertEqual(video_encoding_options("h264", False, ""), ["-c:v", "copy"])
        self.assertIn("mpeg4", video_encoding_options("h264", True, ""))
        self.assertIn("libx264", video_encoding_options("h264", True, "libx264"))
    def test_presets(self):
        self.assertEqual(len(VOICES),32)
        self.assertEqual(len({v["id"] for v in VOICES.values()}),32)
    def test_real_render(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); source=d/"source.mp4"; wav=d/"voice.wav"; output=d/"output.mp4"
            run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=blue:s=160x128:r=25:d=2","-f","lavfi","-i","sine=f=440:d=2","-c:v","mpeg4","-c:a","aac","-shortest",str(source)],check=True)
            run(["ffmpeg","-v","error","-y","-f","lavfi","-i","sine=f=880:d=1",str(wav)],check=True)
            old=source.read_bytes()
            render(source,wav,output)
            self.assertEqual(old,source.read_bytes())
            self.assertTrue(output.with_suffix(".qc.json").exists())
            validate_output(source,output,probe)
            # Measure the decoded output audio, not merely stream presence.
            import struct
            pcm=run(["ffmpeg","-v","error","-i",str(output),"-t","0.5","-map","0:a:0","-ac","1","-ar","8000","-f","s16le","-"],capture_output=True,check=True).stdout
            samples=struct.unpack("<"+"h"*(len(pcm)//2),pcm)
            crossings=sum(a<=0<b for a,b in zip(samples,samples[1:]))
            self.assertTrue(410 < crossings < 470, f"Expected 880Hz dubbed track, got {crossings*2}Hz")
            audio=next(x for x in probe(output)["streams"] if x["codec_type"]=="audio")
            self.assertEqual(audio.get("tags",{}).get("language"),"khm")
            with self.assertRaises(FileExistsError): render(source,wav,output)
    def test_subtitles_and_watermark(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); source=d/"source.mp4"; wav=d/"voice.wav"; output=d/"output.mp4"; logo=d/"logo.png"; srt=d/"khmer.srt"
            run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=blue:s=160x128:r=25:d=2","-f","lavfi","-i","sine=f=440:d=2","-c:v","mpeg4","-c:a","aac","-shortest",str(source)],check=True)
            run(["ffmpeg","-v","error","-y","-f","lavfi","-i","sine=f=880:d=2",str(wav)],check=True)
            run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=red:s=32x32","-frames:v","1","-threads","1",str(logo)],check=True)
            srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nសួស្តី\n",encoding="utf-8")
            with patch("pipeline.video_encoding_options", return_value=["-c:v","mpeg4","-q:v","3","-pix_fmt","yuv420p"]):
                render(source,wav,output,logo,.7,.5,.5,.2,srt)
            self.assertIn("subtitle",{v["codec_type"] for v in probe(output)["streams"]})
    def test_mobile_export_keeps_orientation_duration_and_tracks(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); wav=d/"voice.wav"; logo=d/"logo.png"; srt=d/"khmer.srt"
            run(["ffmpeg","-v","error","-y","-f","lavfi","-i","sine=f=880:d=1",str(wav)],check=True)
            run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=red:s=32x32","-frames:v","1","-threads","1",str(logo)],check=True)
            srt.write_text("1\n00:00:00,000 --> 00:00:00,900\nសួស្តី\n",encoding="utf-8")
            for dims, expected, watermark in [("810x1440",(720,1280),None),("1440x810",(1280,720),logo),("320x180",(320,180),None)]:
                with self.subTest(dims=dims):
                    source=d/(dims+".mp4"); output=d/(dims+"-mobile.mp4")
                    run(["ffmpeg","-v","error","-y","-f","lavfi","-i",f"color=c=blue:s={dims}:r=10:d=1","-c:v","mpeg4",str(source)],check=True)
                    render(source,wav,output,watermark=watermark,subtitles=srt,quality="mobile",audio_bitrate=128)
                    streams=probe(output)["streams"]
                    video=next(x for x in streams if x["codec_type"]=="video")
                    self.assertEqual((video["width"],video["height"]),expected)
                    self.assertEqual({x["codec_type"] for x in streams},{"video","audio","subtitle"})
                    validate_output(source,output,probe)
    def test_ducking(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); bg=d/"bg.wav"; clip=d/"clip.wav"; out=d/"out.wav"
            for name,seconds in [(bg,3),(clip,1)]:
                run(["ffmpeg","-v","error","-y","-f","lavfi","-i",f"sine=f=440:d={seconds}","-ac","2",str(name)],check=True)
            mix_timeline(bg,[(clip,.25)],out,.55,True)
            from audio_sync import duration
            self.assertAlmostEqual(duration(out),3,delta=.1)
    def test_batch_50(self):
        import database
        import server
        with tempfile.TemporaryDirectory() as folder, patch.object(database,"DATABASE",Path(folder)/"test.db"):
            database.init()
            with database.connection() as db:
                db.execute("INSERT INTO projects (id,name,source_dir,output_dir) VALUES ('p','test','','')")
                for i in range(50):
                    db.execute("INSERT INTO jobs (id,project_id,episode,source_path,mode,consent) VALUES (?,?,?,?,?,?)",(str(i),'p',i,'fake.mp4','auto',1))
            async def fake(job, segments, report, save):
                report("rendering",.95)
                return {"output":"fake"}
            async def test():
                with patch.object(server,"process_job",fake):
                    await server.queue_loop()
            asyncio.run(test())
            with database.connection() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM jobs WHERE status='completed'").fetchone()[0],50)

if __name__=="__main__": unittest.main()
