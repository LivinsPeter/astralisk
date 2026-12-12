from __future__ import annotations

from unittest.mock import Mock, patch

import pytest
from PyQt6.QtWidgets import QApplication

from gazeopen.config import AppConfig, HandConfig
from gazeopen.hand import HandPointer, HandSample
from gazeopen.hand_runtime import HandSession
from gazeopen.platform_win.dpi import enable_dpi_awareness


def calibrated() -> HandPointer:
    pointer = HandPointer(HandConfig(), 0.55)
    for i in range(91):
        action = pointer.update(HandSample(i/30, (.4, .6), .6, .28))
        if i < 90:
            assert action.position is None
    assert action.position == (.5, .5) and not action.click
    return pointer


def test_fixed_box_clamps_and_survives_loss_until_recenter() -> None:
    p = calibrated()
    assert p.update(HandSample(3.1, (.18, .35), .6, .28)).position == pytest.approx((0, 0))
    assert p.update(HandSample(3.2, (.8, .99), .6, .28)).position == (1, 1)
    assert p.update(HandSample(3.3, None, 0, 0)).position is None
    assert p.update(HandSample(3.4, (.4, .6), .6, .28)).position == (.5, .5)
    p.recenter()
    assert p.center is None
    assert p.update(HandSample(3.5, (.4, .6), .6, .28)).position is None


def test_countdown_requires_continuous_steady_interior_fingertip() -> None:
    p = HandPointer(HandConfig(), .55)
    for i in range(120):
        assert p.update(HandSample(i/30, (.05, .5), .6, .28)).position is None
    for i in range(60):
        p.update(HandSample(4+i/30, (.4, .6), .6, .28))
    for i in range(60):
        assert p.update(HandSample(6+i/30, (.5, .6), .6, .28)).position is None
    assert p.update(HandSample(15, (.5, .6), .6, .28)).position is None


def test_pinch_hysteresis_and_holds_require_new_release() -> None:
    p = calibrated()
    clicks = [p.update(HandSample(3+i/30, (.4, .6), pinch, .28)).click
              for i, pinch in enumerate((.2, .3, .19, .6, .2), 1)]
    assert clicks == [True, False, False, False, True]
    assert p.update(HandSample(3.2, (.4, .6), .65, .04)).position is None
    assert p.update(HandSample(3.25, (.4, .6), .65, .28)).position is None
    assert not p.update(HandSample(3.35, (.4, .6), .18, .28)).click


def test_manual_override_blocks_move_and_discards_pinch() -> None:
    enable_dpi_awareness()
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    with patch("gazeopen.hand_runtime.primary_size", return_value=(100, 100)):
        session = HandSession(AppConfig(), True)
    session.pointer = calibrated()
    session.mouse = Mock()
    session.expected = (50, 50)
    session.mouse.position.return_value = (90, 10)
    session.hotkeys = Mock(quit_hotkey_ready=True)
    for t in (3.1, 4., 5.):
        session.worker.latest.append(HandSample(t, (.4, .6), .1, .28))
        with patch("gazeopen.hand_runtime.time.monotonic", return_value=t):
            session.tick()
        session.mouse.move.assert_not_called()
    session.worker.latest.append(HandSample(5.2, (.4, .6), .1, .28))
    with patch("gazeopen.hand_runtime.time.monotonic", return_value=5.2):
        session.tick()
    session.mouse.move.assert_called_once()
    session.mouse.click.assert_not_called()
    session.close()
