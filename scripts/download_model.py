"""Download a local inference model atomically."""

from __future__ import annotations

import argparse
import hashlib
import os
import tempfile
from pathlib import Path
from urllib.request import urlopen

MODEL_DIR = Path(__file__).resolve().parents[1] / "models"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--model", choices=("face", "hand", "voice"), default="face")
    args = parser.parse_args()
    model = f"{args.model}_landmarker"
    destination = MODEL_DIR / f"{model}.task"
    url = f"https://storage.googleapis.com/mediapipe-models/{model}/{model}/float16/1/{model}.task"
    if args.model == "voice":
        destination = MODEL_DIR / "qwen2.5-1.5b-instruct-q4_k_m.gguf"
        url = ("https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/"
               "91cad51170dc346986eccefdc2dd33a9da36ead9/" + destination.name + "?download=true")
    if destination.exists() and not args.force:
        print(f"Model already exists: {destination}")
        return 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=model, suffix=".tmp", dir=destination.parent)
    os.close(fd)
    temp = Path(name)
    try:
        digest = hashlib.sha256()
        with urlopen(url, timeout=60) as response, temp.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
                digest.update(chunk)
        if args.model == "voice" and digest.hexdigest() != "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e":
            raise RuntimeError("Voice model checksum mismatch")
        if temp.stat().st_size <= 1_000_000:
            raise RuntimeError("Downloaded model is unexpectedly small")
        os.replace(temp, destination)
        print(f"Downloaded model ({destination.stat().st_size} bytes): {destination}")
    finally:
        temp.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
