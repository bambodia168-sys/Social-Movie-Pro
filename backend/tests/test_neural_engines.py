import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch
import pytest
import database
import server
import voice_engines as v
import model_manager as mm

AUTH="Bearer "+server.TOKEN

def test_legacy_jobs_and_explicit_profile_update(tmp_path):
    with patch.object(database,"DATABASE",tmp_path/"studio.db"):
        database.init()
        with database.connection() as db:
            db.execute("INSERT INTO projects(id,name,source_dir,output_dir) VALUES ('p','P','','')")
            db.execute("INSERT INTO jobs(id,project_id,source_path) VALUES ('a','p','a.mp4')")
            db.execute("INSERT INTO jobs(id,project_id,source_path,status) VALUES ('b','p','b.mp4','completed')")
        assert server.ai_defaults()["tts_engine"]=="edge"
        settings=server.AISettings(profile="balanced",tts_engine="gguf",whisper_size="small")
        first=asyncio.run(server.save_ai_settings(settings,authorization=AUTH))
        assert first["updated"]==0
        with database.connection() as db: assert db.execute("SELECT tts_engine FROM jobs WHERE id='a'").fetchone()[0]=="edge"
        second=asyncio.run(server.save_ai_settings(settings,"p",AUTH))
        assert second["updated"]==1
        with database.connection() as db:
            assert db.execute("SELECT tts_engine,whisper_size FROM jobs WHERE id='a'").fetchone()[:]==("gguf","small")
            assert db.execute("SELECT tts_engine FROM jobs WHERE id='b'").fetchone()[0]=="edge"
        assert server.ai_defaults()["tts_engine"]=="gguf"

def test_optional_weights_require_every_file(tmp_path):
    with patch.object(mm,"MODELS",tmp_path):
        folder=tmp_path/"weights";folder.mkdir()
        files={f:1 for f in mm.GGUF_FILES}
        mm.marker("gguf").write_text(json.dumps({"path":str(folder),"files":files}),encoding="utf-8")
        for f in files: (folder/f).write_bytes(b"x")
        assert mm.installed("gguf")==str(folder)
        (folder/next(iter(files))).unlink()
        assert mm.installed("gguf") is None

def test_no_silent_fallback_and_cache_keys(tmp_path):
    with patch.object(v,"installed",return_value=None),patch.object(v,"ENGINES",tmp_path):
        with pytest.raises(RuntimeError,match="Download"): v.preflight({"tts_engine":"voxcpm"})
        with pytest.raises(RuntimeError,match="Whisper Small"): v.preflight({"tts_engine":"edge","whisper_size":"small"})
        assert v.cache_identity({"tts_engine":"edge"},"male","សួស្តី") != v.cache_identity({"tts_engine":"gguf"},"male","សួស្តី")
        assert v.cache_identity({"tts_engine":"gguf","device":"cpu"},"male","សួស្តី") != v.cache_identity({"tts_engine":"gguf"},"male","សួស្តី")

def test_gguf_cli_passes_khmer_and_seed_and_normalizes(tmp_path):
    calls=[]
    class Proc:
        returncode=0
        async def wait(self): return 0
    async def spawn(*args,**kwargs):
        calls.append(args)
        output=Path(args[args.index("-o")+1])
        # Real WAV from FFmpeg in a fake inference subprocess.
        v.run([v.FFMPEG,"-y","-f","lavfi","-i","sine=frequency=440:duration=0.3",str(output)])
        return Proc()
    with patch.object(v,"installed",return_value=str(tmp_path)),patch.object(v,"runtime_path",return_value=Path(sys.executable)),patch.object(v,"spawn_runtime",spawn):
        target=tmp_path/"line.wav"
        async def go():
            async with v.VoiceSession({"tts_engine":"gguf","device":"cpu"}) as session:
                await session.speak("សួស្តី",target,"female")
        asyncio.run(go())
        assert v.duration(target)>0
        assert "--cpu" in calls[0] and "សួស្តី" in calls[0][calls[0].index("-t")+1]
        assert "--seed" in calls[0] and all(any(f in arg for arg in calls[0]) for f in v.GGUF_FILES)
        assert not (tmp_path/"line.neural.wav").exists()

