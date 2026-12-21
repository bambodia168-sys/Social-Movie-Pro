"""A 13.76s output for line 36 (សល់) must be regenerated, not stretched."""
import asyncio
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import audio_sync
import pipeline
from voice_engines import short_neural_speech_limit, compact_voice_prompt, cache_identity

class NeuralRunawayTests(unittest.TestCase):
    def test_short_only_and_prompt_preserves_word_and_voice(self):
        self.assertEqual(short_neural_speech_limit("សល់"),5.)
        self.assertIsNone(short_neural_speech_limit("ថ្ងៃនេះខ្ញុំសប្បាយចិត្តណាស់"))
        self.assertIsNone(short_neural_speech_limit("hello"))
        for take in (1,2):
            p=compact_voice_prompt("សល់","neutral","conversational",take)
            self.assertTrue(p.endswith("សល់។"))
            self.assertIn("neutral / uncertain voice",p)
        self.assertNotEqual(compact_voice_prompt("សល់","neutral","conversational",1),compact_voice_prompt("សល់","neutral","conversational",2))

    def run_case(self, successful=True):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); source=root/"source.mp4"; source.touch()
            job={"id":"job","source_path":str(source),"output_dir":d,"output_path":str(root/"out.mp4"),"mode":"auto","consent":1,"auto_timing":True,"tts_engine":"voxcpm"}
            rows=[{"id":"36","start":147.54,"end":148.54,"khmer":"សល់","chinese":"剩下的","voice":"neutral"},
                  {"id":"37","start":149.54,"end":150.54,"khmer":"បាទ","voice":"male"}]
            long=root/"long.wav"; short=root/"short.wav"
            for path,seconds in ((long,13.76),(short,.71)):
                audio_sync.run(["ffmpeg","-v","error","-y","-f","lavfi","-i",f"sine=f=440:d={seconds}","-ar","48000","-ac","2",path])
            cached=root/"job"/"voices"/(cache_identity(job,"neutral","សល់")+".wav")
            cached.parent.mkdir(parents=True);shutil.copyfile(long,cached)
            calls=[]
            class Session:
                engine="voxcpm"
                async def speak(self,text,target,key,compact_take=0):
                    calls.append((text,key,compact_take))
                    target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(short if successful or not compact_take else long,target)
                async def close(self): pass
            def length(path): return 156. if str(path)==str(source) else audio_sync.duration(path)
            with patch.object(pipeline,"duration",side_effect=length),patch.object(pipeline,"extract"),patch.object(pipeline,"separate",return_value=("vocals","bg")),patch.object(pipeline,"mix_timeline") as mix,patch.object(pipeline,"render",return_value="out") as render:
                async def run():
                    return await pipeline._process_job(job,rows,lambda *args:None,None,Session())
                result=asyncio.run(run())
                self.assertEqual(cached.read_bytes(),long.read_bytes())
                self.assertEqual(rows[0]["khmer"],"សល់")
                self.assertEqual(rows[0]["voice"],"neutral")
                if successful:
                    self.assertEqual(result["output"],"out")
                    self.assertEqual(calls,[("សល់","neutral",1),("បាទ","male",0)])
                    clips=mix.call_args.args[1]
                    self.assertEqual(clips[0][1],147.54)
                    self.assertLess(audio_sync.duration(clips[0][0]),1.)
                    # Both valid checkpoints reused on subsequent retry.
                    calls.clear()
                    self.assertEqual(asyncio.run(run())["output"],"out")
                    self.assertEqual(calls,[])
                else:
                    self.assertTrue(result["review_required"])
                    self.assertEqual(result["timing_issues"][0]["kind"],"voice_duration")
                    self.assertEqual(calls[:2],[("សល់","neutral",1),("សល់","neutral",2)])
                    render.assert_not_called();mix.assert_not_called()
                    self.assertEqual(list(cached.parent.glob("*compact*")),[])

    def test_cached_runaway_recovered_and_preserved(self): self.run_case()
    def test_repeated_runaway_never_renders(self): self.run_case(False)
