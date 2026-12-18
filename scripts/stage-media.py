"""Stage a publisher-approved, architecture-specific FFmpeg ZIP."""
import argparse
import hashlib
import io
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile

LIMIT = 500 * 1024 * 1024

def native_target():
    system = {"Windows": "win", "Darwin": "mac"}.get(platform.system())
    arch = {"AMD64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(platform.machine())
    if not system or not arch or (system == "win" and arch != "x64"):
        raise ValueError("Packaging requires native Windows x64 or macOS x64/arm64")
    return system, arch

def stage(data, expected, root, system, arch):
    if len(data) > LIMIT or hashlib.sha256(data).hexdigest() != expected.lower():
        raise ValueError("Media archive size or SHA-256 verification failed")
    suffix = ".exe" if system == "win" else ""
    names = ["ffmpeg" + suffix, "ffprobe" + suffix, "THIRD_PARTY_NOTICES.txt"]
    dest = root / system / arch
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive, tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        for name in names:
            entries = [entry for entry in archive.infolist() if entry.filename == name and not entry.is_dir()]
            if len(entries) != 1 or not 0 < entries[0].file_size <= LIMIT:
                raise ValueError(f"Archive must contain exactly one nonempty root-level {name}")
            with archive.open(entries[0]) as source, open(Path(tmp) / name, "wb") as target:
                shutil.copyfileobj(source, target)
            if name != names[-1]:
                os.chmod(Path(tmp) / name, 0o755)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(tmp, dest)
    print(f"Staged verified media assets in {dest}")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", help="Local ZIP path or approved HTTPS URL")
    p.add_argument("sha256", help="Expected archive SHA-256")
    args = p.parse_args()
    system, arch = native_target()
    if args.source.startswith("https://"):
        with urllib.request.urlopen(args.source, timeout=90) as response:
            if urllib.parse.urlparse(response.geturl()).scheme != "https":
                raise ValueError("Archive redirect must remain HTTPS")
            data = response.read(LIMIT + 1)
    else:
        with open(args.source, "rb") as source:
            data = source.read(LIMIT + 1)
    stage(data, args.sha256, Path(__file__).resolve().parents[1] / "bin", system, arch)

if __name__ == "__main__":
    main()
