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

### Native installer preflight

Use a trusted ZIP containing root-level `ffmpeg`, `ffprobe` (add `.exe` on Windows) and `THIRD_PARTY_NOTICES.txt`. Confirm redistribution permissions and include all applicable notices/source obligations before distribution. Stage with:

```bash
python scripts/stage-media.py /path/to/approved-media.zip EXPECTED_SHA256
```

The staging script verifies the archive SHA-256 and extracts only the expected files. The installer script checks that the PyInstaller engine and both executable tools exist and runs each media tool with `-version`. It builds only for the current native architecture. Run the macOS build separately on an Apple Silicon Mac and Intel Mac; the resulting two DMGs are not a universal binary. A true universal bundle still requires native dependency compatibility and validation. No external binaries or model weights are included in the source repository.

Manual GitHub installer workflows require the approved media archive URL and SHA-256 per target; use only trusted redistributable assets. These are not credentials. Do not supply private URL tokens. Signing, notarization and clean-machine smoke tests remain mandatory before public release.

### Signed-source native candidates

The native candidate workflow builds FFmpeg 7.1.6 directly from the signed upstream release. It verifies the official release signing fingerprint, excludes GPL/nonfree features, records build configuration and SHA-256 checksums, and includes the corresponding source archive, signature and LGPL notices with the media artifact. It runs the native media smoke tests, builds the PyInstaller engine, checks its local API and packages an unsigned candidate. Run on the `build/native-installers` branch or via workflow dispatch when available. No model weights are bundled.

The application remuxes supported source video streams without re-encoding if no watermark is selected; otherwise it uses libx264 if available in a separately installed developer build, or built-in MPEG-4 Part 2 for the LGPL-only release candidate. MPEG-4 Part 2 is less widely supported than H.264, particularly in browser playback. Review codec compatibility and patent licensing before release. Source code and notices for the bundled FFmpeg must accompany distribution; the FFmpeg build is independent of the application license.

The Intel candidate uses the older last upstream Intel macOS PyTorch wheel line and an associated dependency constraint; this is experimental and not approved for ordinary end-user distribution. The Windows candidate uses CPU wheels to keep build size manageable. CUDA, Intel security and Apple Silicon MPS must be validated separately. Installer smoke tests silently install the NSIS artifact or mount the DMG and exercise the actual bundled media executables and sidecar; they do not validate the full graphical application or run the AI models.

### macOS signing and Gatekeeper

The 0.1.0 candidate skipped application code signing. Mounting a DMG and running
its resources does not prove that a downloaded application is acceptable to
Gatekeeper. Do not distribute that build.

The macOS packaging script defaults to an explicit ad-hoc signature for
development testing only. This provides bundle integrity, not Apple trust.
Do not remove quarantine or disable Gatekeeper to distribute the app.
The native workflow now verifies the DMG, copies the app, verifies its deep
signature and starts the actual Electron UI with the bundled backend before
uploading a candidate.

For a public macOS distribution, enroll in the Apple Developer Program, create
a **Developer ID Application** certificate and export it with its private key
as a password-protected .p12 from Keychain Access. Add these Actions secrets
under the repository Settings > Secrets and variables > Actions:

- `MAC_CSC_LINK`: single-line base64 of the .p12 certificate and private key
- `MAC_CSC_KEY_PASSWORD`: password protecting that .p12
- `APPLE_ID`: Apple account email
- `APPLE_APP_SPECIFIC_PASSWORD`: dedicated app-specific password (not login password)
- `APPLE_TEAM_ID`: Developer Program team ID

Never paste these into chats, source, issues, or workflow logs. Use
`base64 < certificate.p12 | tr -d '\\n'` locally to encode the .p12.
Run **Native installer candidates** manually on the reviewed main branch with
`sign_macos` enabled. Missing credentials or invalid signatures fail the build.
The workflow signs and notarizes the app, submits and staples the DMG,
requires the Developer ID authority, validates both stapled tickets and
requires Gatekeeper assessment plus the packaged UI smoke test before uploading.
A clean-machine internet-download installation test remains required prior to
public distribution.
