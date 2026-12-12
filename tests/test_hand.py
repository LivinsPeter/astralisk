from __future__ import annotations

from unittest.mock import Mock, patch

import pytest
from PyQt6.QtWidgets import QApplication

from gazeopen.config import AppConfig, HandConfig
from gazeopen.hand import HandPointer, HandSample, control_gesture, open_hand, thumb_and_pinches
from gazeopen.hand_runtime import HandSession
from gazeopen.platform_win.dpi import enable_dpi_awareness


def calibrated() -> HandPointer:
    pointer = HandPointer(HandConfig(), 0.55)
    for i in range(91):
        action = pointer.update(HandSample(i/30, (.4, .6), .6, .28))
        if i < 90:
            assert action.position is None
    assert action.position == (.5, .5) and not action.click_count
    return pointer


def test_index_closes_pinch_without_moving_thumb_pointer() -> None:
    pointer = calibrated()
    clicks = []
    for frame, index_x in enumerate((.70, .62, .60, .70, .60), 1):
        tip, ratio, middle = thumb_and_pinches((.60, .60), (index_x, .60), (.8, .55), (.52, .70),
                                     (.64, .70), 1280, 720)
        action = pointer.update(HandSample(3 + frame / 30, tip, ratio, .28, middle_pinch=middle))
        assert action.position == pytest.approx((.5, .5))
        clicks.append(action.click_count)
    assert clicks == [False, True, False, False, True]


def test_fixed_box_clamps_and_survives_loss_until_recenter() -> None:
    p = calibrated()
    assert p.update(HandSample(3.1, (.18, .35), .6, .28)).position == pytest.approx((0, 0))
    assert p.update(HandSample(3.2, (.8, .99), .6, .28)).position == (1, 1)
    assert p.update(HandSample(3.3, None, 0, 0)).position is None
    assert p.update(HandSample(3.4, (.4, .6), .6, .28)).position == (.5, .5)
    p.recenter()
    assert p.center is None
    assert p.update(HandSample(3.5, (.4, .6), .6, .28)).position is None


def test_middle_pinch_sends_one_native_double_click_at_thumb() -> None:
    enable_dpi_awareness()
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    with patch("gazeopen.hand_runtime.primary_size", return_value=(101, 101)):
        session = HandSession(AppConfig(), True)
    session.pointer = calibrated()
    session.hotkeys = Mock(quit_hotkey_ready=True)
    session.mouse = Mock()
    session.mouse.position.return_value = (50, 50)
    for frame, middle_x in enumerate((.7, .61, .61, .61, .7), 1):
        tip, index, middle = thumb_and_pinches((.6, .6), (.7, .6), (middle_x, .6),
                                              (.52, .7), (.64, .7), 1280, 720)
        t = 3 + frame/30
        session.worker.latest.append(HandSample(t, tip, index, .28, middle_pinch=middle))
        with patch("gazeopen.hand_runtime.time.monotonic", return_value=t):
            session.tick()
    session.mouse.click.assert_called_once_with(2)
    assert all(move.args == (50, 50) for move in session.mouse.move.call_args_list)
    session.close()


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
    clicks = [p.update(HandSample(3+i/30, (.4, .6), pinch, .28)).click_count
              for i, pinch in enumerate((.2, .3, .19, .6, .2), 1)]
    assert clicks == [True, False, False, False, True]
    assert p.update(HandSample(3.2, (.4, .6), .65, .04)).position is None
    assert p.update(HandSample(3.25, (.4, .6), .65, .28)).position is None
    assert not p.update(HandSample(3.35, (.4, .6), .18, .28)).click_count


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


def test_open_hand_requires_every_digit_extended() -> None:
    joints = [(0., 0., 0.)]
    joints.extend([(-float(i), 1., 0.) for i in range(1, 5)])
    for x in (-1., 0., 1., 2.):
        joints.extend([(x, float(i), 0.) for i in range(2, 6)])
    ratio = HandConfig().straight_digit_ratio
    assert open_hand(joints, ratio)
    assert open_hand([(-y, x, z) for x, y, z in joints], ratio)
    for tip in (4, 8, 12, 16, 20):
        folded = joints.copy()
        folded[tip] = folded[tip - 2]
        assert not open_hand(folded, ratio)
    curled = joints.copy()
    for tip in (8, 12, 16):
        curled[tip] = curled[tip - 2]
    assert control_gesture(curled, ratio) == "quit"
    curled[8] = joints[8]
    assert control_gesture(curled, ratio) is None


