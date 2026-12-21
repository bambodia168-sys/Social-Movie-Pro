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

def require_audible_audio(path):
    """Reject digital silence from a generated voice or final audio track."""
    import re
    result=run([FFMPEG, "-hide_banner", "-i", path, "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-"])
    match=re.search(r"max_volume:\s*(-?[\d.]+|-inf) dB",result.stderr)
    if not match or float(match.group(1)) <= -80:
        raise ValueError("Generated audio is silent or unreadable; check the voice engine.")

MAX_SPEECH_SPEED = 1.30
# Only automatic recovery may use these elevated pitch-preserving tempo caps.
ADAPTIVE_SPEECH_SPEEDS = (1.45, 1.60, 1.75)
MAX_GAP_EXTENSION = 2.0

class TimingOverflow(ValueError):
    pass

# Speech timestamps can extend slightly beyond decoded media boundaries.
# Correct only small, overlapping excursions; larger or empty cues require review.
SOURCE_BOUNDARY_TOLERANCE = .5

def normalize_source_timings(segments, video_duration):
    import math
    if not math.isfinite(video_duration) or video_duration <= 0:
        raise ValueError("Could not determine a positive source video duration")
    normalized, issues = [], []
    for index, row in enumerate(segments, 1):
        original = dict(row)
        start, end = row["start"], row["end"]
        valid = math.isfinite(start) and math.isfinite(end) and end > start
        if valid and 0 <= start < end <= video_duration:
            normalized.append(original)
            continue
        if (valid and start >= -SOURCE_BOUNDARY_TOLERANCE
                and end <= video_duration + SOURCE_BOUNDARY_TOLERANCE
                and min(video_duration, end) - max(0., start) >= .05):
            normalized.append(dict(original, start=max(0., start), end=min(video_duration, end)))
            continue
        normalized.append(original)
        issues.append({"id": row.get("id"), "line": index, "kind": "source_timing",
            "message": f"Line {index}: Subtitle timing falls outside the video or is invalid "
                       f"({start:.3f}s–{end:.3f}s; source duration {video_duration:.3f}s). "
                       "Set a positive interval within the source duration, then save and retry."})
    return normalized, issues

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
    # Leave a small rounding margin when acceleration is needed. Never
    # exceed the cap, even on very short clips.
    if speed > 1:
        speed = min(max_speed, actual / max(slot_seconds - .025, slot_seconds * .97))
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

# Reflow is a second pass only; ordinary clips keep their original positions.
MAX_EARLY_SHIFT = 0.85
MAX_LATE_SHIFT = 1.5
ALIGN_HEADROOM = .04
# Last-resort expanded window: bounded drift, never higher tempo or a longer picture.
EXPANDED_EARLY_SHIFT = 2.5
EXPANDED_LATE_SHIFT = 2.5
EXPANDED_GAP_EXTENSION = 4.0

def reflow_dialogue(segments, lengths, video_duration, *, max_speed=MAX_SPEECH_SPEED, early_shift=MAX_EARLY_SHIFT, late_shift=MAX_LATE_SHIFT, gap_extension=MAX_GAP_EXTENSION):
    """Find a bounded, ordered, nonoverlapping layout for all spoken clips.

    The minimum length includes headroom for atempo's sample rounding. Never
    extend the picture or alter the user-authored source timestamps. Return
    None if no complete layout exists with these bounds.
    """
    import math
    if len(segments) != len(lengths) or not math.isfinite(video_duration) or video_duration <= 0:
        raise ValueError("Invalid timing inputs")
    if not segments:
        return []
    if any(not math.isfinite(d) or d <= 0 for d in lengths):
        raise ValueError("Invalid speech duration")
    order = sorted(range(len(segments)), key=lambda i: (segments[i]["start"], i))
    least = [min(d, d / max_speed + ALIGN_HEADROOM) for d in lengths]
    earliest = [max(0., s["start"] - early_shift) for s in segments]
    latest_end = [min(video_duration, s["end"] + gap_extension) for s in segments]
    latest_start = [0.] * len(segments)
    boundary = video_duration
    for i in reversed(order):
        latest_start[i] = min(segments[i]["start"] + late_shift,
                              latest_end[i] - least[i], boundary - least[i])
        if latest_start[i] < earliest[i] - 1e-8:
            return None
        boundary = latest_start[i]
    starts = [0.] * len(segments)
    cursor = 0.
    for i in order:
        starts[i] = max(cursor, earliest[i], min(segments[i]["start"], latest_start[i]))
        if starts[i] > latest_start[i] + 1e-8:
            return None
        cursor = starts[i] + least[i]
    result = [None] * len(segments)
    for pos, i in enumerate(order):
        boundary = starts[order[pos+1]] if pos+1 < len(order) else video_duration
        slot = min(latest_end[i]-starts[i], boundary-starts[i])
        if slot < least[i] - 1e-8:
            return None
        result[i] = (starts[i], slot)
    return result

