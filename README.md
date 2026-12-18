# Social Movie Pro

**Chinese-to-Khmer AI dubbing desktop application for movies and short drama episodes.**

Author: **Samith Ton** · https://tonsamith.com  
Marketplace: https://bambodia.com  
Repository: https://github.com/bambodia168-sys/Social-Movie-Pro

## Overview

Social Movie Pro is an early-stage Electron + React + FastAPI dubbing studio. It supports importing an episode folder, persisting jobs in SQLite, editing Khmer subtitle lines, and invoking a Python dubbing pipeline that integrates Demucs, Faster-Whisper, NLLB and Edge TTS.

**Development status: Alpha source foundation, not a completed production release.** Features in the roadmap require additional implementation and testing.

## Requirements and development

See [Development guide](docs/DEVELOPMENT.md), [Architecture](docs/ARCHITECTURE.md), [Roadmap](docs/ROADMAP.md), and [Model licensing](docs/MODEL_LICENSES.md).

## Ownership and license

Copyright © 2027 **Samith Ton**. All rights reserved.

This repository is source-available solely under the included proprietary [LICENSE](LICENSE), not MIT or Apache. Third-party components and AI weights retain their original licenses.

## Important operating constraints

- Core local AI inference does not need paid API tokens, but models must be downloaded first.
- Edge TTS is internet-dependent and subject to provider terms.
- NLLB model licensing may prevent commercial use.
- Do not use media unless you have the right to process and distribute it.
