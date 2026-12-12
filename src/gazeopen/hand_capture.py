"""Local hand inference. Only the newest derived sample leaves the worker."""

from __future__ import annotations

import logging
import time
from collections import deque

import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
from PyQt6.QtCore import QThread, pyqtSignal

from gazeopen.capture import CameraCapture
from gazeopen.config import CameraConfig, HandConfig
from gazeopen.hand import HandSample, control_gesture, thumb_and_pinches
from gazeopen.landmarks import FaceLandmarker
from gazeopen.paths import MODEL_PATH

HAND_MODEL = MODEL_PATH.with_name("hand_landmarker.task")


class HandWorker(QThread):
    failed = pyqtSignal(str)

    def __init__(self, camera: CameraConfig, settings: HandConfig) -> None:
        super().__init__()
        self.camera = camera
        self.settings = settings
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
                    tip, pinch, middle_pinch, aperture = None, 0., 0., 0.
                    if result.hand_landmarks:
                        points = result.hand_landmarks[0]
                        height, width = frame.shape[:2]
                        thumb, index, middle, index_base, little_base = (
                            (points[i].x, points[i].y) for i in (4, 8, 12, 5, 17)
                        )
                        tip, pinch, middle_pinch = thumb_and_pinches(
                            thumb, index, middle, index_base, little_base, width, height)
                        if tip is not None:
                            safety, _ = face.detect(frame, t)
                            aperture = safety.aperture if safety.face_found else 0.
                    gesture = control_gesture(
                        [(p.x, p.y, p.z) for p in result.hand_world_landmarks[0]],
                        self.settings.straight_digit_ratio,
                    ) if result.hand_world_landmarks else None
                    self.latest.append(HandSample(t, tip, pinch, aperture, gesture == "pause", gesture == "quit",
                                                  middle_pinch))
        except Exception as exc:
            logging.getLogger("gazeopen").exception("Hand camera worker failed")
            self.failed.emit(str(exc))
