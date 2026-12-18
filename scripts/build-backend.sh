#!/usr/bin/env bash
set -euo pipefail
python3 -m pip install -r backend/requirements.txt pyinstaller
python3 -m PyInstaller --noconfirm --distpath build/pyinstaller --workpath build/pyinstaller-work backend-engine.spec
rm -rf dist-backend
mkdir -p dist-backend
cp -R build/pyinstaller/backend-engine/. dist-backend/
echo "Backend staged in dist-backend/"