@pytest.mark.parametrize("legacy",[False,True])
def test_full_worker_protocol_reuses_process_and_releases(tmp_path,legacy):
    import shutil, venv, subprocess
    shutil.copyfile(Path(v.__file__).with_name("voxcpm_worker.py"),tmp_path/"voxcpm_worker.py")
    # A frozen bundle may carry partial modules next to the worker: those
    # must not shadow the actual runtime packages.
    (tmp_path/"voxcpm.py").write_text("raise RuntimeError('bundled module leaked')",encoding="utf-8")
    (tmp_path/"torchgen").mkdir()
    (tmp_path/"torchgen"/"__init__.py").write_text("",encoding="utf-8")
    venv.EnvBuilder(with_pip=False).create(tmp_path/"venv")
    python=tmp_path/"venv"/("Scripts/python.exe" if sys.platform=="win32" else "bin/python")
    site=Path(subprocess.check_output([str(python),"-I","-c","import sysconfig; print(sysconfig.get_path('purelib'))"],text=True).strip())
    (site/"torchgen").mkdir()
    (site/"torchgen"/"__init__.py").write_text("",encoding="utf-8")
    (site/"torchgen"/"native_aot_decl.py").write_text("RUNTIME = True",encoding="utf-8")
    # Model the upstream 2.0.3 forwarding wrapper, plus the modern API.
    signature = ("text, normalize, denoise, cfg_value, inference_timesteps"
                 if legacy else "text, normalize, denoise, cfg_value, inference_timesteps, seed")
    seed_check = ("  import torch, numpy; assert torch.last_seed==numpy.random.last_seed and torch.last_seed is not None\n"
                  if legacy else "  assert isinstance(seed,int)\n")
    (site/"torch.py").write_text("last_seed=None\ndef manual_seed(seed):\n global last_seed; last_seed=seed\n",encoding="utf-8")
    (site/"numpy.py").write_text("class Random:\n last_seed=None\n def seed(self,value): self.last_seed=value\nrandom=Random()\n",encoding="utf-8")
    (site/"voxcpm.py").write_text(
        "from torchgen.native_aot_decl import RUNTIME\n"
        "assert RUNTIME\n"
        "class VoxCPM:\n"
        " def __init__(self, **kw):\n"
        "  self.tts_model=type('M',(),{'sample_rate':48000})()\n"
        "  print('startup log')\n"
        " def generate(self,*args,**kw): return self._generate(*args,**kw)\n"
        f" def _generate(self,{signature}):\n"
        "  assert 'សួស្តី' in text\n"
        "  assert cfg_value==2.0 and inference_timesteps==10\n"
        +seed_check+
        "  print('inference log')\n"
        "  return [0]*4800\n",encoding="utf-8")
    (site/"soundfile.py").write_text(
        "import wave\n"
        "def write(path,audio,rate):\n"
        " with wave.open(path,'wb') as f:\n"
        "  f.setparams((1,2,rate,0,'NONE','not compressed'))\n"
        "  f.writeframes(bytes([0,16])*len(audio))\n",encoding="utf-8")
    with patch.object(v,"installed",return_value=str(tmp_path)),patch.object(v,"runtime_path",return_value=python),patch.object(sys,"_MEIPASS",str(tmp_path),create=True),patch.dict(v.os.environ,{"PYTHONPATH":str(tmp_path)}):
        async def go():
            async with v.VoiceSession({"tts_engine":"voxcpm","device":"cpu"}) as session:
                await session.speak("សួស្តី",tmp_path/"a.wav","female")
                proc=session.proc
                await session.speak("សួស្តី",tmp_path/"b.wav","male")
                assert session.proc is proc
            assert proc.returncode is not None
        asyncio.run(go())
    assert v.duration(tmp_path/"a.wav")>0 and v.duration(tmp_path/"b.wav")>0


def test_neural_redub_preserves_completed_episode_and_manual_cast(tmp_path):
    source=tmp_path/"source.mp4"
    source.write_bytes(b"original")
    output=tmp_path/"original_KH.mp4"
    output.write_bytes(b"finished export")
    with patch.object(database,"DATABASE",tmp_path/"studio.db"),patch.object(server,"preflight") as check:
        database.init()
        with database.connection() as db:
            db.execute("INSERT INTO projects(id,name,source_dir,output_dir) VALUES ('p','P','',?)",(str(tmp_path),))
            db.execute("INSERT INTO jobs(id,project_id,source_path,output_path,status,stage,progress,tts_engine) VALUES ('old','p',?,?,'completed','completed',1,'edge')",(str(source),str(output)))
            db.execute("INSERT INTO segments(id,job_id,start,end,khmer,chinese,speaker,voice,approved,cast_origin) VALUES ('line','old',0,1,'សួស្តី','你好','Mother','mother',1,'manual')")
        result=asyncio.run(server.neural_redub("old",server.NeuralRedub(consent=True,voice_style="movie"),AUTH))
        check.assert_called_once()
        assert check.call_args.args[0]["tts_engine"]=="voxcpm"
        assert result["output_path"]!=str(output)
        assert output.read_bytes()==b"finished export"
        with database.connection() as db:
            old=db.execute("SELECT * FROM jobs WHERE id='old'").fetchone()
            new=db.execute("SELECT * FROM jobs WHERE id=?",(result["job_id"],)).fetchone()
            line=db.execute("SELECT * FROM segments WHERE job_id=?",(result["job_id"],)).fetchone()
            assert old["status"]=="completed" and old["tts_engine"]=="edge"
            assert new["status"]=="pending" and new["tts_engine"]=="voxcpm" and new["voice_style"]=="movie"
            assert line["id"]!="line" and line["speaker"]=="Mother" and line["voice"]=="mother" and line["approved"]==1


