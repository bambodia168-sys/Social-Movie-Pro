# Development status — Alpha

## Implemented in source
- Desktop shell and localhost API, authenticated requests, SQLite migration.
- Single-video and folder import; FFprobe stream validation and isolated unique outputs.
- Sequential automatic or translate-and-review queue; approval, retry, pause after episode, cooperative cancellation at stage boundaries.
- Sixteen Khmer voice variation presets, preview, content-keyed audio cache.
- SRT import/export and editable Khmer dialogue; audio timing validation.
- Watermark, audio ducking, selectable Khmer soft subtitles, background controls, MP4 render with output stream and duration validation.
- Explicit model-download manager with per-model state and cache; model revisions recorded.
- Test workflow: local synthetic video export and simulated 50-job queue.

## Still required before production
- Test real Chinese media through Demucs, Whisper, NLLB and Edge TTS.
- Commercial model/voice licensing, offline Khmer TTS, privacy and security review.
- Actual speaker diarization and model-based cross-episode speaker matching. Manual named-character mapping and exact approved translation memory are implemented.
- Reliable fine-grained cancellation of native AI subprocesses, full checkpoint transaction and model-integrity verification, real download byte progress.
- Batch settings templates, automatic voice assignment, disk/GPU resource scheduling.
- Fully bilingual UI and locally bundled Khmer font, subtitle burn-in, waveform and timeline.
- Working FFmpeg platform binary acquisition and packaging, installer code signing, notarization and clean-machine tests.
- End-to-end desktop and large-batch stress tests; no verified native installers yet.

The automatic mode currently uses the default male voice unless dialogue rows are manually assigned. Edge TTS is online; NLLB is noncommercial. Do not infer successful real AI dubbing from a simulated queue test.
