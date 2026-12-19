"""Resumable model cache with measured byte progress, never simulated percentages."""
import asyncio
import hashlib
import json
import os
import re
import shutil
import ssl
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen
from config import MODELS

CATALOG = {
    "whisper": {"repo":"Systran/faster-whisper-medium","label":"Faster Whisper Medium","license":"MIT"},
    "whisper_small": {"repo":"Systran/faster-whisper-small","label":"Faster Whisper Small","license":"MIT","optional":True},
    "voxcpm": {"repo":"openbmb/VoxCPM2","label":"VoxCPM2 Full (optional)","license":"Apache-2.0","optional":True},
    "gguf": {"repo":"DennisHuang648/VoxCPM2-GGUF","label":"VoxCPM2 Lite Q8 (experimental)","license":"Apache-2.0 upstream; community conversion","optional":True},
    "translation": {"repo":"facebook/nllb-200-distilled-600M","label":"NLLB 600M","license":"CC-BY-NC 4.0 (noncommercial)"},
    "separation": {"repo":None,"label":"Demucs htdemucs","license":"Review weights and dependency notices"},
}
DEMUCS_FILE = "955717e8-8726e21a.th"
DEMUCS_URL = "https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/" + DEMUCS_FILE
state = {}
_plans = {}
_samples = {}
_lock = threading.RLock()

WHISPER_FILES={"config.json","model.bin","tokenizer.json","vocabulary.txt"}
FULL_FILES={"config.json","model.safetensors","audiovae.pth","tokenizer.json","tokenizer_config.json","special_tokens_map.json","tokenization_voxcpm2.py"}
GGUF_FILES={"VoxCPM2-BaseLM-Q8_0.gguf","VoxCPM2-Acoustic-F16.gguf"}
def required_files(key, names=()):
    if key in ("whisper","whisper_small"): return WHISPER_FILES
    if key=="voxcpm": return FULL_FILES
    if key=="gguf": return GGUF_FILES
    if key=="separation": return {DEMUCS_FILE}
    return {"config.json","sentencepiece.bpe.model"} | ({"model.safetensors" if "model.safetensors" in names else "pytorch_model.bin"} if names else set())

def marker(key): return MODELS/(key+".json")
def size(path):
    try: return path.stat().st_size if path.is_file() else 0
    except OSError: return 0

def installed(key):
    try:
        data=json.loads(marker(key).read_text(encoding="utf-8"))
        path=Path(data["path"])
        required = required_files(key)
        if not path.is_dir() or any(not size(path/f) for f in required): return None
        if key=="translation" and not any(size(path/f) for f in ("model.safetensors","pytorch_model.bin")): return None
        if any(size(path/f)!=n for f,n in data.get("files",{}).items()): return None
        return str(path)
    except (OSError,ValueError,KeyError,TypeError): return None

def _update(key, **values):
    with _lock: state.setdefault(key,{}).update(values)

def _candidate_size(candidate):
    if isinstance(candidate,tuple):
        root,pattern=candidate
        return max((size(p) for p in root.glob(pattern)),default=0)
    return size(candidate)

def _progress(key):
    """Count finalized or partial bytes once per remote file, even without symlinks."""
    plan=_plans.get(key)
    if not plan: return {}
    total, received = 0, 0
    for count, candidates in plan:
        if count is None: return {}
        total += count
        received += min(count,max((_candidate_size(p) for p in candidates),default=0))
    now=time.monotonic()
    prior=_samples.get(key)
    speed=prior[2] if prior else 0
    if prior and now-prior[0]>=.5:
        elapsed=now-prior[0]
        delta=received-prior[1]
        speed=max(0,delta/elapsed) if delta>0 else (speed*.5 if elapsed<10 else 0)
        _samples[key]=(now,received,speed)
    elif not prior: _samples[key]=(now,received,0)
    remaining=max(0,total-received)
    return dict(total_bytes=total, downloaded_bytes=received, percent=round(100*received/total,1) if total else None,
                bytes_per_second=round(speed), eta_seconds=round(remaining/speed) if speed>0 and remaining else None)

def list_models():
    with _lock:
        result=[]
        for key,details in CATALOG.items():
            present=bool(installed(key))
            info={**state.get(key,{})}
            if info.get("status") in {"downloading","failed"}: info.update(_progress(key))
            if info.get("status")=="installed" and not present: info={"status":"not_installed"}
            if present and info.get("status") not in {"downloading","failed","queued"}:
                info.update(status="installed",percent=100)
                if key in _plans:
                    info.update(_progress(key)); info["percent"]=100
                else:
                    data=json.loads(marker(key).read_text(encoding="utf-8"))
                    total=sum(data.get("files",{}).values())
                    if total: info.update(total_bytes=total,downloaded_bytes=total)
            result.append({"id":key,**details,"installed":present,**info})
        return result

