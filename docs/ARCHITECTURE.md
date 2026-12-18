# Architecture

Social Movie Pro uses an Electron main process, a React renderer, and a localhost FastAPI sidecar authenticated using a random process-local bearer secret.

SQLite stores projects, jobs, and subtitle edits at `~/.socialmoviepro/studio.sqlite3`. Model downloads and audio intermediates live outside the source repository.

## Current workflow

1. Import a folder through the Electron dialog.
2. Queue entries are stored durably in SQLite and survive restart.
3. Select an episode in the studio and start processing.
4. If no saved subtitle segments exist, Demucs separates audio; Faster-Whisper transcribes Chinese and NLLB translates to Khmer, then the episode enters `awaiting_review`.
5. Edit translations and choose a voice preset; save changes.
6. Start that episode again to synthesize Edge Khmer speech, align audio, mix background and render MP4.
7. Any segment requiring more than 1.30x automatic time compression raises a reviewable failure rather than truncating speech.

## Gaps

The queue does not yet automatically advance between episodes. No global worker scheduler, cancellation, comprehensive progress percentages, video preview IPC streaming, subtitle burning, watermark UI integration, TTS offline engine, or production model-license workflow exists yet. The 4 current presets use two base TTS voices.

## Trust boundaries

Renderer is unprivileged, preload only exposes named IPC actions, and the sidecar requires `SMP_LOCAL_TOKEN` for project endpoints. The local WebSocket uses query-token authentication. Do not expose port 8765 beyond loopback.

## Subsequent alpha update

The queue now advances sequentially over pending, interrupted and approved jobs. Automatic mode proceeds through rendering with default voices; review mode saves segments and waits for approval. Pause completes the current episode; cancellation is cooperative at stage boundaries. Existing source files are not modified; imports receive isolated output directories and unique filenames. Speech caches are keyed by text and preset, while separation cache checks the source size and modification timestamp. Model manager reports status, not percentage. The old gaps list above reflects the first commit; consult ROADMAP.md for current limits.
