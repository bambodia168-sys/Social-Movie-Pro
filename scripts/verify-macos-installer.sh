#!/usr/bin/env bash
set -euo pipefail
dmg="${1:?DMG path required}"
mode="${2:-adhoc}"
mount="$(mktemp -d)"
scratch="$(mktemp -d)"
cleanup() {
  hdiutil detach "$mount" || true
  rmdir "$mount" || true
  rm -rf "$scratch"
}
trap cleanup EXIT
hdiutil verify "$dmg"
hdiutil attach "$dmg" -nobrowse -readonly -mountpoint "$mount"
app="$mount/Social Movie Pro.app"
test -d "$app"
# Copy to a writable location, like a user's Applications folder.
ditto "$app" "$scratch/Social Movie Pro.app"
app="$scratch/Social Movie Pro.app"
codesign --verify --deep --strict --verbose=2 "$app"
codesign --display --verbose=4 "$app" 2>&1
case "$mode" in
  developer-id)
    codesign --display --verbose=4 "$app" 2>&1 | grep -F 'Authority=Developer ID Application:'
    xcrun stapler validate "$app"
    spctl --assess --type execute --verbose=4 "$app"
    xcrun stapler validate "$dmg"
    ;;
  adhoc)
    codesign --display --verbose=4 "$app" 2>&1 | grep -F 'Signature=adhoc'
    echo 'Ad-hoc test only: not a Gatekeeper-approved distributable.'
    ;;
  *) echo 'Unknown signing mode' >&2; exit 1;;
esac
python scripts/smoke-engine.py "$app/Contents/Resources"
# Actual Electron GUI startup with isolated app and backend data.
SMP_HOME="$scratch/backend-data" SMP_PACKAGED_SMOKE=1 python - "$app" "$scratch" <<'PY'
import os, subprocess, sys
from pathlib import Path
app, scratch = map(Path, sys.argv[1:])
subprocess.run([str(app / 'Contents/MacOS/Social Movie Pro'), '--user-data-dir=' + str(scratch / 'electron-data')], env=os.environ, check=True, timeout=120)
PY
