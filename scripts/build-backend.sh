#!/usr/bin/env bash
set -euo pipefail
python3 -m pip install -r backend/requirements.txt pyinstaller
python3 -m PyInstaller --noconfirm backend-engine.spec
mkdir -p dist-backend
cp -R dist/backend-engine/. dist-backend/
echo "Backend staged in dist-backend/"
