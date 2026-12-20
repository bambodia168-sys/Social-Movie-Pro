import math
import tempfile
import unittest
from pathlib import Path
from subprocess import run
from unittest.mock import patch
import speaker_suggestions as casting
from voices import VOICES

def row(start,end,**extra):
    return {"start":start,"end":end,"chinese":"你好",**extra}

class CastingTests(unittest.TestCase):
    def test_grouping_and_presets(self):
        rows=[row(0,2),row(2,4),row(4,5),row(5,6,chinese="[众人] 你好"),row(6,7,chinese="[爷爷] 你好"),row(7,8),row(8,9,voice="mother",speaker="Mom",cast_origin="manual"),row(9,10,approved=1,voice="father",speaker="Dad")]
        low=(math.log(120),.2,.05,.8)
        high=(math.log(205),.4,.05,.8)
        casting.assign_features(rows,[low,low,high,None,None,None,low,high])
        self.assertEqual(rows[0]["speaker"],rows[1]["speaker"])
        self.assertEqual(rows[0]["voice"],rows[1]["voice"])
        self.assertNotEqual(rows[0]["speaker"],rows[2]["speaker"])
        self.assertEqual(rows[3]["voice"],"crowd")
        self.assertEqual(rows[4]["voice"],"grandfather")
        self.assertEqual(rows[5]["voice"],"neutral")
        self.assertEqual(rows[5]["cast_confidence"],"low")
        self.assertEqual(rows[6]["voice"],"mother")
        self.assertEqual(rows[7]["voice"],"father")
        self.assertTrue(all(r["voice"] in VOICES for r in rows))

    def test_frequency_does_not_establish_role(self):
        self.assertIsNone(casting.explicit_cue({"chinese":"我看见爷爷"}))
        self.assertEqual(casting.explicit_cue({"chinese":"[Old lady] Hello"}),"old_lady")

    def test_real_audio(self):
        with tempfile.TemporaryDirectory() as temp:
            audio=Path(temp)/"voices.wav"
            run(["ffmpeg","-v","error","-f","lavfi","-i","sine=f=120:d=1.2","-f","lavfi","-i","sine=f=230:d=1.2","-filter_complex","[0:a][1:a]concat=n=2:v=0:a=1","-y",str(audio)],check=True)
            rows=[row(0,1.1),row(1.2,2.3)]
            casting.suggest(audio,rows)
            self.assertNotEqual(rows[0]["speaker"],rows[1]["speaker"])
            self.assertNotEqual(rows[0]["voice"],rows[1]["voice"])

    def test_api_preserves_manual_and_completed(self):
        import asyncio, database, server
        from fastapi import HTTPException
        with tempfile.TemporaryDirectory() as temp, patch.object(database,"DATABASE",Path(temp)/"db"):
            database.init()
            source=Path(temp)/"source.mp4";source.write_bytes(b"test")
            with database.connection() as db:
                db.execute("INSERT INTO projects (id,name,source_dir,output_dir) VALUES ('p','p',?,?)",(temp,temp))
                db.execute("INSERT INTO jobs (id,project_id,source_path,status) VALUES ('j','p',?,'awaiting_review')",(str(source),))
                db.execute("INSERT INTO segments (id,job_id,start,end,voice,cast_origin) VALUES ('a','j',0,1,'mother','manual'),('b','j',1,2,'male','unassigned')")
            with patch.object(casting,"suggest",side_effect=lambda source,rows,prefix,checkpoint:casting.assign_features(rows,[None,None],prefix)):
                result=asyncio.run(server.detect_voices("j","Bearer "+server.TOKEN))
            self.assertEqual(result["assigned"],1)
            with database.connection() as db:
                self.assertEqual(db.execute("SELECT voice FROM segments WHERE id='a'").fetchone()[0],"mother")
                self.assertEqual(db.execute("SELECT voice FROM segments WHERE id='b'").fetchone()[0],"neutral")
                db.execute("UPDATE jobs SET status='completed' WHERE id='j'")
            with self.assertRaises(HTTPException):
                asyncio.run(server.detect_voices("j","Bearer "+server.TOKEN))


    def test_high_pitch_is_not_a_child_and_family_cues(self):
        rows=[row(0,1),row(1,2,chinese="[女儿] 你好"),row(2,3,chinese="[哥哥] 你好"),row(3,4),row(4,5)]
        high=(math.log(310),.3,.05,.8)
        casting.assign_features(rows,[high,None,None,None,None])
        self.assertEqual(rows[0]["voice"],"neutral")
        self.assertEqual(rows[0]["cast_confidence"],"low")
        self.assertEqual(rows[1]["voice"],"daughter")
        self.assertEqual(rows[2]["voice"],"brother")
        self.assertNotEqual(rows[3]["speaker"],rows[4]["speaker"])

    def test_lock_all_group_lines_and_preserve_completed(self):
        import database, server
        with tempfile.TemporaryDirectory() as temp, patch.object(database,"DATABASE",Path(temp)/"db"):
            database.init()
            with database.connection() as db:
                db.execute("INSERT INTO projects(id,name,source_dir,output_dir) VALUES ('p','P','','')")
                db.execute("INSERT INTO jobs(id,project_id,source_path) VALUES ('j','p','source')")
                db.execute("INSERT INTO jobs(id,project_id,source_path,status) VALUES ('old','p','source','completed')")
                for i,job,speaker,voice in [('a','j','Auto group 1','boy'),('b','j','Auto group 1','female'),('c','j','Mr A','male'),('d','old','Auto group 1','boy')]:
                    db.execute("INSERT INTO segments(id,job_id,start,end,speaker,voice,approved,cast_origin) VALUES (?,?,0,1,?,?,1,'auto')",(i,job,speaker,voice))
            server.lock_character('j',server.CharacterLock(speaker='Auto group 1',name='Mr A',voice='male'),'Bearer '+server.TOKEN)
            with database.connection() as db:
                self.assertTrue(all(tuple(r)==('Mr A','male',0,'manual') for r in db.execute("SELECT speaker,voice,approved,cast_origin FROM segments WHERE job_id='j'")))
                self.assertEqual(db.execute("SELECT voice FROM segments WHERE id='d'").fetchone()[0],"boy")
                self.assertEqual(db.execute("SELECT voice FROM cast WHERE speaker='Mr A'").fetchone()[0],"male")
