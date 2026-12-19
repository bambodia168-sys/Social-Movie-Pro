#!/usr/bin/env python3
"""Create a strict single-file Bambodia archive from a tested native candidate.
This is packaging only, not a statement of signing or distribution approval.
"""
import hashlib
import re
import sys
import zipfile
from pathlib import Path

LIMIT = 1073741824
VERSION = r"(?:0|[1-9]\d{0,8})\.(?:0|[1-9]\d{0,8})\.(?:0|[1-9]\d{0,8})"
NAME = re.compile(rf"(?:Social-Movie-Pro-Setup-{VERSION}-x64\.exe|Social-Movie-Pro-{VERSION}-(?:x64|arm64)\.dmg)$")


def package(source: Path, output: Path):
    if not NAME.fullmatch(source.name) or source.is_symlink() or not source.is_file():
        raise ValueError("Expected native Social Movie Pro installer basename")
    if not 0 < source.stat().st_size < LIMIT - 1024:
        raise ValueError("Installer exceeds ZIP size budget")
    if output.suffix.lower() != ".zip" or output.exists():
        raise ValueError("Choose a new ZIP output path")
    # Obtain exclusive ownership before cleanup is allowed.
    with output.open("xb") as owned:
        try:
            with zipfile.ZipFile(owned, "w", compression=zipfile.ZIP_STORED, allowZip64=False) as z:
                z.write(source, source.name)
        except BaseException:
            owned.close()
            output.unlink(missing_ok=True)
            raise
    try:
        if output.stat().st_size > LIMIT:
            raise ValueError("ZIP exceeds 1 GiB")
        with output.open("rb") as fp:
            digest = hashlib.file_digest(fp, "sha256").hexdigest()
        return digest
    except BaseException:
        output.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: package-marketplace.py installer output.zip")
    print(package(Path(sys.argv[1]), Path(sys.argv[2])))
