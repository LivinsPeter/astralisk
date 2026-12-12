from __future__ import annotations

from unittest.mock import Mock, patch

import numpy as np
import pytest
from PyQt6.QtWidgets import QApplication

from gazeopen.config import AppConfig
from gazeopen.types import FaceSample
from gazeopen.voice_pointer import NUMBERS, Region, VoiceTarget
from gazeopen.voice_runtime import VoiceSession


@pytest.mark.parametrize("size", [(101, 73), (1920, 1080), (410, 221)])
def test_grid_covers_each_pixel_and_refines_without_drift(size: tuple[int, int]) -> None:
    grid = Region(0, 0, *size)
    cells = [grid.cell(i) for i in range(9)]
    assert sum(c.width*c.height for c in cells) == size[0]*size[1]
    assert cells[-1].x + cells[-1].width == size[0]
    assert cells[-1].y + cells[-1].height == size[1]
    aim = VoiceTarget(size)
    assert not aim.aim("nine")
    aim.aim("show grid")
    assert aim.aim("nine")
    assert aim.point == cells[-1].center()
    while aim.grid:
        assert aim.aim(NUMBERS[-1])
    for command in ("nudge right", "nudge down") * 5:
        aim.aim(command)
    assert aim.point == (size[0]-1, size[1]-1)
    aim.aim("cancel grid")
    assert not aim.aim("nudge left")


@pytest.fixture
def session() -> VoiceSession:
    qt = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    with (patch("gazeopen.voice_runtime.primary_size", return_value=(99, 99)),
          patch("gazeopen.voice_runtime.Win32Mouse") as mouse):
        mouse.return_value.position.return_value = (49, 49)
        panel = VoiceSession(AppConfig(), False, .3)
    panel.hotkeys = Mock(quit_hotkey_ready=True)
    panel.grid = Mock()
    panel._qt_ref = qt
    panel.ready = True
    panel.set_active(True)
    return panel


def face(t: float, aperture: float = .3, visible: bool = True) -> FaceSample:
    return FaceSample(t, visible, np.ones(9) if visible else None, aperture, 12.)


def speak(panel: VoiceSession, text: str, confidence: float = .98) -> None:
    panel.packet({"event": "start"})
    panel.packet({"event": "command", "text": text, "confidence": confidence})


@pytest.mark.parametrize("reason", ["blink", "face lost", "stale", "confidence", "quit shortcut",
                                     "paused", "override", "wrong target", "unrecognized", "fault"])
def test_real_click_requires_every_gate(session: VoiceSession, reason: str) -> None:
    with patch("gazeopen.voice_runtime.time.monotonic", return_value=10.03):
        session.target.point = (49, 49)
        session.sample(face(10.02))
        session.packet({"event": "start"})
        if reason == "quit shortcut":
            session.hotkeys.quit_hotkey_ready = False
        if reason == "paused":
            session.set_active(False)
        if reason == "fault":
            session.fail("microphone stopped")
        if reason in ("override", "wrong target"):
            session.mouse.position.return_value = (88, 88) if reason == "override" else (50, 49)
        session.packet({"event": "command", "confidence": .1 if reason == "confidence" else .99,
                        "text": "don't click" if reason == "unrecognized" else "click"})
    with patch("gazeopen.voice_runtime.time.monotonic", return_value=10.8 if reason == "stale" else 10.05):
        session.sample(face(10.04, .01 if reason == "blink" else .3, reason != "face lost"))
    session.mouse.click.assert_not_called()


@pytest.mark.parametrize("dry", [False, True])
def test_navigation_and_single_dispatch_after_fresh_frame(session: VoiceSession, dry: bool) -> None:
    session.dry_run = dry
    with patch("gazeopen.voice_runtime.time.monotonic", side_effect=lambda: current[0]):
        current = [10.]
        session.sample(face(10.))
        speak(session, "show grid")
        current[0] += .05
        session.sample(face(current[0]))
        speak(session, "five")
        current[0] += .05
        session.sample(face(current[0]))
        assert session.target.point == (49, 49)
        speak(session, "double click")
        session.mouse.click.assert_not_called()
        for _ in range(2):
            current[0] += .05
            session.sample(face(current[0]))
        if dry:
            session.mouse.click.assert_not_called()
            session.mouse.move.assert_not_called()
        else:
            session.mouse.move.assert_called_once_with(49, 49)
            session.mouse.click.assert_called_once_with(2, secondary=False)


@pytest.mark.desktop
def test_native_voice_grid_passes_hit_test_to_underlying_window() -> None:
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QWidget
    from gazeopen.platform_win.dpi import enable_dpi_awareness
    from gazeopen.platform_win.screen import primary_size
    from gazeopen.platform_win.window_probe import enable_window_click_through, window_at_point
    from gazeopen.ui.voice_grid import VoiceGrid

    enable_dpi_awareness()
    app = QApplication.instance() or QApplication([])
    screen = app.primaryScreen()
    model = VoiceTarget(primary_size())
    target = QWidget()
    target.setGeometry(screen.geometry().center().x()-100, screen.geometry().center().y()-60, 200, 120)
    grid = VoiceGrid(model)
    try:
        target.show()
        target.raise_()
        grid.setGeometry(screen.geometry())
        assert enable_window_click_through(int(grid.winId()))
        model.aim("show grid")
        grid.refresh()
        QTest.qWait(250)
        assert window_at_point(model.screen.center()) == int(target.winId())
    finally:
        grid.close()
        target.close()


def test_camera_gap_during_speech_invalidates_the_command(session: VoiceSession) -> None:
    session.target.point = (49, 49)
    with patch("gazeopen.voice_runtime.time.monotonic", return_value=10.):
        session.sample(face(10.))
        session.packet({"event": "start"})
    with patch("gazeopen.voice_runtime.time.monotonic", return_value=11.):
        session.sample(face(11.))
        session.packet({"event": "command", "text": "click", "confidence": .99})
    with patch("gazeopen.voice_runtime.time.monotonic", return_value=11.05):
        session.sample(face(11.05))
    session.mouse.click.assert_not_called()
