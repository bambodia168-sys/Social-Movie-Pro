"""PyInstaller entry point: launches the local FastAPI app."""
import os
import sys
import uvicorn


def self_test_vad():
    """Exercise the exact bundled Silero runtime used for transcription."""
    import numpy as np
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    # Two seconds of silence exercises ONNX inference, not just file presence.
    timestamps = get_speech_timestamps(np.zeros(32000, dtype=np.float32), VadOptions())
    if timestamps:
        raise RuntimeError("VAD unexpectedly found speech in silence")
    print("Bundled Faster Whisper VAD inference passed.", flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test-vad"]:
        self_test_vad()
        sys.exit(0)
    if sys.argv[1:] == ["--self-test-tls"]:
        import ssl
        from model_manager import _download_tls_context
        context = _download_tls_context()
        assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED and context.get_ca_certs()
        print("Bundled TLS trust verification passed.", flush=True)
        sys.exit(0)
    if not os.getenv("SMP_LOCAL_TOKEN"):
        raise SystemExit("Missing SMP_LOCAL_TOKEN")
    uvicorn.run("server:app", host="127.0.0.1", port=8765, access_log=False)
