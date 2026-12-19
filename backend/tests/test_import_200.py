"""Import regression: one real clip, multi-selection and a 200-episode project."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from subprocess import run
from unittest.mock import patch
import database
import server

class ImportTests(unittest.TestCase):
    def test_single_real_video_import_without_output_prompt(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);video=root/"短剧 01.mp4"
            run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=blue:s=64x64:r=10:d=1","-f","lavfi","-i","sine=f=440:d=1","-c:v","mpeg4","-c:a","aac","-shortest",str(video)],check=True)
            with patch.object(database,"DATABASE",root/"test.db"),patch.object(server,"PROJECTS",root/"projects"):
                database.init()
                result=server.batch_import(server.ImportRequest(name="短剧",files=[str(video)],consent=False),authorization="Bearer "+server.TOKEN)
                self.assertEqual(result["count"],1)
                self.assertEqual(len(result["job_ids"]),1)
                self.assertTrue(Path(result["output_dir"]).is_dir())
                jobs=server.jobs(result["project_id"],authorization="Bearer "+server.TOKEN)
                self.assertEqual(jobs[0]["source_path"],str(video.resolve()))
                self.assertEqual(jobs[0]["id"],result["job_ids"][0])
                self.assertEqual(jobs[0]["consent"],0)
                self.assertEqual(jobs[0]["status"],"pending")
                self.assertTrue(video.exists())
    def test_folder_200_import_and_process_sequentially(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/"剧集";source.mkdir()
            for i in range(200,0,-1): (source/f"{i}.mp4").touch()
            (source/"not-media.txt").touch()
            streams={"streams":[{"codec_type":"video"},{"codec_type":"audio"}]}
            with patch.object(database,"DATABASE",root/"test.db"),patch.object(server,"probe",return_value=streams):
                database.init()
                result=server.batch_import(server.ImportRequest(name="剧集",folder=str(source),output_folder=str(root/"output"),mode="auto",consent=True),authorization="Bearer "+server.TOKEN)
                self.assertEqual(result["count"],200)
                self.assertEqual([e["episode"] for e in result["episodes"]],list(range(1,201)))
                self.assertEqual(len(set(result["job_ids"])),200)
                seen=[]
                async def fake(job,segments,report,save):
                    seen.append(job["episode"])
                    report("rendering",.95)
                    return {"output":"mocked"}
                try:
                    server.queue_state["paused"]=False
                    with patch.object(server,"process_job",fake):
                        asyncio.run(server.queue_loop(result["project_id"]))
                    self.assertEqual(seen,list(range(1,201)))
                    jobs=server.jobs(result["project_id"],authorization="Bearer "+server.TOKEN)
                    self.assertEqual(len(jobs),200)
                    self.assertTrue(all(j["status"]=="completed" for j in jobs))
                    self.assertEqual(len({j["output_path"] for j in jobs}),200)
                finally: server.queue_state["paused"]=False
    def test_multi_file_numeric_order_and_duplicate_input(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/"source";source.mkdir()
            paths=[source/"120.mp4",source/"2.mp4",source/"60.mp4"]
            for p in paths:p.touch()
            with patch.object(database,"DATABASE",root/"test.db"),patch.object(server,"probe",return_value={"streams":[{"codec_type":"video"},{"codec_type":"audio"}]}):
                database.init()
                result=server.batch_import(server.ImportRequest(name="Selection",files=[str(p) for p in paths+[paths[0]]],output_folder=str(root/"output"),consent=True),authorization="Bearer "+server.TOKEN)
                self.assertEqual([e["episode"] for e in result["episodes"]],[2,60,120])

    def test_runtime_and_consent_preflight_preserve_pending_job(self):
        from fastapi import HTTPException
        import voice_engines as v
        auth="Bearer "+server.TOKEN
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(database,"DATABASE",root/"studio.db"),patch.object(v,"installed",return_value=str(root)),patch.object(v,"ENGINES",root/"engines"):
                database.init()
                with database.connection() as db:
                    db.execute("INSERT INTO projects(id,name,source_dir,output_dir) VALUES ('p','P','','')")
                    db.execute("INSERT INTO jobs(id,project_id,source_path,tts_engine,consent) VALUES ('a','p','a.mp4','voxcpm',0)")
                with self.assertRaisesRegex(HTTPException,"permissions"):
                    asyncio.run(server.start_queue(auth,"p"))
                with self.assertRaisesRegex(HTTPException,"runtime is missing"):
                    asyncio.run(server.start_queue(auth,"p",True))
                with self.assertRaisesRegex(HTTPException,"runtime is missing"):
                    asyncio.run(server.retry("a",auth,True))
                with database.connection() as db:
                    self.assertEqual(tuple(db.execute("SELECT status,consent,progress FROM jobs WHERE id='a'").fetchone()),("pending",0,0))
                    db.execute("UPDATE jobs SET tts_engine='edge' WHERE id='a'")
                async def fake(job, segments, report, save):
                    self.assertEqual(job["consent"],1)
                    return {"output":"mock"}
                async def go():
                    await server.start_queue(auth,"p",True)
                    await server.queue_state["worker"]
                with patch.object(server,"process_job",fake):
                    asyncio.run(go())
                with database.connection() as db:
                    self.assertEqual(tuple(db.execute("SELECT status,consent FROM jobs WHERE id='a'").fetchone()),("completed",1))