def trim_digital_padding(source, output, *, quiet_peak=2, quiet_rms=None, guard_seconds=.08):
    """Remove only near-zero *edge* samples, keeping safety padding. Optional low-level edge-noise trimming uses
    conservative peak and RMS thresholds; internal pauses remain intact.

    No internal pauses or voiced samples are removed. Unsupported WAV files
    stay untouched; the raw TTS checkpoint is never overwritten.
    """
    import array
    import sys
    import wave
    try:
        with wave.open(str(source), "rb") as reader:
            if reader.getsampwidth() != 2 or reader.getcomptype() != "NONE":
                return source
            rate, channels, total = reader.getframerate(), reader.getnchannels(), reader.getnframes()
            if not rate or not total or not channels:
                return source
            block = max(1, rate // 100)
            search = min(total // 2, rate * 2)
            def quiet(position):
                reader.setpos(position)
                samples = array.array("h", reader.readframes(block))
                if sys.byteorder != "little":
                    samples.byteswap()
                return (len(samples) == block * channels
                        and max(map(abs, samples), default=0) <= quiet_peak
                        and (quiet_rms is None or sum(v*v for v in samples) <= len(samples)*quiet_rms**2))
            head = 0
            while head + block <= search and quiet(head):
                head += block
            tail = 0
            while tail + block <= search and quiet(total-tail-block):
                tail += block
            guard = int(guard_seconds * rate)
            start = max(0, head-guard)
            end = total-max(0, tail-guard)
            if start + total-end < int(.12*rate) or end-start < int(.15*rate):
                return source
            # No speech evidence in the middle: do not transform an all-silent clip.
            if head+tail >= total-2*block:
                return source
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        tmp = output.with_suffix(".partial.wav")
        try:
            run([FFMPEG,"-y","-i",source,"-af",f"atrim=start_sample={start}:end_sample={end},asetpts=PTS-STARTPTS","-c:a","pcm_s16le",tmp])
            tmp.replace(output)
        finally:
            tmp.unlink(missing_ok=True)
        return output
    except (OSError, EOFError, wave.Error, subprocess.CalledProcessError):
        return source


def trim_quiet_padding(source, output):
    """Trim sustained, very quiet TTS edge padding, not internal pauses.

    Peak <= -54 dBFS and RMS <= -66 dBFS, with a 120 ms guard.
    Keep the original raw file and do not trim ordinary quiet speech.
    """
    return trim_digital_padding(source, output, quiet_peak=64, quiet_rms=16, guard_seconds=.12)


def timing_groups(segments, *, early_shift=EXPANDED_EARLY_SHIFT, gap_extension=EXPANDED_GAP_EXTENSION):
    """Separate independent windows. No permitted speech intervals cross a group boundary."""
    groups = []
    boundary = -1.
    for i in sorted(range(len(segments)), key=lambda i: (segments[i]["start"], i)):
        row = segments[i]
        earliest = max(0., row["start"] - early_shift)
        if not groups or earliest >= boundary:
            groups.append([])
            boundary = -1.
        groups[-1].append(i)
        boundary = max(boundary, row["end"] + gap_extension)
    return groups


def timing_blockers(segments, lengths, video_duration, *, max_speed=ADAPTIVE_SPEECH_SPEEDS[-1],
                    early_shift=EXPANDED_EARLY_SHIFT, late_shift=EXPANDED_LATE_SHIFT,
                    gap_extension=EXPANDED_GAP_EXTENSION):
    """Explain an infeasible plan without dropping audio from the actual render.

    The earliest-finish schedule is a feasibility test for ordered fixed-duration
    cues. On a conflict, choose the longest cue in the contiguous blocking chain,
    then recompute to identify a small set of edits. This is diagnostic only.
    """
    order = sorted(range(len(segments)), key=lambda i: (segments[i]["start"], i))
    least = [min(d, d / max_speed + ALIGN_HEADROOM) for d in lengths]
    excluded = set()
    while True:
        cursor = 0.
        chain = []
        for i in order:
            if i in excluded:
                continue
            row = segments[i]
            earliest = max(0., row["start"] - early_shift)
            if cursor <= earliest:
                chain = []
            start = max(cursor, earliest)
            latest = min(row["start"] + late_shift, row["end"] + gap_extension - least[i],
                         video_duration - least[i])
            chain.append(i)
            if start > latest + 1e-8:
                # If the cue cannot fit even alone, it is the actual blocker.
                candidate = i if earliest > latest + 1e-8 else max(chain, key=lambda j: (least[j], j))
                excluded.add(candidate)
                break
            cursor = start + least[i]
        else:
            return sorted(excluded)
