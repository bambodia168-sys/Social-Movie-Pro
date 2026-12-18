"""Verify previous trusted native CI artifact before reusing it."""
import hashlib
from pathlib import Path
import re
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
platform, arch = sys.argv[1:]
assert (platform, arch) in {("win", "x64"), ("mac", "x64"), ("mac", "arm64")}
# Only the exact build script used in run 50198428328 can reuse its media.
assert hashlib.sha256((root / "scripts/build-media.sh").read_text(encoding="utf-8").encode("utf-8")).hexdigest() == "a0badc3fb6d937a8ac8f178772ea3369b48c4487745db98ae88bd2046635cd91"
path = root / "bin" / platform / arch
suffix = ".exe" if platform == "win" else ""
files = {"ffmpeg" + suffix, "ffprobe" + suffix, "ffmpeg-7.1.6.tar.xz"}
manifest = {}
for line in (path / "SHA256SUMS").read_text().splitlines():
    digest, name = line.split(maxsplit=1)
    name = name.lstrip("*")
    assert name in files and name not in manifest and re.fullmatch(r"[0-9a-f]{64}", digest)
    manifest[name] = digest
assert set(manifest) == files
for name, digest in manifest.items():
    assert hashlib.sha256((path / name).read_bytes()).hexdigest() == digest
for name in ["THIRD_PARTY_NOTICES.txt", "COPYING.LGPLv2.1", "LICENSE.md", "ffmpeg-7.1.6.tar.xz.asc", "verify.txt"]:
    assert (path / name).is_file()
assert "[GNUPG:] VALIDSIG FCF986EA15E6E293A5644F10B4322F04D67658D8 " in (path / "verify.txt").read_text()
if platform == "win":
    assert (path / "ZLIB-LICENSE.txt").is_file()
for name in ("ffmpeg", "ffprobe"):
    exe = path / (name + suffix)
    if platform == "mac":
        exe.chmod(0o755)
    subprocess.run([str(exe), "-version"], check=True)
print("Prior signed-source media artifact passed checksum and executable validation.")
