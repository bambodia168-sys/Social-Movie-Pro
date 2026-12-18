#!/usr/bin/env bash
# Build native standalone FFmpeg executables from a signed upstream release.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
version=7.1.6
fingerprint=FCF986EA15E6E293A5644F10B4322F04D67658D8
case "$(uname -s)" in
  MINGW*|MSYS*) platform=win; arch=x64; suffix=.exe; ;;
  Darwin) platform=mac; suffix=; case "$(uname -m)" in arm64) arch=arm64;; x86_64) arch=x64;; *) exit 1;; esac ;;
  Linux) platform=linux; arch=x64; suffix=; ;;
  *) echo 'Unsupported build host'; exit 1 ;;
esac
if [[ -n "${SMP_EXPECTED_ARCH:-}" && "$SMP_EXPECTED_ARCH" != "$arch" ]]; then
  echo 'Native architecture mismatch'; exit 1
fi
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
export GNUPGHOME="$work/gnupg"
if [[ "$platform" == win ]]; then
  # MSYS2's emulated Unix mode changes may fail on NTFS.
  mkdir "$GNUPGHOME"
else
  mkdir -m 700 "$GNUPGHOME"
fi
cd "$work"
archive="ffmpeg-$version.tar.xz"
for file in "$archive" "$archive.asc"; do
  curl --fail --show-error --silent --location --proto '=https' --proto-redir '=https' --retry 3 "https://ffmpeg.org/releases/$file" -o "$file"
done
curl --fail --show-error --silent --location --proto '=https' --proto-redir '=https' --retry 3 https://ffmpeg.org/ffmpeg-devel.asc -o key.asc
gpg --batch --import key.asc
gpg --batch --status-fd=1 --verify "$archive.asc" "$archive" > verify.txt
grep -F "[GNUPG:] VALIDSIG $fingerprint " verify.txt
tar -xf "$archive"
cd "ffmpeg-$version"
opts=(--disable-autodetect --disable-doc --disable-debug --disable-ffplay --disable-network --disable-shared --enable-static --disable-x86asm --enable-zlib)
if [[ "$platform" == win ]]; then
  opts+=(--target-os=mingw32 --extra-ldflags=-static)
fi
./configure "${opts[@]}"
make -j "${SMP_BUILD_JOBS:-3}"
dest="$root/bin/$platform/$arch"
mkdir -p "$dest"
cp "ffmpeg$suffix" "ffprobe$suffix" "$dest/"
cp COPYING.LGPLv2.1 LICENSE.md "$dest/"
cp "../$archive" "../$archive.asc" ../verify.txt "$dest/"
{
  echo "FFmpeg $version — separately executed command-line programs"
  echo "License: LGPL-2.1-or-later; no GPL/nonfree configuration."
  echo "Upstream: https://ffmpeg.org/"
  echo "Upstream signed source and signature are included in this directory."
  echo "Source is unmodified. Configure arguments:"
  printf '%s ' "${opts[@]}"; echo
  echo "zlib is used for PNG; zlib is separately licensed."
} > "$dest/THIRD_PARTY_NOTICES.txt"
if [[ "$platform" == win ]]; then
  cp /ucrt64/share/licenses/zlib/LICENSE "$dest/ZLIB-LICENSE.txt"
fi
"$dest/ffmpeg$suffix" -version
"$dest/ffprobe$suffix" -version
"$dest/ffmpeg$suffix" -L | grep -i 'lesser general public license'
(cd "$dest" && if command -v sha256sum >/dev/null; then sha256sum "ffmpeg$suffix" "ffprobe$suffix" "$archive" > SHA256SUMS; else shasum -a 256 "ffmpeg$suffix" "ffprobe$suffix" "$archive" > SHA256SUMS; fi)
