"""Optional local TTS runtimes. The desktop bundle never installs or executes downloads."""
import asyncio
import hashlib
import json
import os
import sys
from pathlib import Path

from config import ROOT, FFMPEG
from model_manager import installed
from voices import VOICES
from audio_sync import duration, run, require_audible_audio

PROFILES = {
    "standard": {"whisper_size": "medium", "device": "auto", "tts_engine": "edge"},
    "lite": {"whisper_size": "small", "device": "cpu", "tts_engine": "edge"},
    "balanced": {"whisper_size": "small", "device": "auto", "tts_engine": "gguf"},
    "professional": {"whisper_size": "medium", "device": "auto", "tts_engine": "voxcpm"},
}
ENGINES = ROOT / "engines"
GGUF_FILES = ("VoxCPM2-BaseLM-Q8_0.gguf", "VoxCPM2-Acoustic-F16.gguf")

def runtime_path(engine):
    if engine == "gguf":
        return ENGINES / "gguf" / ("voxcpm2-cli.exe" if os.name == "nt" else "voxcpm2-cli")
    return ENGINES / "voxcpm" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

def runtime_status():
    return {key: {"runtime_present": runtime_path(key).is_file(), "runtime_path": str(runtime_path(key)),
                  "weights_present": bool(installed(key))} for key in ("gguf", "voxcpm")}

def voice_seed(key):
    return int(hashlib.sha256(key.encode()).hexdigest()[:7], 16)

# Delivery is independent of the character identity and reference voice.
# Edge supports prosody only; neural engines receive descriptive acting directions.
VOICE_STYLES = {
    "conversational": ("natural conversational acting, expressive but restrained emotion, natural pauses", 0, 0, 0),
    "strong": ("confident forceful projection, firm articulation, emphatic but not shouting", 4, -2, 12),
    "weak": ("soft gentle subdued delivery, quiet controlled intensity, delicate phrasing", -8, 2, -18),
    "news": ("professional news reading, neutral precise diction, measured broadcast rhythm", -2, 0, 3),
    "storytelling": ("engaging storytelling, expressive intonation, warm measured narrative pacing", -6, 3, 0),
    "movie": ("cinematic dialogue acting, emotionally grounded natural dramatic expression, organic timing", 0, 0, 0),
    "announcement": ("clear public announcement, authoritative projection, deliberate distinct phrasing", -4, -2, 10),
    "broadcaster": ("polished broadcaster, confident energetic on-air delivery and clear enunciation", 6, 2, 6),
    "calm": ("calm reassuring voice, relaxed pace, gentle inflection", -10, -2, -6),
    "excited": ("enthusiastic lively expression, energetic animated cadence", 10, 5, 5),
    "serious": ("serious restrained delivery, steady deliberate rhythm and focused articulation", -5, -4, 0),
    "sad": ("soft melancholy emotion, slower introspective phrasing, restrained intensity", -9, -3, -10),
}
def delivery_style(job):
    value=job.get("voice_style","conversational")
    return value if value in VOICE_STYLES else "conversational"

def voice_prompt(text, key, style="conversational"):
    preset = VOICES[key]
    role = preset["label"].lower()
    gender = "adult male" if "Piseth" in preset["voice"] else "adult female"
    if key in ("boy","girl"): gender="male child" if key=="boy" else "female child"
    elif key in ("teen_male","teen_female"): gender="male teenager" if key=="teen_male" else "female teenager"
    elif key in ("grandfather","old_man","grandmother","old_lady"): gender="elderly man" if "Piseth" in preset["voice"] else "elderly woman"
    elif key in ("daughter","son","sister","brother"): gender="male, age unspecified" if "Piseth" in preset["voice"] else "female, age unspecified"
    elif key in ("neutral","crowd"): gender="neutral conversational style"
    if style=="conversational":
        # Preserve the prior default reference prompt and its cached identity.
        return f"(Native Cambodian Khmer, {role} voice, {gender}, natural conversational acting, warm realistic timbre, clear pronunciation, expressive but restrained emotion, natural pauses, no narration or singing){text.strip()}"
    direction=VOICE_STYLES[style][0]
    return f"(Native Cambodian Khmer, {role} voice, {gender}, {direction}, realistic timbre, clear pronunciation, spoken words only, no singing){text.strip()}"

