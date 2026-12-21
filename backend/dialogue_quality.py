"""Conservative detection of degenerate repeated translation output."""
import re
import unicodedata

def is_repetitive(text):
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFC", text or ""))
    if len(compact) < 24:
        return False
    for width in range(1, min(24, len(compact)//8)+1):
        for match in re.finditer(r"(.{"+str(width)+r"})\1{7,}", compact):
            if len(match.group()) >= 24 and len(match.group()) >= len(compact)*.6:
                return True
    return False

def translation_problem(row):
    text = (row.get("khmer") or "").strip()
    source = (row.get("chinese") or "").strip()
    if not text: return "Khmer translation is empty."
    if is_repetitive(text): return "Repeated translation detected."
    if re.search(r"[㐀-鿿𠀀-𯨟]", source) and not re.search(r"[ក-អ]", text):
        return "Chinese dialogue has no Khmer letters; check the translation."
    return None

def is_translation_warning(message):
    return bool(message and any(marker in message for marker in (
        "Khmer translation", "Repeated translation", "no Khmer letters"
    )))

def translation_warning(row, line):
    problem = translation_problem(row)
    return f"Line {line}: {problem} Replace the Khmer text before rendering." if problem else None
