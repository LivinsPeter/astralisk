from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import Mock, patch

import pytest
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTextToSpeech import QTextToSpeech

from gazeopen.config import AppConfig
from gazeopen.hand import HandSample
from gazeopen.hand_runtime import HandSession
from gazeopen.platform_win.dpi import enable_dpi_awareness
from gazeopen.voice_panel import VoicePanel, command_for


@pytest.mark.parametrize("phrase, intent", [
    ("Please right-click here.", "right"), ("Open this one", "double"),
    ("How do I right-click here?", None), ("Don't click here", None),
    ("Please scroll down", "scroll_down"), ("click here and delete", None),
    ("click 5", None),
])
def test_only_complete_spoken_commands_request_input(phrase: str, intent: str | None) -> None:
    assert command_for(phrase) == intent


def test_model_completion_waits_for_actual_end_of_playback() -> None:
    panel = Mock()
    panel.phase = "thinking"
    panel.playing = False
    panel.sentences = ["A reply."]
    panel.reply_done = True
    # On Windows SAPI can still report Ready immediately after say().
    panel.speaker.state.return_value = QTextToSpeech.State.Ready
    VoicePanel.play_next(panel)
    VoicePanel.play_next(panel)
    panel.speaker.say.assert_called_once_with("A reply.")
    panel.next_turn.assert_not_called()


@pytest.fixture
def hand() -> Iterator[HandSession]:
    enable_dpi_awareness()
    qt = QApplication.instance() or QApplication(["tests", "-platform", "offscreen"])
    with patch("gazeopen.hand_runtime.primary_size", return_value=(101, 101)):
        session = HandSession(AppConfig(), True)
    session.hotkeys = Mock(quit_hotkey_ready=True)
    session.mouse = Mock()
    session.mouse.position.return_value = (50, 50)
    for i in range(91):
        frame(session, i/30)
    session.mouse.reset_mock()
    yield session
    session.close()


def frame(session: HandSession, t: float, tip: tuple[float, float] | None = (.5, .5),
          aperture: float = .28) -> None:
    session.worker.latest.append(HandSample(t, tip, .8, aperture))
    with patch("gazeopen.hand_runtime.time.monotonic", return_value=t):
        session.tick()


def begin(session: HandSession) -> None:
    with patch("gazeopen.hand_runtime.time.monotonic", return_value=3.01):
        session.begin_utterance()
    assert session.target == (50, 50)


def test_spoken_right_click_uses_original_target_once(hand: HandSession) -> None:
    begin(hand)
    frame(hand, 3.05, (.6, .55))
    hand.mouse.move.assert_not_called()
    hand.voice_command("right")
    frame(hand, 3.1, (.61, .55))
    hand.mouse.move.assert_called_once_with(50, 50)
    hand.mouse.click.assert_called_once_with(1, secondary=True)
    frame(hand, 3.15)
    assert hand.mouse.click.call_count == 1


@pytest.mark.parametrize("reason", ["override", "blink", "lost", "stale", "paused", "quit-hotkey"])
def test_pending_voice_action_discarded_on_hold(hand: HandSession, reason: str) -> None:
    begin(hand)
    hand.voice_command("double")
    if reason == "override":
        hand.mouse.position.return_value = (90, 10)
    if reason == "paused":
        hand.hotkey("toggle")
    if reason == "quit-hotkey":
        hand.hotkeys.quit_hotkey_ready = False
    frame(hand, 4.1 if reason == "stale" else 3.1,
          None if reason == "lost" else (.5, .5), .01 if reason == "blink" else .28)
    assert hand.target is None
    hand.mouse.click.assert_not_called()


def test_secondary_and_wheel_events_use_native_input() -> None:
    from gazeopen.platform_win.mouse import INPUT, Win32Mouse
    import ctypes
    mouse = object.__new__(Win32Mouse)
    mouse._user32 = Mock()
    mouse._user32.GetSystemMetrics.return_value = 0
    mouse._user32.SendInput.return_value = 2
    assert mouse.click(secondary=True)
    count, events, _ = mouse._user32.SendInput.call_args.args
    assert count == 2 and [e.mi.dwFlags for e in events] == [8, 16]
    mouse._user32.SendInput.return_value = 1
    assert mouse.scroll(False)
    count, ptr, _ = mouse._user32.SendInput.call_args.args
    event = ctypes.cast(ptr, ctypes.POINTER(INPUT))[0]
    assert count == 1 and event.mi.dwFlags == 0x0800
    assert ctypes.c_int32(event.mi.mouseData).value == -120
