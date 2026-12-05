"""OpenCV camera access with bounded retry backoff."""

from __future__ import annotations

import logging
import time

import cv2
import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal


class CameraCapture:
    def __init__(self, index: int = 0, width: int = 1280, height: int = 720, fps: int = 30, logger: logging.Logger | None = None) -> None:
        self.index, self.width, self.height, self.fps = index, width, height, fps
        self.logger = logger or logging.getLogger("gazeopen")
        self._capture: cv2.VideoCapture | None = None
        self._failed_reads = 0
        self._retry_at = 0.0
        self._retry_delay = 1.0

    def _open(self) -> bool:
        for backend in (cv2.CAP_DSHOW, cv2.CAP_MSMF):
            cap = cv2.VideoCapture(self.index, backend)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
                cap.set(cv2.CAP_PROP_FPS, self.fps)
                self._capture = cap
                self.logger.info("Camera opened backend=%s size=%sx%s fps=%s", backend, cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT), cap.get(cv2.CAP_PROP_FPS))
                return True
            cap.release()
        self.logger.warning("Unable to open camera %s", self.index)
        self._retry_at = time.monotonic() + self._retry_delay
        self._retry_delay = min(self._retry_delay * 2, 10.0)
        return False

    def read(self, now: float | None = None) -> tuple[bool, np.ndarray | None]:
        t = time.monotonic() if now is None else now
        if self._capture is None:
            if t < self._retry_at or not self._open():
                return False, None
        assert self._capture is not None
        ok, frame = self._capture.read()
        if ok:
            self._failed_reads = 0
            self._retry_delay = 1.0
            return True, frame
        self._failed_reads += 1
        if self._failed_reads >= 30:
            self._capture.release()
            self._capture = None
            self._failed_reads = 0
            self._retry_at = t + self._retry_delay
            self._retry_delay = min(self._retry_delay * 2, 10.0)
        return False, None

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None

    def __enter__(self) -> CameraCapture:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class CameraWorker(QThread):
    """Own camera and landmarker resources on one worker thread."""

    sample_ready = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, index: int, width: int, height: int, fps: int, model_path: object) -> None:
        super().__init__()
        from pathlib import Path

        self._camera_args = (index, width, height, fps)
        self._model_path = Path(model_path)
        self._stopping = False

    def stop(self) -> None:
        self._stopping = True
        self.requestInterruption()

    def run(self) -> None:
        from gazeopen.landmarks import FaceLandmarker

        try:
            with CameraCapture(*self._camera_args) as camera, FaceLandmarker(self._model_path) as landmarker:
                while not self._stopping and not self.isInterruptionRequested():
                    ok, frame = camera.read(time.monotonic())
                    if not ok or frame is None:
                        self.msleep(5)
                        continue
                    captured_t = time.monotonic()
                    sample, _ = landmarker.detect(frame, captured_t)
                    self.sample_ready.emit(sample)
        except Exception as exc:
            logging.getLogger("gazeopen").exception("Camera worker failed")
            self.failed.emit(str(exc))
