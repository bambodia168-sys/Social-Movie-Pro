#!/usr/bin/env bash
set -euo pipefail
pip_args=(-r backend/requirements.txt pyinstaller setuptools==80.9.0)
if [[ "$(uname -s)" == Darwin && "$(uname -m)" == x86_64 ]]; then
  pip_args+=(-c backend/constraints-intel-mac.txt)
fi
python3 -m pip install "${pip_args[@]}"
python3 -c "import pkg_resources; assert hasattr(pkg_resources, 'NullProvider')"
python3 -m PyInstaller --noconfirm --distpath build/pyinstaller --workpath build/pyinstaller-work backend-engine.spec
rm -rf dist-backend
mkdir -p dist-backend
cp -R build/pyinstaller/backend-engine/. dist-backend/
echo "Backend staged in dist-backend/"
