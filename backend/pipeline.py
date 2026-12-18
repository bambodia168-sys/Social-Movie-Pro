"""Local speech stages and token-free online Edge TTS. Optional models load lazily."""
import asyncio
import os
import subprocess
from pathlib import Path
from config import FFMPEG, FFPROBE, MODELS
from audio_sync import run, normalize_segment, mix_timeline, duration

VOICES = {
 "male": {"voice": "km-KH-PisethNeural", "pitch": "-4Hz", "rate": "+0%"},
 "female": {"voice": "km-KH-SreymomNeural", "pitch": "+2Hz", "rate": "+0%"},
 "supporting_male": {"voice": "km-KH-PisethNeural", "pitch": "+6Hz", "rate": "+5%"},
 "extra_female": {"voice": "km-KH-SreymomNeural", "pitch": "+12Hz", "rate": "+8%"},
}

def probe(path):
    import json
    return json.loads(run([FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", path]).stdout)

def extract(video, wav):
    Path(wav).parent.mkdir(parents=True, exist_ok=True)
    run([FFMPEG, "-y", "-i", video, "-vn", "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", wav])
    return wav

def separate(audio, workdir, device="cpu"):
    """Demucs two-stem output; no claim of perfect source separation."""
    from demucs.separate import main
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    main(["--two-stems=vocals", "-n", "htdemucs", "-d", device, "-o", str(workdir), str(audio)])
    stem = workdir / "htdemucs" / Path(audio).stem
    return stem / "vocals.wav", stem / "no_vocals.wav"

def transcribe(wav, model_size="medium", device="cpu"):
    from faster_whisper import WhisperModel
    model = WhisperModel(model_size, device=device, compute_type="int8", download_root=str(MODELS / "whisper"))
    parts, info = model.transcribe(str(wav), language="zh", vad_filter=True)
    return [{"start": float(s.start), "end": float(s.end), "chinese": s.text.strip()} for s in parts]

def translate(texts, model_name="facebook/nllb-200-distilled-600M"):
    from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
    import torch
    tokenizer = AutoTokenizer.from_pretrained(model_name, src_lang="zho_Hans", cache_dir=str(MODELS))
    model = AutoModelForSeq2SeqLM.from_pretrained(model_name, cache_dir=str(MODELS))
    results = []
    for i in range(0, len(texts), 8):
        batch = tokenizer(texts[i:i+8], return_tensors="pt", padding=True, truncation=True, max_length=512)
        with torch.inference_mode():
            tokens = model.generate(**batch, forced_bos_token_id=tokenizer.convert_tokens_to_ids("khm_Khmr"), max_new_tokens=256)
        results.extend(tokenizer.batch_decode(tokens, skip_special_tokens=True))
    return results

async def speak(text, wav_path, voice_key="male"):
    import edge_tts
    preset = VOICES.get(voice_key, VOICES["male"])
    target = Path(wav_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    mp3 = target.with_suffix(".mp3")
    speech = edge_tts.Communicate(text, preset["voice"], rate=preset["rate"], pitch=preset["pitch"])
    await speech.save(str(mp3))
    run([FFMPEG, "-y", "-i", str(mp3), "-ar", "48000", "-ac", "2", str(target)])
    return str(target)

def render(video, mix_audio, output, watermark=None, opacity=1.0):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    args = [FFMPEG, "-y", "-i", str(video), "-i", str(mix_audio)]
    if watermark:
        if not 0 <= opacity <= 1:
            raise ValueError("Opacity must be between 0 and 1")
        args += ["-i", str(watermark)]
        graph = f"[2:v]format=rgba,colorchannelmixer=aa={opacity}[wm];[0:v][wm]overlay=W-w-24:24[v]"
        args += ["-filter_complex", graph, "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-crf", "20", "-preset", "medium"]
    else:
        args += ["-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy"]
    args += ["-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(output)]
    run(args)
    return str(output)

async def process_job(job, segments, report):
    """Process one approved job. Needs preinstalled model weights / network for Edge TTS."""
    folder = Path(job["output_dir"]) / job["id"]
    folder.mkdir(parents=True, exist_ok=True)
    original = folder / "original.wav"
    report("extracting", 0.05)
    await asyncio.to_thread(extract, job["source_path"], original)
    report("separating", 0.15)
    device = "cpu"
    try:
        import torch
        if torch.cuda.is_available(): device = "cuda"
        elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available(): device = "mps"
    except ImportError: pass
    try:
        vocals, bg = await asyncio.to_thread(separate, original, folder / "separated", device)
    except Exception:
        if device == "cpu": raise
        vocals, bg = await asyncio.to_thread(separate, original, folder / "separated", "cpu")
    if not segments:
        report("transcribing", 0.30)
        segments = await asyncio.to_thread(transcribe, vocals, "medium", "cuda" if device == "cuda" else "cpu")
        report("translating", 0.47)
        translations = await asyncio.to_thread(translate, [x["chinese"] for x in segments])
        for s, kh in zip(segments, translations): s["khmer"] = kh
        return {"review_required": True, "segments": segments}
    if any(not s.get("khmer", "").strip() for s in segments):
        raise ValueError("Untranslated segments must be reviewed before rendering")
    clips = []
    for i, s in enumerate(segments):
        report("generating_voices", 0.50 + 0.30 * i / max(1, len(segments)))
        wav = folder / "voices" / f"{i:06d}.wav"
        if not wav.exists():
            await speak(s["khmer"], wav, s.get("voice", "male"))
        synced = folder / "aligned" / f"{i:06d}.wav"
        await asyncio.to_thread(normalize_segment, wav, synced, s["end"] - s["start"])
        clips.append((synced, s["start"]))
    report("mixing", 0.83)
    mixed = folder / "mixed.wav"
    await asyncio.to_thread(mix_timeline, bg, clips, mixed, float(job.get("bg_volume", 0.55)))
    report("rendering", 0.92)
    final = await asyncio.to_thread(render, job["source_path"], mixed, job["output_path"], job.get("watermark"))
    report("completed", 1.0)
    return {"output": final}
