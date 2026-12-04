"""Verify webcam delivery, iris landmark indices, and inference performance."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gazeopen.capture import CameraCapture
from gazeopen.landmarks import FaceLandmarker
from gazeopen.paths import MODEL_PATH
from gazeopen.platform_win.dpi import enable_dpi_awareness


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", type=int, default=300)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--camera", type=int, default=0)
    args = parser.parse_args()
    started = time.monotonic()
    face_count = iris_ok = 0
    latencies: list[float] = []
    brightness: list[float] = []
    frame_times: list[float] = []
    frames = 0
    if not MODEL_PATH.exists():
        parser.error(f"Model missing; run scripts\\download_model.py first: {MODEL_PATH}")
    if not args.headless:
        enable_dpi_awareness()
    with CameraCapture(args.camera) as camera, FaceLandmarker(MODEL_PATH) as landmarker:
        while frames < args.frames:
            ok, frame = camera.read(time.monotonic())
            if not ok or frame is None:
                if time.monotonic() - started > 60:
                    break
                continue
            captured_t = time.monotonic()
            frame_times.append(captured_t)
            sample, points = landmarker.detect(frame, captured_t)
            frames += 1
            brightness.append(float(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).mean()))
            latencies.append(sample.inference_ms)
            if sample.face_found and points is not None:
                face_count += 1
                valid = all(min(points[a, 0], points[b, 0]) <= points[i, 0] <= max(points[a, 0], points[b, 0]) for a, b, i in ((33, 133, 468), (362, 263, 473)))
                iris_ok += int(valid)
            if not args.headless:
                display = cv2.flip(frame, 1)
                if points is not None:
                    for idx in (33, 133, 468, 362, 263, 473):
                        x = int(frame.shape[1] - 1 - points[idx, 0])
                        y = int(points[idx, 1])
                        cv2.circle(display, (x, y), 4, (0, 255, 0), -1)
                fps = frames / max(time.monotonic() - started, 1e-9)
                text = f"FPS {fps:.1f}  features {sample.features if sample.features is not None else 'no face'}"
                cv2.putText(display, text, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 1)
                cv2.imshow("GazeOpen camera verification (Q to close)", display)
                if cv2.waitKey(1) & 0xFF in (ord("q"), ord("Q")):
                    break
    elapsed = max(frame_times[-1] - frame_times[0], 1e-9) if len(frame_times) > 1 else 1e-9
    measured_fps = max(len(frame_times) - 1, 0) / elapsed
    face_ratio = face_count / max(frames, 1)
    iris_ratio = iris_ok / max(face_count, 1)
    mean_brightness = statistics.mean(brightness) if brightness else 0.0
    passed = frames > 0 and measured_fps >= 24 and face_ratio >= 0.95 and iris_ratio >= 0.95
    if mean_brightness < 60 or mean_brightness > 200:
        print("Lighting warning: mean brightness outside 60..200", file=sys.stderr)
    print(json.dumps({"frames": frames, "fps": round(measured_fps, 1), "face_ratio": round(face_ratio, 3), "iris_between_corners_ratio": round(iris_ratio, 3), "inference_ms_median": round(statistics.median(latencies), 1) if latencies else 0.0, "brightness_mean": round(mean_brightness, 1), "passed": passed}, separators=(",", ":")))
    if not args.headless:
        cv2.destroyAllWindows()
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
