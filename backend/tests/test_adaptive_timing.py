"""Regression for dense Khmer dialogue and repeated 1.87-second voice files."""
import asyncio
import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import audio_sync
import pipeline
from subtitles import parse_srt


class AdaptiveTimingTests(unittest.TestCase):
    def test_twenty_one_dense_cues(self):
        rows=[{"start":i*1.25,"end":(i+1)*1.25} for i in range(21)]
        lengths=[1.87]*21
        duration=26.25
        self.assertIsNone(audio_sync.reflow_dialogue(rows,lengths,duration))
        plan=audio_sync.reflow_dialogue(rows,lengths,duration,max_speed=1.60,
                                       early_shift=1.5,late_shift=2.,gap_extension=2.5)
        self.assertIsNotNone(plan)
        self.assertEqual(len(plan),21)
        for i,(start,slot) in enumerate(plan):
            self.assertLessEqual(lengths[i]/slot,1.60)
            self.assertGreaterEqual(start,0)
            self.assertLessEqual(start+slot, duration+1e-8)
            if i+1<len(plan): self.assertLessEqual(start+slot,plan[i+1][0]+1e-8)

    def test_unresolvable_speech_still_requires_review(self):
        rows=[{"start":0,"end":.5},{"start":.5,"end":1.}]
        self.assertIsNone(audio_sync.reflow_dialogue(rows,[4.,4.],1.,max_speed=1.75,early_shift=1.5,late_shift=2.,gap_extension=2.5))

    def test_quiet_padding_preserves_internal_silence_and_speech(self):
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/"source.wav"; out=Path(d)/"trim.wav"
            rate=8000
            samples=[12]*3200+[1500]*1500+[12]*1600+[-1500]*1500+[12]*3200
            with wave.open(str(source),"wb") as w:
                w.setparams((1,2,rate,0,"NONE","not compressed"))
                w.writeframes(struct.pack("<"+"h"*len(samples),*samples))
            before=source.read_bytes()
            self.assertEqual(audio_sync.trim_quiet_padding(source,out),out)
            with wave.open(str(out),"rb") as w:
                actual=struct.unpack("<"+"h"*w.getnframes(),w.readframes(w.getnframes()))
            self.assertEqual(actual.count(1500),1500)
            self.assertEqual(actual.count(-1500),1500)
            self.assertEqual(actual.index(-1500)-actual.index(1500),3100)
            self.assertLess(audio_sync.duration(out),audio_sync.duration(source))
            self.assertEqual(source.read_bytes(),before)

    def test_real_ffmpeg_dense_episode_render(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            source=root/"source.mp4"; bg=root/"bg.wav"; voice=root/"voice.wav"; output=root/"output.mp4"
            ff=audio_sync.run
            ff(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=blue:s=64x64:r=25:d=5","-c:v","mpeg4",source])
            ff(["ffmpeg","-v","error","-y","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","5",bg])
            ff(["ffmpeg","-v","error","-y","-f","lavfi","-i","sine=f=440:d=1.87","-ar","48000","-ac","2",voice])
            job={"id":"job","source_path":str(source),"output_dir":d,"output_path":str(output),"mode":"auto","consent":1,"auto_timing":True}
            rows=[{"id":str(i),"start":i*1.25,"end":(i+1)*1.25,"khmer":text,"voice":"male"} for i,text in enumerate(["សួស្តី","អរគុណ","បាទ","ល្អ"])]
            async def speak(text,path,key,rate_boost=0):
                path.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(voice,path)
            stages=[]
            with patch.object(pipeline,"extract"),patch.object(pipeline,"separate",return_value=(bg,bg)),patch.object(pipeline,"speak",speak):
                result=asyncio.run(pipeline.process_job(job,rows,lambda stage,progress:stages.append(stage)))
            self.assertEqual(result.get("output"),str(output),result)
            self.assertIn("reflowing_timeline",stages)
            self.assertEqual(result["segments"],rows)
            self.assertAlmostEqual(audio_sync.duration(output),audio_sync.duration(source),delta=.05)
            cues=parse_srt((root/"job/khmer.srt").read_text(encoding="utf-8"))
            self.assertEqual([c["text"] for c in cues],[r["khmer"] for r in rows])
            for i,cue in enumerate(cues):
                self.assertLessEqual(cue["end"],5.0)
                if i+1<len(cues): self.assertLessEqual(cue["end"],cues[i+1]["start"]+.001)
            audio_sync.require_audible_audio(output)

    def test_expanded_window_can_fit_long_cue_and_keeps_cap(self):
        rows=[{"start":10.,"end":12.},{"start":12.,"end":13.},{"start":30.,"end":31.}]
        lengths=[10.2,1.6,1.6]
        groups=audio_sync.timing_groups(rows)
        self.assertEqual(groups,[[0,1],[2]])
        # A dense pair fits with a bounded earlier start; independent cue unaffected.
        self.assertIsNone(audio_sync.reflow_dialogue(rows[:2],lengths[:2],40,max_speed=1.75,early_shift=1.5,late_shift=2,gap_extension=2.5))
        plan=audio_sync.reflow_dialogue(rows[:2],lengths[:2],40,max_speed=1.75,early_shift=2.5,late_shift=2.5,gap_extension=4)
        self.assertIsNotNone(plan)
        self.assertLessEqual(plan[0][0]+plan[0][1],plan[1][0]+1e-8)
        self.assertTrue(all(d/slot<=1.75 for d,(_,slot) in zip(lengths,plan)))
        self.assertTrue(all(abs(start-row["start"])<=2.5+1e-8 for row,(start,_) in zip(rows,plan)))

    def test_blockers_do_not_flag_recoverable_short_cues(self):
        rows=[{"start":1.,"end":2.},{"start":15.,"end":17.},{"start":18.,"end":19.}]
        self.assertEqual(audio_sync.timing_groups(rows),[[0],[1,2]])
        self.assertEqual(audio_sync.timing_blockers(rows,[1.6,20.,1.6],25),[1])
        self.assertEqual(audio_sync.timing_blockers(rows,[1.6,5.12,1.6],25),[])

    def test_pipeline_only_flags_actual_blocker(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/"source.mp4";source.touch()
            job={"id":"job","source_path":str(source),"output_dir":d,"output_path":str(root/"out.mp4"),"mode":"auto","consent":1,"auto_timing":True}
            rows=[{"id":"short","start":1.,"end":2.,"khmer":"ល្អ","voice":"male"},
                  {"id":"long","start":15.,"end":17.,"khmer":"សួស្តី","voice":"male"},
                  {"id":"near","start":18.,"end":19.,"khmer":"បាទ","voice":"male"}]
            async def speak(text,wav,voice,rate_boost=0):
                wav.parent.mkdir(parents=True,exist_ok=True)
                wav.write_text("20" if text=="សួស្តី" else "1.6")
            def length(path):
                p=Path(path)
                return float(p.read_text()) if p.suffix==".wav" and p.exists() else 25.
            def normalize(wav,out,slot,max_speed=1.3):
                actual=length(wav)
                if actual/slot>max_speed: raise audio_sync.TimingOverflow("too long")
                out.parent.mkdir(parents=True,exist_ok=True);out.write_text(str(min(actual,slot)))
            with patch.object(pipeline,"extract"),patch.object(pipeline,"separate",return_value=("vocals","bg")),patch.object(pipeline,"speak",speak),patch.object(pipeline,"duration",length),patch.object(pipeline,"normalize_segment",side_effect=normalize),patch.object(pipeline,"render") as render:
                result=asyncio.run(pipeline.process_job(job,rows,lambda *args:None))
            self.assertTrue(result["review_required"])
            self.assertEqual([issue["id"] for issue in result["timing_issues"]],["long"])
            self.assertIn("20.00s",result["timing_issues"][0]["message"])
            self.assertEqual(result["segments"],rows)
            render.assert_not_called()

    def test_real_ffmpeg_screenshot_length_patterns(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); source=root/"source.mp4"; bg=root/"bg.wav"; output=root/"output.mp4"
            ff=audio_sync.run
            ff(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=blue:s=64x64:r=25:d=15","-c:v","mpeg4",source])
            ff(["ffmpeg","-v","error","-y","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","15",bg])
            short=root/"short.wav"; long=root/"long.wav"
            for target,seconds in [(short,1.6),(long,5.12)]:
                ff(["ffmpeg","-v","error","-y","-f","lavfi","-i",f"sine=f=440:d={seconds}","-ar","48000","-ac","2",target])
            job={"id":"job","source_path":str(source),"output_dir":d,"output_path":str(output),"mode":"auto","consent":1,"auto_timing":True}
            rows=[{"id":str(i),"start":a,"end":b,"khmer":t,"voice":"male"} for i,(a,b,t) in enumerate([
                (1.,2.,"ល្អ"),(2.,3.,"បាទ"),(10.,12.,"សួស្តី"),(12.,13.,"អរគុណ")])]
            async def speak(text,path,key,rate_boost=0):
                path.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(long if text=="សួស្តី" else short,path)
            with patch.object(pipeline,"extract"),patch.object(pipeline,"separate",return_value=(bg,bg)),patch.object(pipeline,"speak",speak):
                result=asyncio.run(pipeline.process_job(job,rows,lambda *args:None))
            self.assertEqual(result.get("output"),str(output),result)
            self.assertEqual(result["segments"],rows)
            self.assertAlmostEqual(audio_sync.duration(output),15.,delta=.05)
            cues=parse_srt((root/"job/khmer.srt").read_text(encoding="utf-8"))
            self.assertEqual([c["text"] for c in cues],[r["khmer"] for r in rows])
            self.assertTrue(all(a["end"]<=b["start"]+.001 for a,b in zip(cues,cues[1:])))
            audio_sync.require_audible_audio(output)
