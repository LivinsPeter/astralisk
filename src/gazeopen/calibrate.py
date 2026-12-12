"""Run standalone calibration and filtered gaze preview."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone

import numpy as np
from PyQt6.QtCore import QEventLoop, QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox

from gazeopen.calibration.profile import save_profile
from gazeopen.calibration.session import CalibrationSession
from gazeopen.calibration.setup import current_setup
from gazeopen.calibration.window import CalibrationWindow, PreviewWindow
from gazeopen.capture import CameraWorker
from gazeopen.config import load_config
from gazeopen.filtering import OneEuroFilter
from gazeopen.paths import MODEL_PATH, profiles_dir
from gazeopen.platform_win.dpi import enable_dpi_awareness
from gazeopen.platform_win.screen import primary_size
from gazeopen.types import FaceSample


def run(points: int | None = None, *, preview_after: bool = True) -> int:
    enable_dpi_awareness()
    config = load_config()
    point_count = points or config.calibration.points
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    size = primary_size()
    session = CalibrationSession(size, point_count, config.calibration.head_motion)
    identity = current_setup()
    cancelled = False
    calibration_loop = QEventLoop()
    def cancel() -> None:
        nonlocal cancelled
        cancelled = session.failed = True
        calibration_loop.quit()
    window = CalibrationWindow(cancel)
    window.destroyed.connect(cancel)
    error = ""
    last_sample = time.monotonic()
    def sample_received(sample: FaceSample) -> None:
        nonlocal last_sample
        last_sample = time.monotonic()
        session.add(sample)
    def failed(message: str) -> None:
        nonlocal error
        error = message
        session.failed = True
    def refresh() -> None:
        if time.monotonic() - last_sample > config.calibration.camera_timeout_s:
            failed("No webcam frames arrived. Check camera access, close other camera apps, "
                   "or choose another camera index as described in NEW_USER_SETUP.md.")
        if not session.failed:
            window.set_view(*session.view())
    worker = CameraWorker(config.camera.index, config.camera.width, config.camera.height, config.camera.fps, MODEL_PATH)
    worker.sample_ready.connect(sample_received)
    worker.failed.connect(failed)
    worker.start()
    session.start(time.monotonic())
    timer = QTimer()
    timer.setInterval(16)
    timer.timeout.connect(refresh)
    timer.start()
    timer.timeout.connect(lambda: calibration_loop.quit() if session.done or session.failed else None)
    calibration_loop.exec()
    timer.stop()
    worker.stop()
    worker.wait()
    if session.failed:
        if not cancelled:
            window.close()
            QMessageBox.warning(None, "Calibration stopped", error or
                                "Could not collect enough gaze samples. Face the camera in good light and try again.")
        return 1
    window.destroyed.disconnect(cancel)
    if primary_size() != size or current_setup() != identity:
        window.close()
        QMessageBox.warning(None, "Setup changed", "The screen or camera setup changed. Restart calibration.")
        return 1
    result = session.result()
    profile = {"version": 1, "created_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
               "setup_key": identity, "screen": {"width": size[0], "height": size[1]},
               "camera": {"index": config.camera.index, "width": config.camera.width, "height": config.camera.height},
               "points": result.points, "model": result.model, "aperture_median": result.aperture_median,
               "head_baseline": result.head_baseline, "median_error_px": result.median_error_px, "rating": result.rating}
    save_profile(profile, profiles_dir() / "default.json")
    if not preview_after:
        window.close()
        return 0
    window.set_message(f"Calibration: {result.rating}\nMedian error: {result.median_error_px:.0f} px\nPreview starts in 3 seconds.")
    window.update()
    QTimer.singleShot(3000, window.close)
    QTimer.singleShot(3000, calibration_loop.quit)
    calibration_loop.exec()
    preview = PreviewWindow()
    fx, fy = OneEuroFilter(config.filter.min_cutoff, config.filter.beta, config.filter.d_cutoff), OneEuroFilter(config.filter.min_cutoff, config.filter.beta, config.filter.d_cutoff)
    last_face_t: float | None = None
    filters_reset = False
    def update_preview(sample: FaceSample) -> None:
        nonlocal last_face_t, filters_reset
        if not sample.face_found or sample.features is None:
            if last_face_t is not None and sample.t - last_face_t > 1.0 and not filters_reset:
                fx.reset()
                fy.reset()
                filters_reset = True
            return
        last_face_t = sample.t
        filters_reset = False
        from gazeopen.calibration.model import predict_normalized
        pred = np.clip(predict_normalized(result.model, sample.features)[0], 0, 1)
        preview.set_point((fx(pred[0] * (size[0]-1), sample.t), fy(pred[1] * (size[1]-1), sample.t)))
    worker = CameraWorker(config.camera.index, config.camera.width, config.camera.height, config.camera.fps, MODEL_PATH)
    worker.sample_ready.connect(update_preview)
    worker.start()
    preview_loop = QEventLoop()
    preview.destroyed.connect(preview_loop.quit)
    preview_loop.exec()
    worker.stop()
    worker.wait()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--points", type=int, choices=(5, 9))
    parser.add_argument("--no-preview", action="store_true")
    args = parser.parse_args()
    return run(args.points, preview_after=not args.no_preview)


if __name__ == "__main__":
    raise SystemExit(main())
