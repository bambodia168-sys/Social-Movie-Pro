from pathlib import Path
import os
ROOT = Path(os.environ.get("SMP_HOME", Path.home() / ".socialmoviepro")).expanduser().resolve()
MODELS = ROOT / "models"
PROJECTS = ROOT / "projects"
DATABASE = ROOT / "studio.sqlite3"
FFMPEG = os.environ.get("SMP_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("SMP_FFPROBE", "ffprobe")
for folder in (ROOT, MODELS, PROJECTS):
    folder.mkdir(parents=True, exist_ok=True)

os.environ.setdefault("TORCH_HOME", str(MODELS / "torch"))
os.environ.setdefault("HF_HOME", str(MODELS / "hf"))
# Keep Hugging Face transfers measurable and resumable in the existing HTTP cache.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
