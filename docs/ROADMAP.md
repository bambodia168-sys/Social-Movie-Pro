# Development roadmap (2026-12-18)

## Implemented in initial source
- Electron security boundary and local Python sidecar lifecycle
- React dubbing studio shell and episode batch table
- Folder scanning and episode-number parsing
- Persistent SQLite jobs and subtitle edits
- Demucs / Faster-Whisper / NLLB / Edge TTS adapter flow
- Audio timing checks and FFmpeg output
- PyInstaller spec and baseline CI workflows

## Not yet implemented or verified
- Continuous 20–50 episode batch worker with pause/resume/cancel
- Accurate speaker diarization and shared cast database
- All 16 voice presets and full voice preview
- Functional single-file preview and watermark controls
- Automatic timing rewrite when speech exceeds slot
- First-run model manager UI and download progress
- Bilingual localization and locally bundled Khmer fonts
- Full audio timeline, audio ducking, subtitle mux/burn and QC reports
- macOS code signing, Windows signing, universal installer verification
- End-to-end real media testing on Windows and macOS
- Commercial deployment licensing review
