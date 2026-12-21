"""Verify the compiled sidecar on the native build host without AI downloads."""
import os
import json
import secrets
import sys
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request

root = Path(__file__).resolve().parents[1]
suffix = ".exe" if os.name == "nt" else ""
arch = {"AMD64":"x64","x86_64":"x64","arm64":"arm64"}.get(__import__("platform").machine())
system = "win" if os.name == "nt" else "mac"
resources = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else root
media = resources / "bin" / system / arch
engine = resources / ("backend" if len(sys.argv) == 2 else "dist-backend") / ("backend-engine" + suffix)
for name in ("ffmpeg", "ffprobe"):
    subprocess.run([str(media / (name + suffix)), "-version"], check=True)
if not (media / "THIRD_PARTY_NOTICES.txt").is_file():
    raise RuntimeError("Missing bundled media notice")
token = secrets.token_hex(32)
with tempfile.TemporaryDirectory() as scratch:
    env = dict(os.environ, SMP_HOME=scratch, SMP_LOCAL_TOKEN=token,
               SMP_FFMPEG=str(media / ("ffmpeg" + suffix)),
               SMP_FFPROBE=str(media / ("ffprobe" + suffix)))
    env["PATH"] = str(media) + os.pathsep + env.get("PATH", "")
    if not (engine.parent / "_internal" / "voxcpm_worker.py").is_file():
        raise RuntimeError("Missing optional VoxCPM2 worker from frozen resources")
    # Test ONNX inference inside the compiled binary itself, including mounted/copied
    # macOS bundles and NSIS-installed Windows resources. No model download required.
    subprocess.run([str(engine), "--self-test-vad"], env=env, check=True, timeout=120)
    subprocess.run([str(engine), "--self-test-tls"], env=env, check=True, timeout=120)
    subprocess.run([str(engine), "--self-test-voice-isolation", sys.executable], env=env, check=True, timeout=150)
    proc = subprocess.Popen([str(engine)], env=env)
    try:
        for _ in range(90):
            if proc.poll() is not None:
                raise RuntimeError(f"Engine exited with code {proc.returncode}")
            try:
                with urllib.request.urlopen("http://127.0.0.1:8765/health", timeout=2) as reply:
                    assert json.load(reply)["service"] == "social-movie-pro"
                break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError("Compiled backend health check timed out")
        request = urllib.request.Request("http://127.0.0.1:8765/models", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(request, timeout=10) as reply:
            assert reply.status == 200
            json.load(reply)
        request = urllib.request.Request("http://127.0.0.1:8765/system", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(request, timeout=10) as reply:
            info=json.load(reply)
            assert info["ai_settings"]["tts_engine"]=="edge"
            assert set(info["voice_runtimes"])=={"gguf","voxcpm"}
            assert info.get("ram_bytes",0)>0
        print("Compiled backend health, models and optional engine settings passed.")
    finally:
        proc.terminate()
        try: proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
