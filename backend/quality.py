"""Export diagnostics using actual FFprobe streams and duration."""
import math
def validate_output(source, output, probe):
    original=probe(source); final=probe(output)
    streams={s.get('codec_type') for s in final.get('streams',[])}
    if not {'video','audio'} <= streams: raise ValueError('Output missing video or audio stream')
    a=float(original['format']['duration']); b=float(final['format']['duration'])
    if not math.isfinite(a) or not math.isfinite(b) or abs(a-b)>0.25:
        raise ValueError(f'Output duration mismatch: {a:.3f}s vs {b:.3f}s')
    return {'source_duration':a,'output_duration':b,'streams':sorted(streams)}
