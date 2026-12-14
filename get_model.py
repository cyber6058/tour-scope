"""Download the pinned open model on explicit request. No Hugging Face login required."""

import hashlib
import os
import shutil
import urllib.request
from pathlib import Path

REV = "91cad51170dc346986eccefdc2dd33a9da36ead9"
FILE = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
SHA = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"
SIZE = 1_117_320_736
MODEL = Path(__file__).resolve().parent / "local" / FILE


def checked(path):
    if not path.is_file() or path.stat().st_size != SIZE:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == SHA


def main():
    if checked(MODEL):
        print("Model verified.")
        return
    if MODEL.exists():
        raise SystemExit(
            "Unexpected model at the destination. Inspect it before continuing."
        )
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    part = MODEL.with_suffix(".part")
    if part.exists() and part.stat().st_size >= SIZE and not checked(part):
        raise SystemExit("Invalid partial file.")
    n = part.stat().st_size if part.exists() else 0
    if n < SIZE:
        if shutil.disk_usage(MODEL.parent).free < SIZE - n + 1024**3:
            raise SystemExit("Insufficient free space.")
        url = f"https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/{REV}/{FILE}?download=true"
        req = urllib.request.Request(url, headers={"Range": f"bytes={n}-"} if n else {})
        with urllib.request.urlopen(req, timeout=90) as r:
            if not r.url.startswith("https://"):
                raise SystemExit("Expected HTTPS")
            if r.status == 206 and not r.headers.get("Content-Range", "").startswith(
                f"bytes {n}-"
            ):
                raise SystemExit("Wrong download range.")
            with part.open("ab" if r.status == 206 else "wb") as f:
                shutil.copyfileobj(r, f, 1024 * 1024)
    if not checked(part):
        raise SystemExit("Model verification failed. Do not load the partial file.")
    os.replace(part, MODEL)
    print("Verified", FILE, SHA)


if __name__ == "__main__":
    main()
