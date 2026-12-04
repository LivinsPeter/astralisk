"""Download the MediaPipe FaceLandmarker model atomically."""

from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path
from urllib.request import urlopen

URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
DESTINATION = Path(__file__).resolve().parents[1] / "models" / "face_landmarker.task"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if DESTINATION.exists() and not args.force:
        print(f"Model already exists: {DESTINATION}")
        return 0
    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="face_landmarker.", suffix=".tmp", dir=DESTINATION.parent)
    os.close(fd)
    temp = Path(name)
    try:
        with urlopen(URL, timeout=60) as response, temp.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
        if temp.stat().st_size <= 1_000_000:
            raise RuntimeError("Downloaded model is unexpectedly small")
        os.replace(temp, DESTINATION)
        print(f"Downloaded model ({DESTINATION.stat().st_size} bytes): {DESTINATION}")
    finally:
        temp.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