def test_quit_pose_needs_uninterrupted_hold_and_works_while_paused() -> None:
    enable_dpi_awareness()
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    with patch("gazeopen.hand_runtime.primary_size", return_value=(101, 101)):
        session = HandSession(AppConfig(), True)
    session.pointer = calibrated()
    session.hotkeys = Mock(quit_hotkey_ready=True)
    session.mouse = Mock()
    session.mouse.position.return_value = (50, 50)

    def frame(t: float, pose: bool) -> None:
        session.worker.latest.append(HandSample(t, (.4, .6), .1, .28, quit_pose=pose))
        with patch("gazeopen.hand_runtime.time.monotonic", return_value=t):
            session.tick()

    with patch.object(session, "hotkey") as command:
        for i in range(10):
            frame(4+i/10, True)
        session.mouse.move.assert_not_called()
        session.mouse.click.assert_not_called()
        session.paused = True
        frame(5., False)
        for i in range(10):
            frame(5.1+i/10, True)
        frame(7., True)  # Tracking gap restarts the hold.
        for i in range(1, 15):
            frame(7+i/10, True)
        command.assert_not_called()
        frame(8.5, True)
        command.assert_called_once_with("quit")
    session.close()


def test_latched_palm_pause_and_linear_response_after_resume() -> None:
    enable_dpi_awareness()
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    with patch("gazeopen.hand_runtime.primary_size", return_value=(101, 101)):
        session = HandSession(AppConfig(), True)
    session.pointer = calibrated()
    session.mouse = Mock()
    session.mouse.position.return_value = (50, 50)
    session.hotkeys = Mock(quit_hotkey_ready=True)
    for t, raised in [(3.1, True), (3.2, False)]:
        session.worker.latest.append(HandSample(t, (.4, .6), .15, .28, raised))
        with patch("gazeopen.hand_runtime.time.monotonic", return_value=t):
            session.tick()
        assert session.paused
        session.mouse.move.assert_not_called()
        session.mouse.click.assert_not_called()
    session.hotkey("toggle")
    assert not session.paused
    assert session.pointer.center == (.4, .6)
    action = session.pointer.update(HandSample(3.3, (.51, .475), .15, .28))
    assert not action.click_count
    assert action.position == pytest.approx((.75, .25))
    edge = session.pointer.update(HandSample(3.31, (.9, .6), .6, .28))
    assert edge.position == (1., .5)
    session.close()


def test_open_palm_toggles_once_per_deliberate_presentation() -> None:
    enable_dpi_awareness()
    app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
    with patch("gazeopen.hand_runtime.primary_size", return_value=(101, 101)):
        session = HandSession(AppConfig(), True)
    session.pointer = calibrated()
    session.hotkeys = Mock(quit_hotkey_ready=True)
    session.mouse = Mock()
    session.mouse.position.return_value = (50, 50)

    def frame(t: float, raised: bool, visible: bool = True) -> None:
        tip = (.4, .6) if visible else None
        session.worker.latest.append(HandSample(t, tip, .15, .28, raised))
        with patch("gazeopen.hand_runtime.time.monotonic", return_value=t):
            session.tick()

    frame(4., True)
    frame(4.1, True)
    frame(4.2, False)
    frame(4.3, False, visible=False)
    frame(4.65, True)
    assert session.paused
    for t in (4.7, 4.8, 4.9, 5.0):
        frame(t, False)
    frame(5.1, True)
    frame(5.2, True)
    assert not session.paused
    session.mouse.move.assert_not_called()
    for t in (5.3, 5.4, 5.5, 5.6):
        frame(t, False)
    session.mouse.move.assert_called_once()
    session.mouse.click.assert_not_called()
    assert session.pointer.center == (.4, .6)
    session.close()
