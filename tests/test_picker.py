from __future__ import annotations

from unittest.mock import patch

import pytest
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QPushButton

from gazeopen import app as runtime
from gazeopen.platform_win.dpi import enable_dpi_awareness
from gazeopen.ui.picker import ControlPicker


@pytest.mark.parametrize("mode", ["close", "gaze", "hand", "voice"])
def test_terminal_picker_starts_only_selected_mode(mode: str) -> None:
    enable_dpi_awareness()
    qt = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    choices: dict[str, bool] = {}

    def choose() -> None:
        picker = qt.activeModalWidget()
        if not isinstance(picker, ControlPicker):
            qt.exit(1)
            return
        buttons = picker.findChildren(QPushButton)
        choices.update((button.text(), button.isEnabled()) for button in buttons)
        if mode != "close":
            label = {"hand": "Start hand pointer", "gaze": "Start vision (gaze)",
                     "voice": "Start voice pointer"}[mode]
            next(button for button in buttons if button.text() == label).click()
        else:
            picker.close()

    with (patch.object(runtime, "SingleInstance") as guard,
          patch.object(runtime, "configure_logging") as logging_setup,
          patch.object(runtime, "QApplication", return_value=qt),
          patch.object(runtime, "load_config") as config,
          patch("gazeopen.hand_runtime.run_hand", return_value=0) as hand,
          patch("gazeopen.voice_runtime.run_voice", return_value=0) as voice,
          patch.object(runtime, "primary_size", return_value=(100, 100)),
          patch.object(runtime, "_load_or_calibrate", return_value={"aperture_median": .3, "setup_key": "pc"}) as profile,
          patch.object(runtime, "_run_gaze", return_value=0) as gaze):
        guard.return_value.already_running = False
        QTimer.singleShot(0, choose)
        assert runtime.run(dry_run=True, recalibrate=True, sensitivity="low") == 0
        if mode == "gaze":
            gaze.assert_called_once_with(qt, logging_setup.return_value, True, True, "low")
        else:
            gaze.assert_not_called()
        if mode == "hand":
            hand.assert_called_once_with(qt, config.return_value, True)
        else:
            hand.assert_not_called()
        if mode == "voice":
            voice.assert_called_once_with(qt, config.return_value, True, .3)
            profile.assert_called_once()
        else:
            voice.assert_not_called()
        guard.return_value.close.assert_called_once()
    assert choices == {"Start vision (gaze)": True, "Start voice pointer": True,
                       "Start hand pointer": True}
