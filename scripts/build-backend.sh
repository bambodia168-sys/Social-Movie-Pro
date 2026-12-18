#!/usr/bin/env bash
set -euo pipefail
constraints=()
if [[ "$(uname -s)" == Darwin && "$(uname -m)" == x86_64 ]]; then
  constraints=(-c backend/constraints-intel-mac.txt)
fi
python3 -m pip install "${constraints[@]}" -r backend/requirements.txt pyinstaller
python3 -m PyInstaller --noconfirm --distpath build/pyinstaller --workpath build/pyinstaller-work backend-engine.spec
rm -rf dist-backend
mkdir -p dist-backend
cp -R build/pyinstaller/backend-engine/. dist-backend/
echo "Backend staged in dist-backend/"
