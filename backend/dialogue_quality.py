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
