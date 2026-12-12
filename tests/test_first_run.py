from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import Mock

import pytest
from PyQt6.QtWidgets import QMessageBox

from gazeopen import app
from gazeopen.calibration.profile import save_profile
from gazeopen.calibration.setup import setup_key
from gazeopen.config import AppConfig
from tests.test_profile import profile


def test_device_identity_covers_computer_and_ordered_camera_inventory() -> None:
    key = setup_key("pc", [b"internal", b"usb"])
    assert key and key == setup_key("pc", [b"internal", b"usb"])
    assert key != setup_key("pc", [b"usb", b"internal"])
    assert key != setup_key("pc", [b"replacement"])
    assert key != setup_key("other-pc", [b"internal", b"usb"])
    assert setup_key("pc", []) is None


@pytest.mark.parametrize("prior", ["absent", "legacy", "other-camera", "same", "unknown"])
def test_first_run_and_later_launches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prior: str) -> None:
    identity = None if prior == "unknown" else "current-camera"
    monkeypatch.setattr(app, "profiles_dir", lambda: tmp_path)
    monkeypatch.setattr(app, "current_setup", lambda: identity)
    path = tmp_path / "default.json"
    if prior != "absent":
        previous = profile()
        if prior != "legacy":
            previous["setup_key"] = "other" if prior == "other-camera" else identity
        save_profile(previous, path)
    confirm = Mock(return_value=QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "question", confirm)

    def calibrate(points: int, *, preview_after: bool) -> int:
        assert points == 9 and not preview_after
        save_profile(dict(profile(), setup_key=identity), path)
        return 0

    runner = Mock(side_effect=calibrate)
    monkeypatch.setattr(app, "calibrate_gaze", runner)
    result = app._load_or_calibrate(AppConfig(), (1000, 800), logging.getLogger(), False)
    assert result is not None and result["setup_key"] == identity
    assert runner.call_count == confirm.call_count == int(prior != "same")


def test_cancelled_setup_cannot_start_with_old_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    save_profile(profile(), tmp_path / "default.json")
    monkeypatch.setattr(app, "profiles_dir", lambda: tmp_path)
    monkeypatch.setattr(app, "current_setup", lambda: "replacement")
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(app, "calibrate_gaze", lambda *_, **__: 1)
    assert app._load_or_calibrate(AppConfig(), (1000, 800), logging.getLogger(), False) is None


def test_guided_calibration_saves_and_returns_without_preview(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace
    from PyQt6.QtWidgets import QApplication
    from gazeopen import calibrate
    from gazeopen.calibration.profile import load_profile

    calibrate.enable_dpi_awareness()
    qt = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    monkeypatch.setattr(calibrate, "load_config", AppConfig)
    monkeypatch.setattr(calibrate, "primary_size", lambda: (1000, 800))
    monkeypatch.setattr(calibrate, "current_setup", lambda: "camera-A")
    monkeypatch.setattr(calibrate, "profiles_dir", lambda: tmp_path)
    worker = Mock()
    monkeypatch.setattr(calibrate, "CameraWorker", Mock(return_value=worker))
    session = Mock(done=True, failed=False)
    session.view.return_value = ("done", None, 1.)
    session.result.return_value = SimpleNamespace(**profile())
    monkeypatch.setattr(calibrate, "CalibrationSession", Mock(return_value=session))
    preview = Mock()
    monkeypatch.setattr(calibrate, "PreviewWindow", preview)
    assert calibrate.run(preview_after=False) == 0
    saved, reason = load_profile(tmp_path / "default.json", (1000, 800), 0, (1280, 720))
    assert reason is None and saved["setup_key"] == "camera-A"
    worker.stop.assert_called_once()
    preview.assert_not_called()
