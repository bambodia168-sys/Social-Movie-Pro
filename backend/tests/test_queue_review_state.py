"""Queue review holds are not errors and must never bypass review."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
import database
import server


class QueueReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        p=patch.object(database,"DATABASE",Path(self.temp.name)/"queue.db")
        p.start()
        self.addCleanup(p.stop)
        database.init()
        with database.connection() as db:
            for pid in ("p","other"):
                db.execute("INSERT INTO projects (id,name,source_dir,output_dir) VALUES (?,?,?,?)",(pid,pid,"",""))
            db.execute("INSERT INTO jobs (id,project_id,source_path,mode,consent,status,stage,progress,error) VALUES ('review','p','source.mp4','auto',1,'awaiting_review','timing_review',.8,'1 line needs review')")
            db.execute("INSERT INTO jobs (id,project_id,source_path,mode,consent,status,stage) VALUES ('ready','other','other.mp4','auto',1,'pending','pending')")
        self.auth="Bearer "+server.TOKEN

    def test_start_and_resume_review_hold_do_not_launch_worker(self):
        with patch.dict(server.queue_state,paused=True,worker=None), patch.object(server,"models_busy",return_value=False), patch.object(server,"check_start") as check:
            self.assertEqual(asyncio.run(server.start_queue(self.auth,"p")),{"status":"review_required","job_id":"review"})
            self.assertEqual(asyncio.run(server.resume_queue(self.auth,"p")),{"status":"review_required","job_id":"review"})
            check.assert_not_called()
            self.assertIsNone(server.queue_state["worker"])
            self.assertTrue(server.queue_state["paused"])
        with database.connection() as db:
            row=db.execute("SELECT status,stage,progress,error FROM jobs WHERE id='review'").fetchone()
            self.assertEqual(tuple(row),("awaiting_review","timing_review",.8,"1 line needs review"))

    def test_empty_project_is_idle(self):
        with patch.dict(server.queue_state,paused=False,worker=None), patch.object(server,"models_busy",return_value=False):
            self.assertEqual(asyncio.run(server.resume_queue(self.auth,"missing")),{"status":"idle"})

    def test_ready_episode_starts_without_requeueing_review(self):
        async def run():
            with patch.dict(server.queue_state,paused=True,worker=None), patch.object(server,"models_busy",return_value=False), patch.object(server,"check_start") as check, patch.object(server,"queue_loop",new_callable=AsyncMock) as loop:
                self.assertEqual(await server.resume_queue(self.auth,"other"),{"status":"started"})
                await server.queue_state["worker"]
                loop.assert_awaited_once_with("other",{"ready"})
                self.assertEqual([r["id"] for r in check.call_args.args[1]],["ready"])
                self.assertFalse(server.queue_state["paused"])
        asyncio.run(run())
