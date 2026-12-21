"""Local speech stages and token-free online Edge TTS. Optional models load lazily."""
import asyncio
import os
import subprocess
from pathlib import Path
from config import FFMPEG, FFPROBE, MODELS
from audio_sync import run, normalize_segment, mix_timeline, duration, available_slot, TimingOverflow, MAX_SPEECH_SPEED, reflow_dialogue, trim_quiet_padding, require_audible_audio, normalize_source_timings, ADAPTIVE_SPEECH_SPEEDS, timing_groups, timing_blockers, EXPANDED_EARLY_SHIFT, EXPANDED_LATE_SHIFT, EXPANDED_GAP_EXTENSION

from voices import VOICES
from quality import validate_output
from model_manager import installed
from subtitles import export_srt
from dialogue_quality import translation_problem
from speaker_suggestions import casting_prefix
import hashlib
import json
from voice_engines import VoiceSession, cache_identity, preflight, VOICE_STYLES, short_neural_speech_limit

stage_devices = {}

def probe(path):
    import json
    return json.loads(run([FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", path]).stdout)

def extract(video, wav):
    Path(wav).parent.mkdir(parents=True, exist_ok=True)
    run([FFMPEG, "-y", "-i", video, "-vn", "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", wav])
    return wav

def separate(audio, workdir, device="cpu"):
    """Demucs two-stem output; no claim of perfect source separation."""
    import torch
    torch.hub.set_dir(str(MODELS/"torch"))
    from demucs.separate import main
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    main(["--two-stems=vocals", "-n", "htdemucs", "-d", device, "-o", str(workdir), str(audio)])
    stem = workdir / "htdemucs" / Path(audio).stem
    return stem / "vocals.wav", stem / "no_vocals.wav"

def transcribe(wav, model_size="medium", device="cpu"):
    from faster_whisper import WhisperModel
    model = WhisperModel(installed("whisper_small" if model_size=="small" else "whisper") or model_size, device=device, compute_type="int8", download_root=str(MODELS / "whisper"))
    parts, info = model.transcribe(str(wav), language="zh", vad_filter=True)
    return [{"start": float(s.start), "end": float(s.end), "chinese": s.text.strip()} for s in parts]

def translate(texts, model_name="facebook/nllb-200-distilled-600M", force_cpu=False):
    from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
    import torch
    model_name = installed("translation") or model_name
    tokenizer = AutoTokenizer.from_pretrained(model_name, src_lang="zho_Hans", cache_dir=str(MODELS))
    model = AutoModelForSeq2SeqLM.from_pretrained(model_name, cache_dir=str(MODELS))
    device="cuda" if torch.cuda.is_available() else "mps" if getattr(torch.backends,"mps",None) and torch.backends.mps.is_available() else "cpu"
    if force_cpu: device="cpu"
    try:
        model=model.to(device)
    except (RuntimeError,NotImplementedError):
        device="cpu"; model=model.to(device)
    stage_devices["translation"]=device
    results = []
    for i in range(0, len(texts), 8):
        batch = tokenizer(texts[i:i+8], return_tensors="pt", padding=True, truncation=True, max_length=512)
        def generate():
            with torch.inference_mode():
                return model.generate(**{k:v.to(device) for k,v in batch.items()}, forced_bos_token_id=tokenizer.convert_tokens_to_ids("khm_Khmr"), max_new_tokens=min(160, max(32, max(len(x) for x in texts[i:i+8])*5+24)), no_repeat_ngram_size=3, repetition_penalty=1.12).cpu()
        try: tokens=generate()
        except (RuntimeError,NotImplementedError):
            if device=="cpu": raise
            device="cpu"; model=model.to(device); stage_devices["translation"]=device
            tokens=generate()
        results.extend(tokenizer.batch_decode(tokens, skip_special_tokens=True))
    return results

async def speak(text, wav_path, voice_key="male", rate_boost=0, style="conversational"):
    import edge_tts
    preset = VOICES.get(voice_key, VOICES["male"])
    target = Path(wav_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    mp3 = target.with_suffix(".mp3")
    wav_tmp = target.with_suffix(".partial.wav")
    _,style_rate,style_pitch,style_volume=VOICE_STYLES[style]
    options=dict(rate=f"{int(preset['rate'].rstrip('%'))+rate_boost+style_rate:+d}%",pitch=f"{int(preset['pitch'].rstrip('Hz'))+style_pitch:+d}Hz")
    if style!="conversational": options["volume"]=f"{style_volume:+d}%"
    speech = edge_tts.Communicate(text, preset["voice"], **options)
    for attempt in range(3):
        try:
            await asyncio.wait_for(speech.save(str(mp3)), timeout=90)
            break
        except (Exception) as exc:
            if attempt == 2: raise
            await asyncio.sleep(2 ** attempt)
            speech = edge_tts.Communicate(text, preset["voice"], **options)
    await asyncio.to_thread(run, [FFMPEG, "-y", "-i", str(mp3), "-ar", "48000", "-ac", "2", str(wav_tmp)])
    if duration(wav_tmp) <= 0: raise ValueError("Empty speech audio")
    await asyncio.to_thread(require_audible_audio,wav_tmp)
    wav_tmp.replace(target)
    mp3.unlink(missing_ok=True)
    return str(target)

def video_encoding_options(source_codec, watermark, encoders, quality="source"):
    """Prefer lossless remux; LGPL-only bundles can encode MPEG-4 Part 2."""
    if quality=="source" and not watermark and source_codec in {"h264", "hevc", "mpeg4", "av1"}:
        return ["-c:v", "copy"]
    if "libx264" in encoders:
        return ["-c:v", "libx264", "-crf", {"source":"20","high":"17","standard":"23","compact":"28","mobile":"28"}[quality], "-preset", "medium", "-pix_fmt", "yuv420p"]
    return ["-c:v", "mpeg4", "-q:v", {"source":"3","high":"2","standard":"4","compact":"7","mobile":"7"}[quality], "-pix_fmt", "yuv420p"]

def render(video, mix_audio, output, watermark=None, opacity=1.0, x=.95, y=.05, scale=.15, subtitles=None, quality="source", audio_bitrate=192):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.stem + ".partial.mp4")
    if output.exists(): raise FileExistsError(f"Output already exists: {output}")
    args = [FFMPEG, "-y", "-i", str(video), "-i", str(mix_audio)]
    streams = probe(video)["streams"]
    video_stream = next(s for s in streams if s["codec_type"] == "video")
    encoders = run([FFMPEG, "-hide_banner", "-encoders"]).stdout
    encoding = video_encoding_options(video_stream.get("codec_name"), watermark, encoders, quality)
    mobile_filter = "scale=w='min(1280,iw)':h='min(1280,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2" if quality == "mobile" else None
    if watermark:
        if not 0 <= opacity <= 1:
            raise ValueError("Opacity must be between 0 and 1")
        args += ["-i", str(watermark)]
        if subtitles: args += ["-i",str(subtitles)]
        if not (0 <= x <= 1 and 0 <= y <= 1 and .01 <= scale <= 1): raise ValueError("Invalid watermark geometry")
        width=video_stream["width"]
        pixels=max(2, round(width*scale))
        graph = f"[2:v]scale={pixels}:-1,format=rgba,colorchannelmixer=aa={opacity}[wm];[0:v][wm]overlay=(W-w)*{x}:(H-h)*{y}"+(","+mobile_filter if mobile_filter else "")+"[v]"
        args += ["-filter_complex", graph, "-map", "[v]", "-map", "1:a"] + encoding
    else:
        if subtitles: args += ["-i",str(subtitles)]
        args += ["-map", "0:v:0", "-map", "1:a:0"] + (["-vf", mobile_filter] if mobile_filter else []) + encoding
    if subtitles: args += ["-map",f"{3 if watermark else 2}:s:0","-c:s","mov_text","-metadata:s:s:0","language=khm","-disposition:s:0","default"]
    args += ["-c:a", "aac", "-metadata:s:a:0","language=khm","-b:a", f"{audio_bitrate}k", "-af", "apad", "-t", str(duration(video)), "-movflags", "+faststart", str(temporary)]
    try:
        run(args)
        report = validate_output(video, temporary, probe)
        require_audible_audio(temporary)
        report["audio_non_silent"] = True
        # Hard-link is an atomic no-clobber publication on the same volume.
        os.link(temporary, output)
        output.with_suffix(".qc.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    finally:
        temporary.unlink(missing_ok=True)
    return str(output)

async def process_job(job, segments, report, save_segments=None):
    preflight(job, not segments)
    async with VoiceSession(job) as voice_session:
        return await _process_job(job, segments, report, save_segments, voice_session)

async def _process_job(job, segments, report, save_segments, voice_session):
    """Process one approved job. Needs preinstalled model weights / network for Edge TTS."""
    folder = Path(job["output_dir"]) / job["id"]
    folder.mkdir(parents=True, exist_ok=True)
    if not job.get("consent"): raise ValueError("Review model license and online TTS disclosure before processing")
    if Path(job["source_path"]).resolve() == Path(job["output_path"]).resolve(): raise ValueError("Cannot overwrite source")
    original = folder / "original.wav"
    report("extracting", 0.05)
    # Repeat extraction unless a validated checkpoint matches the source fingerprint.
    stat=Path(job["source_path"]).stat()
    fingerprint=f"{stat.st_size}:{stat.st_mtime_ns}"
    marker=folder/"source.json"
    cached=marker.exists() and marker.read_text(encoding="utf-8")==fingerprint
    if marker.exists() and not cached and segments:
        raise ValueError("Source file has changed; reimport as a new episode")
    # Validate saved dialogue before repeating expensive audio stages on retry.
    source_duration=await asyncio.to_thread(duration, job["source_path"])
    if segments:
        segments, issues=normalize_source_timings(segments, source_duration)
        if issues:
            return {"review_required": True, "segments": segments, "timing_issues": issues}
    if not cached or not original.exists():
        await asyncio.to_thread(extract, job["source_path"], original)
    
    report("separating", 0.15)
    device = "cpu"
    try:
        import torch
        if torch.cuda.is_available(): device = "cuda"
        elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available(): device = "mps"
    except ImportError: pass
    if job.get("device")=="cpu": device="cpu"
    stem=folder/"separated"/"htdemucs"/original.stem
    vocals,bg=stem/"vocals.wav",stem/"no_vocals.wav"
    def valid_audio(path):
        try: return path.is_file() and duration(path)>0
        except Exception: return False
    if not cached or not all(valid_audio(p) for p in (vocals,bg)):
        try:
            stage_devices["separation"]=device
            vocals, bg = await asyncio.to_thread(separate, original, folder / "separated", device)
        except (Exception, SystemExit):
            if device == "cpu": raise RuntimeError("Demucs separation failed")
            stage_devices["separation"]="cpu"
            vocals, bg = await asyncio.to_thread(separate, original, folder / "separated", "cpu")
        marker.write_text(fingerprint, encoding="utf-8")

    if not segments:
        report("transcribing", 0.30)
        stage_devices["transcription"]="cuda" if device=="cuda" else "cpu"
        try: segments = await asyncio.to_thread(transcribe, vocals, job.get("whisper_size","medium"), stage_devices["transcription"])
        except (RuntimeError,ValueError):
            if stage_devices["transcription"]=="cpu": raise
            stage_devices["transcription"]="cpu"
            segments=await asyncio.to_thread(transcribe,vocals,job.get("whisper_size","medium"),"cpu")
        if not segments:
            raise ValueError("No Chinese speech was detected. Check the source audio or import a subtitle file.")
        from speaker_suggestions import suggest
        report("detecting_voices", .42)
        segments=await asyncio.to_thread(suggest,vocals,segments,casting_prefix(job),lambda:report("detecting_voices",.42))
        report("translating", 0.47)
        translations = await asyncio.to_thread(translate, [x["chinese"] for x in segments], **({"force_cpu":True} if job.get("device")=="cpu" else {}))
        for s, kh in zip(segments, translations): s["khmer"] = kh
        if len(translations) != len(segments): raise ValueError("Translation engine returned an incomplete result")
        if save_segments: segments=save_segments(segments)
        segments, issues=normalize_source_timings(segments, source_duration)
        if issues:
            return {"review_required": True, "segments": segments, "timing_issues": issues}
        if job.get("mode") != "auto":
            return {"review_required": True, "segments": segments}
    if any(s.get("cast_origin")=="unassigned" and not s.get("approved") for s in segments):
        from speaker_suggestions import suggest
        report("detecting_voices", .42)
        segments=await asyncio.to_thread(suggest,vocals,segments,casting_prefix(job),lambda:report("detecting_voices",.42))
    if segments and any(not s.get("khmer", "").strip() for s in segments) and all(s.get("chinese", "").strip() for s in segments):
        report("translating", .47)
        translations=await asyncio.to_thread(translate,[s["chinese"] for s in segments], **({"force_cpu":True} if job.get("device")=="cpu" else {}))
        for s,kh in zip(segments,translations): s["khmer"]=s.get("khmer") or kh
        return {"review_required":True,"segments":segments}
    if not segments:
        raise ValueError("No dialogue available to dub")
    bad = [s for s in segments if translation_problem(s)]
    repair = [s for s in bad if s.get("chinese","").strip() and job.get("auto_timing", True)]
    if repair:
        report("repairing_translation", .48)
        fixed = await asyncio.to_thread(translate, [s["chinese"] for s in repair], **({"force_cpu":True} if job.get("device")=="cpu" else {}))
        for row, text in zip(repair, fixed):
            if not translation_problem(dict(row, khmer=text)):
                row["khmer"] = text
                row["approved"] = 0
    bad = [(i,s) for i,s in enumerate(segments) if translation_problem(s)]
    if bad:
        return {"review_required":True,"segments":segments,"timing_issues":[{"id":s.get("id"),"line":i+1,"kind":"translation","message":f"Line {i+1}: {translation_problem(s)} Replace the Khmer text before rendering."} for i,s in bad]}
    if job.get("mode") != "auto" and any(not s.get("approved") for s in segments):
        return {"review_required": True, "segments": segments}
    if any(not s.get("khmer", "").strip() for s in segments):
        raise ValueError("Untranslated segments must be reviewed before rendering")
    if job.get("tts_engine","edge")!="edge" or job.get("device")=="cpu":
        import gc
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available(): torch.cuda.empty_cache()
            if getattr(torch.backends,"mps",None) and torch.backends.mps.is_available(): torch.mps.empty_cache()
        except (ImportError,RuntimeError,AttributeError): pass
    def valid_voice(path):
        if not valid_audio(path): return False
        try: require_audible_audio(path)
        except (ValueError, OSError, subprocess.SubprocessError): return False
        return True
    clips = []
    timing_issues = []
    voice_issues = []
    export_segments = []
    prepared = []
    initially_aligned = {}
    actual_ends = {}
    for i, s in enumerate(segments):
        report("generating_voices", 0.50 + 0.30 * i / max(1, len(segments)))
        key=cache_identity(job,s.get("voice","male"),s["khmer"])
        wav = folder / "voices" / f"{key}.wav"
        if not valid_voice(wav):
            await voice_session.speak(s["khmer"], wav, s.get("voice", "male"))
        synced = folder / "aligned" / f"{i:06d}.wav"
        actual = await asyncio.to_thread(duration, wav)
        original_slot = s["end"] - s["start"]
        available = available_slot(segments, i, source_duration)
        async def trim_if_needed(path, length):
            if not job.get("auto_timing", False) or length <= available * MAX_SPEECH_SPEED:
                return path, length
            trimmed = await asyncio.to_thread(trim_quiet_padding, path, path.with_name(path.stem+"-quiet-v2.wav"))
            return trimmed, await asyncio.to_thread(duration, trimmed) if trimmed != path else length
        wav, actual = await trim_if_needed(wav, actual)
        # A runaway neural output must not be permanently trapped in the raw
        # cache or interpreted as genuine dialogue requiring huge time shifts.
        limit = short_neural_speech_limit(s["khmer"]) if voice_session.engine in ("voxcpm","gguf") else None
        if limit is not None and actual > limit:
            original_actual = actual
            best = None
            for take in (1, 2):
                candidate = folder / "voices" / f"{key}-compact-v1-{take}.wav"
                candidate_raw = candidate
                if not valid_voice(candidate):
                    await voice_session.speak(s["khmer"], candidate, s.get("voice","male"), compact_take=take)
                candidate_length = await asyncio.to_thread(duration, candidate)
                candidate, candidate_length = await trim_if_needed(candidate, candidate_length)
                if .18 <= candidate_length <= limit:
                    if best is None or candidate_length < best[1]: best = (candidate, candidate_length)
                else:
                    # Retain the original checkpoint, but do not cache a bad retry forever.
                    candidate_raw.unlink(missing_ok=True)
                    if candidate != candidate_raw: candidate.unlink(missing_ok=True)
                if best and best[1] <= available * MAX_SPEECH_SPEED:
                    break
            if best is None:
                voice_issues.append({"id":s.get("id"),"line":i+1,"kind":"voice_duration",
                    "message":f"Line {i+1}: Neural voice produced unexpectedly long speech ({original_actual:.2f}s) for a short Khmer phrase. Two same-voice regeneration attempts did not produce a plausible duration. No speech was cut. Check the cast voice and retry or edit the Khmer phrase."})
                continue
            wav, actual = best
        # Keep original timing when possible; borrow only the minimum safe gap
        # needed, with a small allowance for FFmpeg atempo rounding.
        slot = original_slot
        if actual / MAX_SPEECH_SPEED > original_slot:
            slot = min(available, max(original_slot, actual / MAX_SPEECH_SPEED + .035))
        # Try faster native speech before applying the capped tempo filter.
        if job.get("auto_timing", False) and voice_session.engine == "edge" and actual > available * MAX_SPEECH_SPEED:
            for boost in (20, 40):
                faster = folder / "voices" / f"{key}-rate{boost}.wav"
                if not valid_voice(faster):
                    await voice_session.speak(s["khmer"], faster, s.get("voice","male"), rate_boost=boost)
                candidate_duration = await asyncio.to_thread(duration, faster)
                faster, candidate_duration = await trim_if_needed(faster, candidate_duration)
                if candidate_duration < actual:
                    wav, actual = faster, candidate_duration
                if actual <= available * MAX_SPEECH_SPEED:
                    break
            slot = min(available, max(original_slot, actual / MAX_SPEECH_SPEED + .035))
        prepared.append((wav, actual, synced))
        try:
            await asyncio.to_thread(normalize_segment, wav, synced, slot)
        except TimingOverflow:
            # A rounding overflow may be resolved with the remaining safe gap.
            try:
                if available <= slot + .001: raise
                await asyncio.to_thread(normalize_segment, wav, synced, available)
                slot = available
            except TimingOverflow:
                timing_issues.append({"id": s.get("id"), "line": i+1,
                    "message": f"Line {i+1}: Khmer speech {actual:.2f}s, original slot {original_slot:.2f}s, safe available {available:.2f}s. Shorten the Khmer text or adjust the timestamps; normal audio tempo limit 1.30x."})
                continue
        clips.append((synced, s["start"]))
        actual_ends[i] = s["start"] + await asyncio.to_thread(duration, synced)
        export_segments.append(dict(s, end=min(source_duration, max(s["end"], actual_ends[i]))))
        initially_aligned[i] = (clips[-1], export_segments[-1])
    if voice_issues:
        # Do not render or run reflow with missing clips.
        return {"review_required":True,"segments":segments,"timing_issues":voice_issues}
    # In automatic mode also detect source overlaps or rounding overflow in an
    # otherwise successful first pass. Never let recovery overlap two voices.
    auto = job.get("auto_timing", False)
    if auto and not timing_issues:
        ordered = sorted(export_segments, key=lambda s: s["start"])
        if any(end > source_duration + .001 for end in actual_ends.values()) or any(a["end"] > b["start"] + .001 for a,b in zip(ordered, ordered[1:])):
            timing_issues.append({"message": "Overlapping dialogue needs alignment"})
    if timing_issues and auto:
        report("reflowing_timeline", 0.80)
        lengths = [item[1] for item in prepared]
        # Reflow independent groups separately. An impossible cue in one scene
        # no longer hides the successful recovery of another scene.
        recovered_all, subtitles_all, unresolved = {}, {}, []
        for group in timing_groups(segments):
            if all(i in initially_aligned for i in group):
                initial_rows = [initially_aligned[i][1] for i in group]
                if all(actual_ends[i] <= source_duration + .001 for i in group) and all(a["end"] <= b["start"] + .001 for a,b in zip(initial_rows, initial_rows[1:])):
                    recovered_all.update({i:initially_aligned[i][0] for i in group})
                    subtitles_all.update({i:initially_aligned[i][1] for i in group})
                    continue
            rows = [segments[i] for i in group]
            group_lengths = [lengths[i] for i in group]
            # Do not accelerate or move a group that already fits. The stricter
            # original policy is attempted before progressively wider recovery.
            policies = [(MAX_SPEECH_SPEED, {})] + [
                (cap, dict(early_shift=1.5, late_shift=2.0, gap_extension=2.5))
                for cap in ADAPTIVE_SPEECH_SPEEDS
            ] + [(ADAPTIVE_SPEECH_SPEEDS[-1], dict(
                early_shift=EXPANDED_EARLY_SHIFT, late_shift=EXPANDED_LATE_SHIFT,
                gap_extension=EXPANDED_GAP_EXTENSION))]
            measured_failures = set()
            for cap, policy in policies:
                plan = reflow_dialogue(rows, group_lengths, source_duration, **(
                    {} if cap == MAX_SPEECH_SPEED else dict(max_speed=cap, **policy)))
                if plan is None:
                    continue
                recovered, recovered_subtitles = {}, {}
                for local, (start, slot) in enumerate(plan):
                    i = group[local]
                    wav, actual, synced = prepared[i]
                    try:
                        if cap == MAX_SPEECH_SPEED:
                            await asyncio.to_thread(normalize_segment, wav, synced, slot)
                        else:
                            await asyncio.to_thread(normalize_segment, wav, synced, slot, max_speed=cap)
                        measured = await asyncio.to_thread(duration, synced)
                        if measured > slot + .001:
                            raise TimingOverflow("Audio alignment exceeds planned interval")
                    except TimingOverflow:
                        measured_failures.add(local)
                        break
                    recovered[i] = (synced, start)
                    recovered_subtitles[i] = dict(segments[i], start=start, end=min(source_duration, start+measured))
                else:
                    recovered_all.update(recovered)
                    subtitles_all.update(recovered_subtitles)
                    break
            else:
                blockers = timing_blockers(rows, group_lengths, source_duration)
                # An analytically feasible plan can still fail real FFmpeg
                # measurement. Report those actual failing clips, not all cues.
                blockers = blockers or sorted(measured_failures) or list(range(len(group)))
                for local in blockers:
                    i = group[local]
                    s = segments[i]
                    actual = lengths[i]
                    available = available_slot(segments, i, source_duration)
                    unresolved.append({"id":s.get("id"), "line":i+1,
                        "message":f"Line {i+1}: Khmer speech {actual:.2f}s; original slot {s['end']-s['start']:.2f}s; "
                                  f"local safe available {available:.2f}s. Requires at least {actual/ADAPTIVE_SPEECH_SPEEDS[-1]:.2f}s "
                                  "at the 1.75x tempo cap. Nearby dialogue or video boundaries prevent a complete fit. "
                                  "Shorten this translation or adjust the timing with adjacent lines visible. No dialogue has been removed."})
        timing_issues = sorted(unresolved, key=lambda issue:issue["line"])
        if not timing_issues:
            clips = [recovered_all[i] for i in range(len(segments))]
            export_segments = [subtitles_all[i] for i in range(len(segments))]
    if timing_issues:
        return {"review_required": True, "segments": segments, "timing_issues": timing_issues}

    await voice_session.close()
    report("mixing", 0.83)
    mixed = folder / "mixed.wav"
    await asyncio.to_thread(mix_timeline, bg, clips, mixed, float(job.get("bg_volume", 0.55)), bool(job.get("ducking")))
    report("rendering", 0.92)
    subtitle_file=None
    if job.get("subtitle_mode","khmer")=="khmer" and segments:
        subtitle_file=folder/"khmer.srt"
        subtitle_file.write_text(export_srt(export_segments),encoding="utf-8")
    final = await asyncio.to_thread(render, job["source_path"], mixed, job["output_path"], job.get("watermark"), job.get("wm_opacity",1), job.get("wm_x",.95), job.get("wm_y",.05), job.get("wm_scale",.15), subtitle_file, job.get("export_quality","source"), job.get("audio_bitrate",192))
    # Completion is committed by the scheduler after atomic publication.
    return {"output": final, "segments": segments}
