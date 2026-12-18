"""Explicit opt-in local model installation; downloads are resumable via library cache."""
import asyncio
from pathlib import Path
import json
from config import MODELS
CATALOG = {
    "whisper": {"repo":"Systran/faster-whisper-medium","label":"Faster Whisper Medium","license":"MIT"},
    "translation": {"repo":"facebook/nllb-200-distilled-600M","label":"NLLB 600M","license":"CC-BY-NC 4.0 (noncommercial)"},
    "separation": {"repo":None,"label":"Demucs htdemucs","license":"Review weights and dependency notices"},
}
state={}
def marker(key): return MODELS/(key+".json")
def installed(key):
    try:
        data=json.loads(marker(key).read_text(encoding="utf-8"))
        path=Path(data["path"])
        return str(path) if path.exists() else None
    except (OSError,ValueError,KeyError): return None

def list_models():
    return [{"id":key,**details,"installed":bool(installed(key)),**state.get(key,{})} for key,details in CATALOG.items()]

def download(key):
    if key=="separation":
        import torch
        torch.hub.set_dir(str(MODELS/"torch"))
        from demucs.pretrained import get_model
        get_model("htdemucs")
        path=MODELS/"torch"/"checkpoints"
        revision="htdemucs"
    else:
        from huggingface_hub import HfApi,snapshot_download
        repo=CATALOG[key]["repo"]
        # Persist resolved immutable revision so retries do not switch weights.
        pin=MODELS/(key+".revision")
        if pin.exists(): revision=pin.read_text().strip()
        else:
            revision=HfApi().model_info(repo).sha
            pin.write_text(revision)
        path=snapshot_download(repo_id=repo,revision=revision,cache_dir=str(MODELS/"hf"))
    temp=marker(key).with_suffix(".tmp")
    temp.write_text(json.dumps({"path":str(path),"revision":revision}),encoding="utf-8")
    temp.replace(marker(key))

async def install(key):
    state[key]={"status":"downloading","error":None}
    try:
        await asyncio.to_thread(download,key)
        state[key]={"status":"installed"}
    except Exception as exc:
        state[key]={"status":"failed","error":str(exc)[:500]}
