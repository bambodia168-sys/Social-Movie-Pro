"""Strict UTF-8 SRT import and export."""
import re
STAMP = re.compile(r'^(\d{2,}):([0-5]\d):([0-5]\d)[,.](\d{3})$')
def parse_time(value):
    m = STAMP.fullmatch(value.strip())
    if not m: raise ValueError(f'Invalid SRT timestamp: {value}')
    h, m, s, ms = map(int, m.groups())
    return h*3600+m*60+s+ms/1000

def format_time(value):
    ms=round(value*1000)
    h, ms=divmod(ms,3600000); m, ms=divmod(ms,60000); s, ms=divmod(ms,1000)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'

def parse_srt(text):
    result=[]
    for block in re.split(r'\n[ \t]*\n', text.lstrip('\ufeff').replace('\r\n','\n').strip()):
        lines=block.splitlines()
        if len(lines)<3 or not lines[0].strip().isdigit() or ' --> ' not in lines[1]:
            raise ValueError('Malformed SRT cue')
        start,end=map(parse_time, lines[1].split(' --> ',1))
        content='\n'.join(lines[2:]).strip()
        if start>=end or not content: raise ValueError('Invalid or empty SRT cue')
        result.append(dict(start=start,end=end,text=content))
    if not result: raise ValueError('Empty subtitle file')
    return result

def single_line(text):
    return " ".join(text.split())

def export_srt(rows, language='khmer'):
    return '\n\n'.join(f"{i}\n{format_time(r['start'])} --> {format_time(r['end'])}\n{single_line(r[language])}" for i,r in enumerate(rows,1))+'\n'
