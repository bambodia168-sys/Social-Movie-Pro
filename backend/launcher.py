"""PyInstaller entry point: launches the local FastAPI app."""
import os
import uvicorn
if __name__ == "__main__":
    if not os.getenv("SMP_LOCAL_TOKEN"):
        raise SystemExit("Missing SMP_LOCAL_TOKEN")
    uvicorn.run("server:app", host="127.0.0.1", port=8765, access_log=False)
