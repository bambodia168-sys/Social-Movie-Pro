# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules, collect_data_files
hidden = ['server', 'pipeline', 'audio_sync', 'database', 'config', 'episode_detector', 'voices', 'subtitles', 'quality', 'model_manager', 'speaker_suggestions']
for module in ['uvicorn', 'fastapi', 'edge_tts', 'faster_whisper', 'transformers', 'demucs', 'torch', 'torchgen']:
    hidden += collect_submodules(module)
datas = [("backend/voxcpm_worker.py", ".")]
for module in ['transformers', 'demucs', 'faster_whisper', 'certifi']:
    datas += collect_data_files(module)
a = Analysis(['backend/launcher.py'], pathex=['backend'], binaries=[], datas=datas,
    hiddenimports=hidden, hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='backend-engine', console=True)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='backend-engine')