def test_neural_prompt_does_not_invent_character_identity():
    assert v.voice_prompt("សួស្តី","mother").endswith("សួស្តី")
    assert "mother voice" in v.voice_prompt("សួស្តី","mother")
    assert v.voice_prompt("សួស្តី","mother")!=v.voice_prompt("សួស្តី","father")


def test_preview_engine_override_is_explicit_and_does_not_change_job(tmp_path):
    used=[]
    class FakeSession:
        def __init__(self,settings): used.append((settings["tts_engine"],settings["voice_style"]))
        async def __aenter__(self): return self
        async def __aexit__(self,*args): pass
        async def speak(self,text,target,key): target.write_bytes(b"fake audio")
    (tmp_path/"previews").mkdir()
    with patch.object(database,"DATABASE",tmp_path/"studio.db"),patch.object(server,"ROOT",tmp_path),patch.object(server,"preflight"),patch.object(server,"VoiceSession",FakeSession):
        database.init()
        with database.connection() as db:
            db.execute("INSERT INTO projects(id,name,source_dir,output_dir) VALUES ('p','P','','')")
            db.execute("INSERT INTO jobs(id,project_id,source_path,tts_engine) VALUES ('old','p','source.mp4','edge')")
        req=server.VoicePreview(text="សួស្តី",voice="female",consent=True,job_id="old",tts_engine="voxcpm",voice_style="storytelling")
        result=asyncio.run(server.preview_voice(req,AUTH))
        assert result["engine"]=="voxcpm" and used==[("voxcpm","storytelling")]
        with database.connection() as db:
            assert db.execute("SELECT tts_engine FROM jobs WHERE id='old'").fetchone()[0]=="edge"


def test_background_preview_poll_and_cancel():
    async def go():
        async def result(payload,reserved=False):
            assert reserved
            await asyncio.sleep(.01)
            return {"audio":"data:audio/wav;base64,ABCD","engine":"voxcpm"}
        payload=server.VoicePreview(text="សួស្តី",voice="female",consent=True)
        with patch.object(server,"generate_preview",result):
            started=await server.start_preview(payload,AUTH)
            pid=started["id"]
            assert (await server.preview_status(pid,AUTH))["status"]=="generating"
            await server.preview_tasks[pid]["task"]
            assert (await server.preview_status(pid,AUTH))["status"]=="completed"
            assert "voice-preview" not in server.active
            second=await server.start_preview(payload,AUTH)
            assert (await server.cancel_preview(second["id"],AUTH))["status"]=="cancelled"
            assert "voice-preview" not in server.active
        server.preview_tasks.clear()
    asyncio.run(go())


def test_permissions_persist_and_can_be_revoked(tmp_path):
    with patch.object(database,"DATABASE",tmp_path/"studio.db"):
        database.init()
        assert server.get_permissions(AUTH)=={"accepted":None}
        assert server.save_permissions(server.Permissions(accepted=True),AUTH)=={"accepted":True}
        database.init()
        assert server.get_permissions(AUTH)=={"accepted":True}
        server.save_permissions(server.Permissions(accepted=False),AUTH)
        assert server.get_permissions(AUTH)=={"accepted":False}
        with database.connection() as db:
            with pytest.raises(server.HTTPException,match="400"):
                server.check_start(db,[],False)


def test_delivery_style_cache_and_episode_preference(tmp_path):
    assert "cinematic dialogue" in v.voice_prompt("សួស្តី","female","movie")
    assert v.cache_identity({"tts_engine":"edge"},"female","សួស្តី")==v.cache_identity({"tts_engine":"edge","voice_style":"conversational"},"female","សួស្តី")
    assert v.cache_identity({"tts_engine":"edge","voice_style":"strong"},"female","សួស្តី")!=v.cache_identity({"tts_engine":"edge","voice_style":"weak"},"female","សួស្តី")
    with patch.object(database,"DATABASE",tmp_path/"studio.db"):
        database.init()
        with database.connection() as db:
            db.execute("INSERT INTO projects(id,name,source_dir,output_dir) VALUES ('p','P','','')")
            db.execute("INSERT INTO jobs(id,project_id,source_path) VALUES ('j','p','source.mp4')")
        assert server.set_voice_style("j",server.DeliveryStyle(voice_style="movie"),AUTH)=={"voice_style":"movie"}
        with database.connection() as db:
            assert db.execute("SELECT voice_style FROM jobs WHERE id='j'").fetchone()[0]=="movie"
