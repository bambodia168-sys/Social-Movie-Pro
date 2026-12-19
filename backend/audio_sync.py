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

MAX_SPEECH_SPEED = 1.30
MAX_GAP_EXTENSION = 2.0

class TimingOverflow(ValueError):
    pass

def available_slot(segments, index, video_duration):
    """Borrow at most two seconds of trailing silence, never the next line."""
    row = segments[index]
    start, end = row["start"], row["end"]
    # Preserve existing intentional overlaps; never extend into another line.
    if any(i != index and other["start"] <= end and other["end"] > end
           for i, other in enumerate(segments)):
        return end - start
    next_start = min((other["start"] for i, other in enumerate(segments)
                      if i != index and other["start"] >= start), default=video_duration)
    return max(end-start, min(video_duration, next_start, end+MAX_GAP_EXTENSION)-start)

def normalize_segment(source, output, slot_seconds, max_speed=MAX_SPEECH_SPEED):
    if slot_seconds <= 0:
        raise ValueError("Subtitle interval must be positive")
    actual = duration(source)
    speed = actual / slot_seconds
    if speed > max_speed + 1e-6:
        raise TimingOverflow(f"Speech needs {speed:.2f}x compression (> {max_speed:.2f}x); manual review required")
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    filters = [f"atempo={max(1.0, speed):.6f}"] if speed > 1 else []
    filters.extend(["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo"])
    run([FFMPEG, "-y", "-i", source, "-af", ",".join(filters), "-acodec", "pcm_s16le", output])
    if duration(output) > slot_seconds + .02:
        Path(output).unlink(missing_ok=True)
        raise TimingOverflow("Aligned speech still exceeds its slot; manual review required")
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

def waveform(path, bins=320):
    """Peak envelope from decoded source audio, at a bounded sample rate."""
    import array
    import sys
    import math
    seconds=duration(path)
    count=max(1,min(640,int(bins)))
    process=subprocess.Popen([FFMPEG,"-v","error","-i",str(path),"-vn","-ac","1","-ar","2000","-f","s16le","pipe:1"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    peaks=[0]*count
    index=0
    span=max(1,math.ceil(seconds*2000/count))
    try:
        while chunk:=process.stdout.read(8192):
            samples=array.array("h",chunk)
            if sys.byteorder!="little": samples.byteswap()
            for sample in samples:
                bin_index=min(count-1,index//span)
                peaks[bin_index]=max(peaks[bin_index],abs(sample))
                index+=1
        if process.wait()!=0: raise ValueError("Could not decode source audio")
    finally:
        if process.poll() is None: process.kill(); process.wait()
        process.stdout.close()
    peak=max(peaks) or 1
    return {"duration":seconds,"peaks":[round(v/peak,3) for v in peaks]}
