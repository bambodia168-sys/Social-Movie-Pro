$ErrorActionPreference = "Stop"
# Keep the test installer CPU-based; CUDA packaging requires separate validation.
python -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE -ne 0) { throw "CPU runtime installation failed" }
python -m pip install -r backend/requirements.txt pyinstaller
if ($LASTEXITCODE -ne 0) { throw "Backend dependency installation failed" }
python -m PyInstaller --noconfirm --distpath build/pyinstaller --workpath build/pyinstaller-work backend-engine.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
if (Test-Path dist-backend) { Remove-Item -Recurse -Force dist-backend }
New-Item -ItemType Directory -Force dist-backend | Out-Null
Copy-Item -Path build/pyinstaller/backend-engine/* -Destination dist-backend -Recurse -Force
Write-Output "Backend staged in dist-backend/"
