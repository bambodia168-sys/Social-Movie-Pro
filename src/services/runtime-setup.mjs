export function runtimeSetup(platform) {
 if(platform==='Windows') return String.raw`$root = "$HOME\.socialmoviepro\engines\voxcpm"
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw "Install Python 3.11 from python.org, then open a new PowerShell." }
py -3.11 -m venv "$root"
if ($LASTEXITCODE -ne 0) { throw "Python 3.11 or venv unavailable. Install Python 3.11 and retry." }
$python = "$root\Scripts\python.exe"
& $python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE -ne 0) { throw "PyTorch installation failed." }
& $python -m pip install voxcpm soundfile
if ($LASTEXITCODE -ne 0) { throw "VoxCPM installation failed." }
& $python -c "import voxcpm, torch; print(torch.__version__)"`;
 return String.raw`if PYTHON=$(command -v python3.11 || command -v python3.12 || command -v python3.10); then
  "$PYTHON" -m venv "$HOME/.socialmoviepro/engines/voxcpm" &&
  "$HOME/.socialmoviepro/engines/voxcpm/bin/python" -m pip install voxcpm soundfile &&
  "$HOME/.socialmoviepro/engines/voxcpm/bin/python" -c 'import voxcpm, torch; print(torch.__version__)'
else
  printf '%s\n' 'Install Python 3.11 from python.org, then open a new Terminal and retry.' >&2
fi`;
}