def busy():
    with _lock: return any(v.get("status") in {"queued","downloading"} for v in state.values())

def reserve(keys):
    with _lock:
        for key in keys:
            state[key]={"status":"queued","phase":"queued","error":None}

def _windows_downloads():
    return os.name == "nt"

def _matches_blob(path, expected_size, blob):
    """Check LFS SHA-256 or Git blob SHA-1 before accepting legacy bytes."""
    if size(path) != expected_size or not path.is_file(): return False
    if not blob or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}",blob): return False
    digest = hashlib.sha256() if len(blob)==64 else hashlib.sha1()
    if len(blob)==40: digest.update(f"blob {expected_size}\0".encode())
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): digest.update(chunk)
    return digest.hexdigest()==blob

def _download_windows_file(repo, revision, snapshot, cache, name, length, blob, hf_download):
    """Use the public local_dir API; no Windows symlink privilege needed.
    Reuse validated files in place or copy an orphaned completed blob atomically.
    """
    target=snapshot/name
    target.parent.mkdir(parents=True,exist_ok=True)
    if _matches_blob(target,length,blob): return
    cached=cache/"blobs"/blob if blob else None
    if cached and _matches_blob(cached,length,blob):
        temporary=target.with_name(target.name+".smp-copy")
        try:
            shutil.copyfile(cached,temporary)
            os.replace(temporary,target)
        finally:
            temporary.unlink(missing_ok=True)
        return
    # Remove only the invalid required file, not other models or cache contents.
    # Otherwise stale local metadata might cause HF to return the same damaged file.
    if target.is_symlink() or target.is_file(): target.unlink()
    path=Path(hf_download(repo_id=repo,filename=name,revision=revision,local_dir=str(snapshot),
                          cache_dir=str(MODELS/"hf"),token=False))
    if path.resolve()!=target.resolve() or not _matches_blob(target,length,blob):
        raise RuntimeError(f"Model checksum verification failed: {name}")

def _hf_download(key):
    # HTTP mode writes true partial bytes to the existing HF cache. This also
    # lets the old v0.1.1 cache resume instead of downloading a second copy.
    os.environ["HF_HUB_DISABLE_XET"]="1"
    from huggingface_hub import HfApi,snapshot_download,hf_hub_download
    repo=CATALOG[key]["repo"]
    pin=MODELS/(key+".revision")
    info=HfApi().model_info(repo, revision=pin.read_text().strip() if pin.exists() else ("bffb3df5a29440629464e5e839f4d214c8714c3d" if key=="voxcpm" else None), files_metadata=True, token=False)
    revision=info.sha
    if not revision or not re.fullmatch(r"[0-9a-f]{40}",revision): raise RuntimeError("Model revision unavailable")
    pin.write_text(revision,encoding="utf-8")
    cache=MODELS/"hf"/("models--"+repo.replace("/","--"))
    snapshot=cache/"snapshots"/revision
    plan=[]; files={}; blobs={}; windows=_windows_downloads()
    siblings=info.siblings or []
    names={s.rfilename for s in siblings}
    if key in ("whisper","whisper_small"):
        wanted={"config.json","model.bin","tokenizer.json","vocabulary.txt","preprocessor_config.json"}
    elif key in ("voxcpm","gguf"):
        wanted=required_files(key)
    else:
        wanted={"config.json","tokenizer.json","sentencepiece.bpe.model","tokenizer_config.json","special_tokens_map.json","generation_config.json"}
        wanted.add("model.safetensors" if "model.safetensors" in names else "pytorch_model.bin")
    for sibling in siblings:
        if sibling.rfilename not in wanted: continue
        name=sibling.rfilename
        if not name or Path(name).is_absolute() or ".." in Path(name).parts: raise RuntimeError("Invalid model file name")
        length=sibling.size
        if length is None: raise RuntimeError("Model metadata missing size for "+name)
        lfs=sibling.lfs
        blob=(getattr(lfs,"sha256",None) or sibling.blob_id)
        if not blob or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}",blob):
            raise RuntimeError("Model metadata missing valid checksum for "+name)
        paths=[snapshot/name,cache/"blobs"/blob]
        if windows:
            # The local_dir downloader uses an etag-specific partial file.
            # Look it up on every poll, as it may not exist yet.
            paths.append((snapshot/".cache"/"huggingface"/"download",f"*.{blob}.incomplete"))
        else:
            paths.append(cache/"blobs"/(blob+".incomplete"))
        blobs[name]=blob
        files[name]=int(length)
        plan.append((int(length),paths))
    required=required_files(key,names)
    if not required.issubset(files): raise RuntimeError("Model listing missing required files")
    with _lock:
        _plans[key]=plan; _samples.pop(key,None)
    _update(key,phase="transferring")
    if windows:
        # Do not call snapshot_download in HF cache mode on Windows.
        # The local_dir API writes regular files without symbolic links.
        for name,length in files.items():
            _download_windows_file(repo,revision,snapshot,cache,name,length,blobs[name],hf_hub_download)
        path=snapshot
    else:
        path=Path(snapshot_download(repo_id=repo,revision=revision,cache_dir=str(MODELS/"hf"),max_workers=1,token=False,allow_patterns=list(files)))
    _update(key,phase="verifying")
    for name,n in files.items():
        if size(path/name)!=n: raise RuntimeError(f"Incomplete model file: {name}")
        if key in ("gguf","voxcpm") and not windows and not _matches_blob(path/name,n,blobs[name]): raise RuntimeError(f"Model checksum verification failed: {name}")
    return path,revision,files

