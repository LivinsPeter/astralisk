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
    def __init__(self, config: AppConfig, dry_run: bool) -> None:
        super().__init__()
        self.setWindowTitle("Hand pointer" + (" • dry run" if dry_run else ""))
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.config = config
        self.settings = HandConfig()
        self.pointer = HandPointer(self.settings, config.tracking.blink_ratio)
        self.screen_size = primary_size()
        self.mouse = None if dry_run else Win32Mouse()
        self.expected = None
        self.override_until = 0.
        self.paused = config.startup.start_paused
        self.fault = ""
        self.last_frame: float | None = None
        self.watchdog = None
        self.worker = HandWorker(config.camera)
        self.hotkeys = HotkeyThread({"toggle": config.hotkeys.toggle, "calibrate": config.hotkeys.calibrate,
                                     "quit": config.hotkeys.quit})
        self.worker.failed.connect(self.fail)
        self.hotkeys.activated.connect(self.hotkey)
        self.hotkeys.registered.connect(self.start_camera)
        self.hotkeys.registration_error.connect(self.fail)
        self.guide = HandGuide(self.settings)
        self.status = QLabel("Point your index finger and hold it still")
        self.status.setWordWrap(True)
        self.status.setFixedWidth(self.guide.width())
        layout = QVBoxLayout(self)
        layout.addWidget(self.status)
        layout.addWidget(self.guide)
        show = QCheckBox("Show movement box")
        show.setChecked(True)
        show.toggled.connect(self.guide.setVisible)
        layout.addWidget(show)
        for label, action in (("Recenter", "calibrate"), ("Pause / resume", "toggle"), ("Quit", "quit")):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, name=action: self.hotkey(name))
            layout.addWidget(button)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)

    def hotkey(self, name: str) -> None:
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
        if self.paused or override:
            self.pointer.hold()
            self.status.setText("Paused" if self.paused else "Mouse or touchpad in control")
            return
        if sample is None or now - sample.time > self.settings.stale_s:
            if self.last_frame is None or now - self.last_frame > self.settings.stale_s:
                self.pointer.hold()
                self.guide.tip = None
                self.guide.update()
                self.status.setText("Waiting for webcam")
            return
        self.last_frame = sample.time
        action = self.pointer.update(sample)
        self.status.setText(action.status)
        self.guide.tip = sample.tip
        self.guide.center = self.pointer.center or self.pointer.candidate or sample.tip
        self.guide.update()
        if action.position is None:
            return
        x, y = (round(p * (extent - 1)) for p, extent in zip(action.position, self.screen_size))
        if self.mouse is None:
            if action.click:
                logging.getLogger("gazeopen").info("Hand dry-run would click once at (%d, %d)", x, y)
            return
        if not self.mouse.move(x, y):
            self.fail("Windows could not move the pointer")
            return
        self.expected = (x, y)
        if action.click and self.mouse.position() == self.expected and not self.mouse.click(1):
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

    def stop(self) -> None:
        self.timer.stop()
        self.paused = True
        self.worker.requestInterruption()
        self.hotkeys.requestInterruption()
        self.hotkeys.stop()
        self.worker.wait()
        self.hotkeys.wait()
        if self.watchdog is not None:
            self.watchdog.cancel()


def run_hand(app: QApplication, config: AppConfig, dry_run: bool) -> int:
    session = HandSession(config, dry_run)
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
