"""Local hand inference. Only the newest derived sample leaves the worker."""

from __future__ import annotations

import logging
import time
from collections import deque
from math import dist

import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
from PyQt6.QtCore import QThread, pyqtSignal

from gazeopen.capture import CameraCapture
from gazeopen.config import CameraConfig
from gazeopen.hand import HandSample
from gazeopen.landmarks import FaceLandmarker
from gazeopen.paths import MODEL_PATH

HAND_MODEL = MODEL_PATH.with_name("hand_landmarker.task")


class HandWorker(QThread):
    failed = pyqtSignal(str)

    def __init__(self, camera: CameraConfig) -> None:
        super().__init__()
        self.camera = camera
        self.latest: deque[HandSample] = deque(maxlen=1)

    def run(self) -> None:
        c = self.camera
        try:
            options = vision.HandLandmarkerOptions(
                base_options=python.BaseOptions(model_asset_buffer=HAND_MODEL.read_bytes()),
                running_mode=vision.RunningMode.VIDEO, num_hands=1,
            )
            with (vision.HandLandmarker.create_from_options(options) as hands,
                  FaceLandmarker(MODEL_PATH) as face,
                  CameraCapture(c.index, c.width, c.height, c.fps) as camera):
                last_ms = -1
                while not self.isInterruptionRequested():
                    ok, frame = camera.read()
                    if not ok or frame is None:
                        self.msleep(10)
                        continue
                    t = time.monotonic()
                    ts = max(last_ms + 1, int(t * 1000))
                    last_ms = ts
                    image = mp.Image(image_format=mp.ImageFormat.SRGB,
                                     data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                    result = hands.detect_for_video(image, ts)
                    tip, pinch, aperture = None, 0., 0.
                    if result.hand_landmarks:
                        points = result.hand_landmarks[0]
                        height, width = frame.shape[:2]
                        pixels = [(p.x * width, p.y * height) for p in points]
                        palm_width = dist(pixels[5], pixels[17])
                        if palm_width > 0:
                            tip = (1 - points[8].x, points[8].y)
                            pinch = dist(pixels[8], pixels[4]) / palm_width
                            safety, _ = face.detect(frame, t)
                            aperture = safety.aperture if safety.face_found else 0.
                    self.latest.append(HandSample(t, tip, pinch, aperture))
        except Exception as exc:
            logging.getLogger("gazeopen").exception("Hand camera worker failed")
            self.failed.emit(str(exc))