def short_neural_speech_limit(text):
    """Conservative runaway detection, not a general speech-rate estimator."""
    import unicodedata
    units=sum(1 for c in text if not c.isspace() and unicodedata.category(c)[0] not in ("P","C"))
    # Only very short Khmer utterances: a 13-second single word is not normal.
    if not any("\u1780" <= c <= "\u17ff" for c in text) or not 1 <= units <= 12:
        return None
    return max(5.0, 2.0 + .65 * units)

def compact_voice_prompt(text, key, style, take):
    # Keep the same cast, style, reference and seed. Change only the delivery
    # instruction and sentence boundary, never the spoken words.
    prompt=voice_prompt(text,key,style)
    directive=("brief single utterance, finish immediately after the supplied words, no repetitions or extra words"
               if take==1 else "short clear phrase spoken once at a natural flowing pace, stop after the last word")
    boundary=prompt.index(")")
    prompt=prompt[:boundary]+", "+directive+prompt[boundary:]
    if prompt[-1] not in "។៕!?.,！？":
        prompt+="។"
    return prompt

def synthesis_steps(job):
    return 20 if job.get("voxcpm_steps")==20 else 10

def cache_identity(job, key, text):
    engine = job.get("tts_engine") or "edge"
    style=delivery_style(job)
    if engine == "edge":
        # Preserve all pre-upgrade Edge TTS voice checkpoints.
        data = [text, VOICES[key]]
        if style!="conversational": data.append(style)
    else:
        path = installed(engine)
        data = ["neural-v2-natural" if engine=="gguf" else "neural-v3-reference", engine, path, job.get("device","auto"), key, voice_prompt(text,key,style), voice_seed(key)]
        if engine=="voxcpm": data.append(synthesis_steps(job))
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()

def preflight(job, needs_transcription=True):
    engine=job.get("tts_engine","edge")
    if engine not in ("edge","gguf","voxcpm"): raise ValueError("Invalid TTS engine")
    if engine != "edge":
        if not installed(engine): raise RuntimeError("Download the selected neural voice model in Model Manager first.")
        if not runtime_path(engine).is_file(): raise RuntimeError(f"Voice weights are downloaded, but the {engine} runtime is missing. Open Settings > AI engine and performance for setup, or explicitly select Edge TTS (online) and apply it to the unfinished project. Expected runtime: {runtime_path(engine)}")
    size=job.get("whisper_size","medium")
    if size not in ("small","medium"): raise ValueError("Invalid transcription model")
    if needs_transcription and size=="small" and not installed("whisper_small"):
        raise RuntimeError("Download Faster Whisper Small in Model Manager for this profile.")

async def spawn_runtime(*args, **kwargs):
    if os.name=="nt" and getattr(sys,"frozen",False):
        import ctypes
        dll=ctypes.windll.kernel32.SetDllDirectoryW
        dll(None)
        try: return await asyncio.create_subprocess_exec(*args,**kwargs)
        finally: dll(str(sys._MEIPASS))
    return await asyncio.create_subprocess_exec(*args,**kwargs)

def isolated_runtime_env():
    """Do not let frozen-library or Python search paths shadow the user's venv."""
    env=dict(os.environ)
    for key in ("PYTHONPATH","PYTHONHOME","PYTHONSTARTUP","PYTHONUSERBASE",
                "LD_LIBRARY_PATH","DYLD_LIBRARY_PATH","DYLD_FALLBACK_LIBRARY_PATH",
                "DYLD_FRAMEWORK_PATH","DYLD_FALLBACK_FRAMEWORK_PATH"):
        env.pop(key,None)
    env.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_DATASETS_OFFLINE="1")
    return env

def isolated_python_args(python, *args):
    # -I also excludes the worker script directory (PyInstaller _internal)
    # and the user site; -X utf8 makes the JSON protocol portable.
    return (str(python),"-I","-X","utf8","-u",*map(str,args))