def _valid_demucs(p):
    if not size(p): return False
    digest=hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): digest.update(chunk)
    return digest.hexdigest().startswith("8726e21a")

def _download_tls_context():
    # Retain system trust (including enterprise roots) and add bundled public CAs.
    import certifi
    context=ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return context

def _demucs_download(key):
    path=MODELS/"torch"/"checkpoints"; path.mkdir(parents=True,exist_ok=True)
    target=path/DEMUCS_FILE
    partial=target.with_suffix(".th.partial")
    # Migrate a previously downloaded Torch Hub checkpoint without re-downloading.
    if not _valid_demucs(target):
        candidates = [MODELS/"torch"/"hub"/"checkpoints"/DEMUCS_FILE,
                      Path.home()/".cache"/"torch"/"hub"/"checkpoints"/DEMUCS_FILE]
        try:
            saved=json.loads(marker(key).read_text(encoding="utf-8"))
            candidates.insert(0,Path(saved["path"])/DEMUCS_FILE)
        except (OSError,ValueError,KeyError,TypeError): pass
        for candidate in candidates:
            if candidate != target and _valid_demucs(candidate):
                shutil.copyfile(candidate, partial)
                os.replace(partial,target)
                break
    if not _valid_demucs(target):
        offset=size(partial)
        req=Request(DEMUCS_URL,headers={"Range":f"bytes={offset}-"} if offset else {})
        with urlopen(req,timeout=60,context=_download_tls_context()) as response:
            length=response.headers.get("Content-Length")
            if response.status==206:
                match=re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)",response.headers.get("Content-Range",""))
                if not match or int(match.group(1))!=offset: raise RuntimeError("Invalid resume response")
                total=int(match.group(3))
            else:
                offset=0; total=int(length) if length else None
            with _lock:
                _plans[key]=[(total,[partial,target])]; _samples.pop(key,None)
            _update(key,phase="transferring")
            with partial.open("ab" if offset else "wb") as output:
                while chunk:=response.read(256*1024):
                    output.write(chunk); output.flush()
        _update(key,phase="verifying")
        if not _valid_demucs(partial):
            partial.unlink(missing_ok=True)
            raise RuntimeError("Demucs checkpoint hash verification failed")
        os.replace(partial,target)
    with _lock: _plans[key]=[(size(target),[target])]
    # Validate that the installed library can actually load the known model.
    _update(key,phase="verifying")
    import torch
    torch.hub.set_dir(str(MODELS/"torch"))
    from demucs.pretrained import get_model
    get_model("htdemucs")
    return path,"htdemucs",{DEMUCS_FILE:size(target)}

def download(key):
    path,revision,files = _demucs_download(key) if key=="separation" else _hf_download(key)
    temp=marker(key).with_suffix(".tmp")
    temp.write_text(json.dumps({"path":str(path),"revision":revision,"files":files}),encoding="utf-8")
    temp.replace(marker(key))

async def install(key):
    _update(key,status="downloading",phase="preparing",error=None)
    try:
        await asyncio.to_thread(download,key)
        _update(key,status="installed",phase="complete",error=None,percent=100)
    except Exception as exc:
        message=str(exc)
        if getattr(exc,"winerror",None)==1314:
            message="Windows denied a symbolic link. Retry using the updated model downloader; existing models are preserved. "+message
        _update(key,status="failed",phase="failed",error=message[:500])

async def install_many(keys):
    for key in keys: await install(key)
