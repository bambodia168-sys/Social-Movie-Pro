$ErrorActionPreference = "Stop"
python -m pip install -r backend/requirements.txt pyinstaller
python -m PyInstaller --noconfirm --distpath build/pyinstaller --workpath build/pyinstaller-work backend-engine.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
if (Test-Path dist-backend) { Remove-Item -Recurse -Force dist-backend }
New-Item -ItemType Directory -Force dist-backend | Out-Null
Copy-Item -Path build/pyinstaller/backend-engine/* -Destination dist-backend -Recurse -Force
Write-Output "Backend staged in dist-backend/"
