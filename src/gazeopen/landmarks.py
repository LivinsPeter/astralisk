"""MediaPipe Tasks API wrapper for iris landmarks and head pose."""

from __future__ import annotations

import time
from pathlib import Path

import mediapipe as mp
import numpy as np
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

from gazeopen.features import extract
from gazeopen.types import FaceSample


class FaceLandmarker:
    def __init__(self, model_path: Path) -> None:
        model_bytes = model_path.read_bytes()
        options = vision.FaceLandmarkerOptions(
            base_options=python.BaseOptions(model_asset_buffer=model_bytes),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            min_face_detection_confidence=0.5,
            min_face_presence_confidence=0.5,
            min_tracking_confidence=0.5,
            output_facial_transformation_matrixes=True,
        )
        self._task = vision.FaceLandmarker.create_from_options(options)
        self._last_ts = -1

    def detect(self, frame_bgr: np.ndarray, captured_t: float) -> tuple[FaceSample, np.ndarray | None]:
        started = time.monotonic()
        height, width = frame_bgr.shape[:2]
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        now_ms = int(captured_t * 1000)
        ts = max(now_ms, self._last_ts + 1)
        self._last_ts = ts
        result = self._task.detect_for_video(image, ts)
        elapsed = (time.monotonic() - started) * 1000
        if not result.face_landmarks:
            return FaceSample(captured_t, False, None, 0.0, elapsed), None
        landmarks = result.face_landmarks[0]
        points = np.asarray([(p.x * width, p.y * height) for p in landmarks], dtype=float)
        matrix = np.asarray(result.facial_transformation_matrixes[0], dtype=float)
        features = extract(points, matrix)
        return FaceSample(captured_t, True, features, float(features[2]), elapsed), points

    def close(self) -> None:
        self._task.close()

    def __enter__(self) -> FaceLandmarker:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


import cv2
