import re
from pathlib import Path

PATTERNS = [
 re.compile(r"(?i)(?:s\d+)?e(?:p(?:isode)?)?[ _.-]*(\d{1,4})"),
 re.compile(r"第([零一二三四五六七八九十百千\d]+)集"),
 re.compile(r"ភាគ(?:ទី)?\s*([០-៩\d]+)")
]
ZH = dict(zip("零一二三四五六七八九", range(10)))
KH = dict(zip("០១២៣៤៥៦៧៨៩", range(10)))

def chinese_number(text):
    if text.isdecimal(): return int(text)
    value, digit = 0, 0
    for ch in text:
        if ch in ZH: digit = ZH[ch]
        elif ch in "十百千":
            unit = {"十": 10, "百": 100, "千": 1000}[ch]
            value += (digit or 1) * unit
            digit = 0
        else: return None
    return value + digit

def natural_key(name):
    return tuple((0,int(part)) if part.isdecimal() else (1,part.casefold()) for part in re.split(r"(\d+)",name))

def episode_number(name):
    for pattern in PATTERNS:
        match = pattern.search(name)
        if match:
            text = match.group(1)
            if "០" <= text[0] <= "៩":
                return int("".join(str(KH.get(c, c)) for c in text))
            return chinese_number(text)
    stem=Path(name).stem
    if stem.isdecimal(): return int(stem)
    return None

def scan(folder):
    root = Path(folder).expanduser().resolve()
    if not root.is_dir(): raise ValueError("Source folder does not exist")
    supported = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
    paths = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in supported]
    if len(paths) > 2000: raise ValueError("Import a maximum of 2000 videos at once")
    paths.sort(key=lambda p: (episode_number(p.stem) is None, episode_number(p.stem) or 0, natural_key(p.name),natural_key(str(p.relative_to(root)))))
    return [{"path": str(p), "episode": episode_number(p.stem), "name": p.name} for p in paths]
