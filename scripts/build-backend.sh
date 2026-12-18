#!/usr/bin/env bash
set -euo pipefail
pip_args=(-r backend/requirements.txt pyinstaller setuptools==80.9.0)
if [[ "$(uname -s)" == Darwin && "$(uname -m)" == x86_64 ]]; then
  # The sphn dependency builds its bundled Opus library using an older
  # CMake minimum; CMake 4 removes that compatibility policy.
  python3 -m pip install "cmake>=3.27,<4"
  # Use the actual CMake executable rather than its Python wrapper, which
  # cannot import cmake inside pip's isolated build environment.
  export PATH="$(python3 -c 'import cmake; print(cmake.CMAKE_BIN_DIR)'):$PATH"
  export CMAKE_POLICY_VERSION_MINIMUM=3.5
  cmake --version
  pip_args+=(-c backend/constraints-intel-mac.txt --only-binary=sentencepiece)
fi
python3 -m pip install "${pip_args[@]}"
python3 -c "import pkg_resources; assert hasattr(pkg_resources, 'NullProvider')"
python3 -m PyInstaller --noconfirm --distpath build/pyinstaller --workpath build/pyinstaller-work backend-engine.spec
rm -rf dist-backend
mkdir -p dist-backend
cp -R build/pyinstaller/backend-engine/. dist-backend/
echo "Backend staged in dist-backend/"