class VoiceSession:
    """Full model stays loaded for one episode only; GGUF runs a bounded CLI per line."""
    def __init__(self, job):
        self.job=job
        self.engine=job.get("tts_engine","edge")
        self.device=job.get("device","auto")
        self.style=delivery_style(job)
        self.proc=None

    async def __aenter__(self): return self
    async def __aexit__(self,*exc): await self.close()

    async def close(self):
        if self.proc is not None:
            if self.proc.returncode is None:
                try: self.proc.terminate()
                except ProcessLookupError: pass
                try: await asyncio.wait_for(self.proc.wait(),10)
                except asyncio.TimeoutError:
                    try: self.proc.kill()
                    except ProcessLookupError: pass
                    await self.proc.wait()
            self.proc=None

    async def speak(self,text,target,key,rate_boost=0,compact_take=0):
        if self.engine=="edge":
            from pipeline import speak
            if self.style!="conversational":
                return await speak(text,target,key,rate_boost=rate_boost,style=self.style)
            return await speak(text,target,key,rate_boost=rate_boost) if rate_boost else await speak(text,target,key)
        prompt=compact_voice_prompt(text,key,self.style,compact_take) if compact_take else voice_prompt(text,key,self.style)
        target=Path(target)
        target.parent.mkdir(parents=True,exist_ok=True)
        raw=target.with_suffix(".neural.wav")
        tmp=target.with_suffix(".partial.wav")
        model=installed(self.engine)
        if not model or not runtime_path(self.engine).is_file(): raise RuntimeError("Neural voice runtime or model missing")
        raw.unlink(missing_ok=True);tmp.unlink(missing_ok=True)
        try:
            if self.engine=="gguf":
                # auto uses the installed executable's compiled GPU backend.
                args=[str(runtime_path("gguf")), "-t", prompt, "-o", str(raw), "--seed", str(voice_seed(key))]
                if self.device=="cpu": args.append("--cpu")
                args.extend(str(Path(model)/f) for f in GGUF_FILES)
                proc=await spawn_runtime(*args,cwd=str(runtime_path("gguf").parent),stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL)
                try: await asyncio.wait_for(proc.wait(),600)
                finally:
                    if proc.returncode is None: proc.kill(); await proc.wait()
                if proc.returncode: raise RuntimeError(f"GGUF voice generation exited with code {proc.returncode}; try CPU or check runtime setup")
            else:
                if self.proc is None:
                    worker=Path(getattr(sys,"_MEIPASS",Path(__file__).parent))/"voxcpm_worker.py"
                    python=runtime_path("voxcpm")
                    self.proc=await spawn_runtime(*isolated_python_args(python,worker,model,self.device),
                        cwd=str(python.parent),stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.DEVNULL,env=isolated_runtime_env())
                anchor_id=hashlib.sha256(json.dumps(["reference-v1",model,self.device,key,voice_prompt("",key)]).encode()).hexdigest()
                anchor=ROOT/"voice-references"/(anchor_id+".wav")
                req=json.dumps({"text":prompt,"seed":voice_seed(key),"output":str(raw),
                    "steps":20 if compact_take else synthesis_steps(self.job), "reference":str(anchor),
                    "reference_text":voice_prompt("សួស្តី! ថ្ងៃនេះខ្ញុំសប្បាយចិត្តណាស់។ តើអ្នកសុខសប្បាយទេ?",key)},ensure_ascii=False)
                self.proc.stdin.write((req+"\n").encode("utf-8"))
                await self.proc.stdin.drain()
                try:
                    line=await asyncio.wait_for(self.proc.stdout.readline(),600)
                except asyncio.TimeoutError as exc:
                    await self.close()
                    raise RuntimeError("VoxCPM2 inference exceeded 10 minutes; try again with the fast profile or check available memory.") from exc
                if not line: raise RuntimeError("VoxCPM2 runtime exited. Check the Python environment and available memory.")
                result=json.loads(line.decode("utf-8"))
                if not result.get("ok"):
                    error = result.get("error","VoxCPM2 inference failed")
                    if "torchgen" in error or "No module named" in error:
                        raise RuntimeError(f"VoxCPM2 isolated Python runtime: {error}. Check the local runtime in Settings; model weights do not need to be downloaded again.")
                    raise RuntimeError(f"VoxCPM2 runtime: {error}")
            await asyncio.to_thread(run,[FFMPEG,"-y","-i",str(raw),"-ar","48000","-ac","2",str(tmp)])
            if await asyncio.to_thread(duration,tmp)<=0: raise RuntimeError("Neural engine returned empty audio")
            await asyncio.to_thread(require_audible_audio,tmp)
            tmp.replace(target)
            return str(target)
        finally:
            raw.unlink(missing_ok=True);tmp.unlink(missing_ok=True)
