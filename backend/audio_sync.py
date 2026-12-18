"""Precise timeline layout without silently truncating translated dialogue."""
import json
import subprocess
from pathlib import Path
from config import FFMPEG, FFPROBE

def run(command):
    return subprocess.run([str(x) for x in command], check=True, capture_output=True, text=True)

def duration(path):
    output = run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "json", path]).stdout
    return float(json.loads(output)["format"]["duration"])

def normalize_segment(source, output, slot_seconds, max_speed=1.30):
    if slot_seconds <= 0:
        raise ValueError("Subtitle interval must be positive")
    actual = duration(source)
    speed = actual / slot_seconds
    if speed > max_speed + 1e-6:
        raise ValueError(f"Speech needs {speed:.2f}x compression (> {max_speed:.2f}x); manual review required")
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    filters = [f"atempo={max(1.0, speed):.6f}"] if speed > 1 else []
    filters.extend(["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo"])
    run([FFMPEG, "-y", "-i", source, "-af", ",".join(filters), "-acodec", "pcm_s16le", output])
    if duration(output) > slot_seconds + .02:
        Path(output).unlink(missing_ok=True)
        raise ValueError("Aligned speech still exceeds its slot; manual review required")
    return output

def mix_timeline(background, clips, output, bg_volume=0.55, ducking=False):
    """clips: [(wav_path, start_in_seconds)]; mix in chunks via intermediate tracks."""
    if not 0 <= bg_volume <= 1:
        raise ValueError("Background volume outside 0..1")
    output = str(output)
    if not clips:
        run([FFMPEG, "-y", "-i", background, "-af", f"volume={bg_volume}", output])
        return output
    import tempfile
    with tempfile.TemporaryDirectory() as scratch:
        layered = []
        for block_start in range(0, len(clips), 24):
            block = clips[block_start:block_start + 24]
            inputs = []
            filters = []
            labels = []
            for i, (path, start) in enumerate(block):
                if start < 0:
                    raise ValueError("Negative clip offset")
                inputs += ["-i", str(path)]
                delay = round(start * 1000)
                filters.append(f"[{i}:a]aresample=48000,adelay={delay}|{delay}[a{i}]")
                labels.append(f"[a{i}]")
            intermediate = str(Path(scratch) / f"layer_{block_start}.wav")
            chain = ";".join(filters + ["".join(labels) + f"amix=inputs={len(block)}:duration=longest:normalize=0,alimiter=limit=0.95[m]"])
            run([FFMPEG, "-y", *inputs, "-filter_complex", chain, "-map", "[m]", "-ac", "2", intermediate])
            layered.append(intermediate)
        sources = ["-i", str(background)]
        for wav in layered:
            sources += ["-i", wav]
        if ducking:
            dialogue="".join(f"[{i}:a]" for i in range(1,len(layered)+1))
            labels=f"{dialogue}amix=inputs={len(layered)}:duration=longest:normalize=0,apad=whole_dur={duration(background)},asplit=2[side][voice];[0:a]volume={bg_volume}[bg];[bg][side]sidechaincompress=threshold=0.025:ratio=6:attack=20:release=250[duck];[duck][voice]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[m]"
        else:
            labels = "[0:a]volume=" + str(bg_volume) + "[bg];" + "[bg]" + "".join(f"[{i}:a]" for i in range(1, len(layered) + 1))
            labels += f"amix=inputs={len(layered)+1}:duration=first:normalize=0,alimiter=limit=0.95[m]"
        run([FFMPEG, "-y", *sources, "-filter_complex", labels, "-map", "[m]", "-ac", "2", output])
    return output
