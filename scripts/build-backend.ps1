$ErrorActionPreference = "Stop"
python -m pip install -r backend/requirements.txt pyinstaller
python -m PyInstaller --noconfirm backend-engine.spec
New-Item -ItemType Directory -Force dist-backend | Out-Null
Copy-Item -Path dist/backend-engine/* -Destination dist-backend -Recurse -Force
Write-Output "Backend staged in dist-backend/"
