# Development

## Requirements

- Node.js 22+
- Python 3.11 recommended (Python 3.10+)
- FFmpeg and FFprobe available on PATH
- On first AI use: downloaded Whisper / NLLB / Demucs weights
- Network for Edge TTS (no paid tokens, but not offline)

## Setup

```bash
npm install
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
npm run dev
```

On Windows activate using `.venv\\Scripts\\Activate.ps1` and use `python`.

## Tests

```bash
PYTHONPATH=backend python -m pytest -q backend/tests
npm run build:ui
```

## Packaging

Compile the Python backend with `bash scripts/build-backend.sh` (macOS) or `./scripts/build-backend.ps1` (Windows PowerShell), then run `npm run build:mac` or `npm run build:win`.

The distribution pipeline still requires compatible FFmpeg/FFprobe binaries placed in platform-specific `bin` directories, app icons, signing/notarization setup, and clean-machine validation. Never assume installers are production-ready from compilation alone.

## Local smoke tests (without downloading AI weights)
```bash
SMP_LOCAL_TOKEN=test SMP_HOME=$(mktemp -d) PYTHONPATH=backend python -m unittest discover -s backend/tests -p test_workflow.py -v
```
Requires FastAPI and FFmpeg. The 50-job test uses a mocked AI pipeline; the media test uses generated video and audio and real FFmpeg. This does not exercise real model inference. 
