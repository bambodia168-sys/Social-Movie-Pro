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

def test_full_worker_protocol_reuses_process_and_releases(tmp_path):
    import shutil
    shutil.copyfile(Path(v.__file__).with_name("voxcpm_worker.py"),tmp_path/"voxcpm_worker.py")
    (tmp_path/"voxcpm.py").write_text(
        "class VoxCPM:\n"
        " def __init__(self, **kw):\n"
        "  self.tts_model=type('M',(),{'sample_rate':48000})()\n"
        "  print('startup log')\n"
        " def generate(self,**kw):\n"
        "  assert 'សួស្តី' in kw['text']\n"
        "  print('inference log')\n"
        "  return [0]*4800\n",encoding="utf-8")
    (tmp_path/"soundfile.py").write_text(
        "import wave\n"
        "def write(path,audio,rate):\n"
        " with wave.open(path,'wb') as f:\n"
        "  f.setparams((1,2,rate,0,'NONE','not compressed'))\n"
        "  f.writeframes(bytes([0,16])*len(audio))\n",encoding="utf-8")
    with patch.object(v,"installed",return_value=str(tmp_path)),patch.object(v,"runtime_path",return_value=Path(sys.executable)),patch.object(sys,"_MEIPASS",str(tmp_path),create=True):
        async def go():
            async with v.VoiceSession({"tts_engine":"voxcpm","device":"cpu"}) as session:
                await session.speak("សួស្តី",tmp_path/"a.wav","female")
                proc=session.proc
                await session.speak("សួស្តី",tmp_path/"b.wav","male")
                assert session.proc is proc
            assert proc.returncode is not None
        asyncio.run(go())
    assert v.duration(tmp_path/"a.wav")>0 and v.duration(tmp_path/"b.wav")>0
