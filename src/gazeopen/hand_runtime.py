"""GUI lifetime and guarded Windows input for the hand pointer."""

from __future__ import annotations

import logging
import sys
import time
from math import dist
from types import TracebackType

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtWidgets import QApplication, QCheckBox, QDialog, QLabel, QPushButton, QVBoxLayout

from gazeopen.config import AppConfig, HandConfig
from gazeopen.hand import HandPointer
from gazeopen.hand_capture import HAND_MODEL, HandWorker
from gazeopen.platform_win.hotkeys import HotkeyThread, arm_quit_watchdog
from gazeopen.platform_win.mouse import Win32Mouse
from gazeopen.platform_win.screen import primary_size
from gazeopen.ui.hand_guide import HandGuide


class HandSession(QDialog):
    def __init__(self, config: AppConfig, dry_run: bool, *, voice: bool = False) -> None:
        super().__init__()
        self.setWindowTitle(("Offline voice + hand" if voice else "Hand pointer") + (" • dry run" if dry_run else ""))
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.config = config
        self.settings = HandConfig()
        self.pointer = HandPointer(self.settings, config.tracking.blink_ratio)
        self.screen_size = primary_size()
        self.mouse = None if dry_run else Win32Mouse()
        self.expected = None
        self.override_until = 0.
        self.paused = config.startup.start_paused
        self.palm_latched = False
        self.release_started: float | None = None
        self.last_release = float("-inf")
        self.fault = ""
        self.last_frame: float | None = None
        self.watchdog = None
        self.quit_started: float | None = None
        self.last_quit_pose = float("-inf")
        self.worker = HandWorker(config.camera, self.settings)
        self.hotkeys = HotkeyThread({"toggle": config.hotkeys.toggle, "calibrate": config.hotkeys.calibrate,
                                     "quit": config.hotkeys.quit})
        self.worker.failed.connect(self.fail)
        self.hotkeys.activated.connect(self.hotkey)
        self.hotkeys.registered.connect(self.start_camera)
        self.hotkeys.registration_error.connect(self.fail)
        self.guide = HandGuide(self.settings)
        self.status = QLabel("Aim with your thumb and hold it still")
        self.status.setWordWrap(True)
        self.status.setFixedWidth(self.guide.width())
        layout = QVBoxLayout(self)
        layout.addWidget(self.status)
        layout.addWidget(self.guide)
        show = QCheckBox("Show movement box")
        show.setChecked(True)
        show.toggled.connect(self.guide.setVisible)
        layout.addWidget(show)
        layout.addWidget(QLabel("Open all five fingers to pause or resume."))
        layout.addWidget(QLabel("Hold only thumb and pinky up to quit."))
        for label, action in (("Recenter", "calibrate"), ("Pause / resume", "toggle"), ("Quit", "quit")):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, name=action: self.hotkey(name))
            layout.addWidget(button)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.voice = None
        self.target: tuple[int, int] | None = None
        self.voice_click: str | None = None
        self.aim: tuple[int, int] | None = None
        if voice:
            from gazeopen.voice_panel import VoicePanel
            self.voice = VoicePanel()
            layout.addWidget(self.voice)
            self.voice.began.connect(self.begin_utterance)
            self.voice.command.connect(self.voice_command)
            self.voice.cancelled.connect(self.clear_target)
            self.voice.failed.connect(self.fail)

    def clear_target(self) -> None:
        self.target = self.voice_click = self.aim = None

    def begin_utterance(self) -> None:
        if self.last_frame is not None and time.monotonic() - self.last_frame <= self.settings.stale_s:
            self.target = self.aim

    def voice_command(self, name: str) -> None:
        if self.fault:
            return
        point_command = name in ("click", "double", "right", "scroll_up", "scroll_down")
        if point_command and self.target is not None:
            self.voice_click = name
            return
        self.clear_target()
        if name in ("pause", "resume") and self.paused != (name == "pause"):
            self.hotkey("toggle")
        elif point_command and self.voice is not None:
            self.voice.caption.setText("Aim at a target with hand control active and try again.")

    def hotkey(self, name: str) -> None:
        self.clear_target()
        self.pointer.hold()
        if name == "quit":
            self.timer.stop()
            self.watchdog = arm_quit_watchdog()
            self.reject()
        elif name == "toggle":
            self.paused = not self.paused
        elif name == "calibrate":
            self.pointer.recenter()

    def fail(self, message: str) -> None:
        self.clear_target()
        self.fault = message
        self.paused = True
        self.pointer.hold()
        self.status.setText("Paused • " + message)

    def display_changed(self, *_: object) -> None:
        self.fail("Display changed. Restart Hand pointer to set a new box.")

    def tick(self) -> None:
        now = time.monotonic()
        if self.fault:
            return
        if not self.hotkeys.quit_hotkey_ready or not self.hotkeys.isRunning():
            self.fail("Quit shortcut unavailable. Close this window and try again.")
            return
        override = False
        if self.mouse is not None:
            actual = self.mouse.position()
            if self.expected is None:
                self.expected = actual
            if dist(actual, self.expected) > self.config.safety.manual_override_px:
                self.override_until = now + self.config.safety.manual_override_ms / 1000
                self.expected = actual
            override = now < self.override_until
        sample = self.worker.latest.pop() if self.worker.latest else None
        if now - self.last_quit_pose > self.settings.stale_s or override:
            self.quit_started = None
        if sample is not None:
            if sample.quit_pose and not override and now - sample.time <= self.settings.stale_s:
                self.clear_target()
                self.release_started = None
                self.pointer.hold()
                if self.quit_started is None:
                    self.quit_started = sample.time
                self.last_quit_pose = sample.time
                self.status.setText("Quit? Keep holding to confirm, or release to cancel.")
                if sample.time - self.quit_started >= self.settings.quit_hold_s:
                    self.hotkey("quit")
                return
            self.quit_started = None
        elif self.quit_started is not None:
            return
        if sample is not None and now - sample.time <= self.settings.stale_s:
            if sample.open_palm:
                if not self.palm_latched and (not override or not self.paused):
                    self.hotkey("toggle")
                self.palm_latched = True
                self.release_started = None
            elif sample.tip is None:
                self.release_started = None
            elif self.palm_latched:
                if self.release_started is None or sample.time - self.last_release > self.settings.stale_s:
                    self.release_started = sample.time
                self.last_release = sample.time
                if sample.time - self.release_started >= self.settings.palm_release_s:
                    self.palm_latched = False
                    self.release_started = None
        if self.palm_latched:
            self.clear_target()
            self.pointer.hold()
            self.status.setText("Paused" if self.paused else "Resumed • relax your hand to aim")
            return
        if self.paused or override:
            self.clear_target()
            self.pointer.hold()
            self.status.setText("Paused" if self.paused else "Mouse or touchpad in control")
            return
        if sample is None or now - sample.time > self.settings.stale_s:
            if self.last_frame is None or now - self.last_frame > self.settings.stale_s:
                self.clear_target()
                self.pointer.hold()
                self.guide.tip = None
                self.guide.update()
                self.status.setText("Waiting for webcam")
            return
        if self.last_frame is not None and sample.time - self.last_frame > self.settings.stale_s:
            self.clear_target()
        self.last_frame = sample.time
        action = self.pointer.update(sample)
        self.status.setText(action.status)
        self.guide.tip = sample.tip
        self.guide.center = self.pointer.center or self.pointer.candidate or sample.tip
        self.guide.update()
        if action.position is None:
            self.clear_target()
            return
        x, y = (round(p * (extent - 1)) for p, extent in zip(action.position, self.screen_size))
        clicks = action.click_count
        secondary = False
        scroll = None
        if self.target is not None:
            x, y = self.target
            if self.voice_click is None:
                self.status.setText("Holding spoken target")
                return
            secondary = self.voice_click == "right"
            clicks = 2 if self.voice_click == "double" else 1
            if self.voice_click in ("scroll_up", "scroll_down"):
                scroll = self.voice_click == "scroll_up"
                clicks = 0
            self.clear_target()
        self.aim = (x, y)
        if self.mouse is None:
            if scroll is not None:
                logging.getLogger("gazeopen").info("Dry-run scroll %s at (%d, %d)", "up" if scroll else "down", x, y)
            if clicks:
                logging.getLogger("gazeopen").info("Dry-run %s click x%d at (%d, %d)",
                                                   "secondary" if secondary else "primary", clicks, x, y)
            return
        if not self.mouse.move(x, y):
            self.fail("Windows could not move the pointer")
            return
        self.expected = (x, y)
        if scroll is not None and self.mouse.position() == self.expected:
            if not self.mouse.scroll(scroll):
                self.fail("Windows could not scroll")
        if clicks and self.mouse.position() == self.expected:
            ok = self.mouse.click(clicks, secondary=True) if secondary else self.mouse.click(clicks)
            if not ok:
                self.fail("Windows could not send the click")

    def start(self) -> None:
        if not HAND_MODEL.is_file():
            self.fail(r"Install the hand model with .\.venv\Scripts\python.exe scripts\download_model.py --model hand")
            return
        self.hotkeys.start()

    def start_camera(self, quit_ready: bool) -> None:
        if self.fault:
            return
        if not quit_ready:
            self.fail("Quit shortcut unavailable. Close this window and try again.")
            return
        self.worker.start()
        self.timer.start(self.settings.poll_ms)
        if self.voice is not None:
            self.voice.start()

    def stop(self) -> None:
        self.timer.stop()
        if self.voice is not None:
            self.voice.shutdown()
        self.paused = True
        self.worker.requestInterruption()
        self.hotkeys.requestInterruption()
        self.hotkeys.stop()
        self.worker.wait()
        self.hotkeys.wait()
        if self.watchdog is not None:
            self.watchdog.cancel()


def run_hand(app: QApplication, config: AppConfig, dry_run: bool, *, voice: bool = False) -> int:
    session = HandSession(config, dry_run, voice=voice)
    screen = app.primaryScreen()
    app.primaryScreenChanged.connect(session.display_changed)
    if screen is not None:
        screen.geometryChanged.connect(session.display_changed)
    previous = sys.excepthook

    def pause_on_error(kind: type[BaseException], exc: BaseException, trace: TracebackType | None) -> None:
        logging.getLogger("gazeopen").error("Hand pointer error", exc_info=(kind, exc, trace))
        session.fail(str(exc))

    sys.excepthook = pause_on_error
    try:
        session.start()
        session.exec()
    finally:
        session.stop()
        sys.excepthook = previous
    return 0
