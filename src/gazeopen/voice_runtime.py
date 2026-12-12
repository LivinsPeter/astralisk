"""Offline command-only pointer, with passive face and manual override gates."""

from __future__ import annotations

import base64
import json
import logging
import math
import sys
import time
from pathlib import Path
from types import TracebackType

from PyQt6.QtCore import QProcess, QProcessEnvironment, QTimer
from PyQt6.QtMultimedia import QMediaDevices
from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QVBoxLayout

from gazeopen.capture import CameraWorker
from gazeopen.config import AppConfig, VoiceConfig
from gazeopen.paths import MODEL_PATH
from gazeopen.platform_win.hotkeys import HotkeyThread, arm_quit_watchdog
from gazeopen.platform_win.mouse import Win32Mouse
from gazeopen.platform_win.screen import primary_size
from gazeopen.platform_win.window_probe import enable_window_click_through
from gazeopen.types import FaceSample
from gazeopen.ui.voice_grid import VoiceGrid
from gazeopen.voice_pointer import ACTIONS, COMMANDS, VoiceTarget


def recognizer_args(script: str) -> list[str]:
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    return ["-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]


class VoiceSession(QDialog):
    def __init__(self, config: AppConfig, dry_run: bool, aperture: float) -> None:
        super().__init__()
        self.setWindowTitle("Voice pointer" + (" • dry run" if dry_run else ""))
        self.config = config
        self.settings = VoiceConfig()
        self.dry_run = dry_run
        self.threshold = aperture * config.tracking.blink_ratio
        self.target = VoiceTarget(primary_size())
        self.grid = VoiceGrid(self.target)
        self.grid.setGeometry(QApplication.primaryScreen().geometry())
        self.mouse = Win32Mouse()
        self.expected = self.mouse.position()
        self.override_until = 0.
        self.block_until = 0.
        self.last_sample = -math.inf
        self.eyes_open = False
        self.blinking = False
        self.active = False
        self.ready = False
        self.fault = False
        self.hearing = False
        self.speech_start = -math.inf
        self.eligible = False
        self.pending: tuple[str, float] | None = None
        self.watchdog = None
        self.status = QLabel("Starting offline speech recognition…")
        layout = QVBoxLayout(self)
        layout.addWidget(self.status)
        layout.addWidget(QLabel("Say “resume pointer”, then “show grid”.\n"
                                "Say one through nine to aim or refine. Nudge left, right, up or down.\n"
                                "Say click, double click, right click, scroll up or scroll down.\n"
                                "Say “pause pointer” or “quit pointer”."))
        quit_button = QPushButton("Quit")
        quit_button.clicked.connect(self.reject)
        layout.addWidget(quit_button)
        self.ear = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("GAZEOPEN_COMMANDS", json.dumps(COMMANDS))
        env.insert("GAZEOPEN_CONFIDENCE", str(self.settings.pointer_confidence))
        self.ear.setProcessEnvironment(env)
        self.ear.readyReadStandardOutput.connect(self.read_commands)
        self.ear.errorOccurred.connect(lambda _: self.fail("Speech listener unavailable"))
        self.ear.finished.connect(lambda *_: self.fail("Speech listener stopped. Check microphone access and English speech settings."))
        cam = config.camera
        self.camera = CameraWorker(cam.index, cam.width, cam.height, cam.fps, MODEL_PATH)
        self.camera.sample_ready.connect(self.sample)
        self.camera.failed.connect(self.fail)
        self.hotkeys = HotkeyThread(vars(config.hotkeys))
        self.hotkeys.activated.connect(self.shortcut)
        self.hotkeys.registration_error.connect(self.fail)
        self.hotkeys.registered.connect(self.start_workers)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)

    def start_workers(self, registered: bool) -> None:
        if not registered or self.fault:
            self.fail("Quit shortcut unavailable")
            return
        if not enable_window_click_through(int(self.grid.winId())):
            self.fail("Grid cannot pass clicks to the desktop")
            return
        script = Path(__file__).with_name("voice_listen.ps1").read_text(encoding="utf-8")
        self.ear.start("powershell.exe", recognizer_args(script))
        self.camera.start()
        self.timer.start(self.settings.poll_ms)

    def clear(self) -> None:
        self.eligible = self.hearing = False
        self.pending = None
        self.target.clear()
        self.grid.refresh()

    def fail(self, reason: str) -> None:
        if self.fault:
            return
        self.fault = True
        self.active = False
        self.clear()
        self.status.setText("Paused • " + reason)

    def set_active(self, value: bool) -> None:
        self.clear()
        self.active = value and self.ready and not self.fault and self.hotkeys.quit_hotkey_ready
        self.status.setText("Active • say “show grid”" if self.active else "Paused • say “resume pointer”")

    def shortcut(self, name: str) -> None:
        if name == "quit":
            self.active = False
            self.clear()
            self.watchdog = arm_quit_watchdog()
            self.reject()
        elif name == "toggle" and not self.fault:
            self.set_active(not self.active)

    def poll(self) -> None:
        if self.fault:
            return
        if not self.hotkeys.isRunning() or not self.hotkeys.quit_hotkey_ready:
            self.fail("Quit shortcut unavailable")
            return
        actual = self.mouse.position()
        now = time.monotonic()
        if (math.dist(actual, self.expected) > self.config.safety.manual_override_px
                or (now < self.override_until and actual != self.expected)):
            self.expected = actual
            self.override_until = now + self.config.safety.manual_override_ms / 1000
            self.clear()
            self.status.setText("Mouse takeover • say “show grid” again after movement stops")

    def permitted(self, now: float) -> bool:
        return (self.active and self.ready and not self.fault and self.hotkeys.quit_hotkey_ready
                and self.hotkeys.isRunning() and self.eyes_open and now >= max(self.block_until, self.override_until)
                and 0 <= now - self.last_sample <= self.settings.stale_s)

    def read_commands(self) -> None:
        while self.ear.canReadLine() and not self.fault:
            packet = json.loads(bytes(self.ear.readLine()))
            self.packet(packet)

    def packet(self, packet: dict) -> None:
        self.poll()
        if self.fault:
            return
        event = packet["event"]
        now = time.monotonic()
        if event == "ready":
            self.ready = True
            self.set_active(False)
        elif event == "start":
            self.pending = None
            self.hearing = True
            self.speech_start = now
            self.eligible = self.permitted(now)
        elif event == "rejected":
            self.hearing = self.eligible = False
            self.status.setText("Command unclear • please repeat")
        elif event == "command":
            command = packet["text"]
            heard = self.hearing and now - self.speech_start <= self.settings.max_command_s
            allowed = self.eligible
            self.eligible = self.hearing = False
            if not heard or command not in COMMANDS or not (self.settings.pointer_confidence <= packet["confidence"] <= 1):
                self.status.setText("Command unclear • please repeat")
            elif command == "quit pointer":
                self.shortcut("quit")
            elif command in ("pause pointer", "resume pointer"):
                self.set_active(command == "resume pointer")
            elif allowed and self.permitted(now):
                self.pending = (command, now)
            else:
                self.status.setText("Command held • resume pointer, face the camera and repeat")

    def sample(self, face: FaceSample) -> None:
        if self.fault:
            return
        now = time.monotonic()
        if not (0 <= now - face.t <= self.settings.stale_s) or face.t <= self.last_sample:
            self.eligible = False
            self.pending = None
            return
        if face.t - self.last_sample > self.settings.stale_s:
            self.eligible = False
            self.pending = None
        self.last_sample = face.t
        self.eyes_open = (face.face_found and face.features is not None and math.isfinite(face.aperture)
                          and face.aperture >= self.threshold)
        if not self.eyes_open:
            self.blinking = True
            self.eligible = False
            self.pending = None
            return
        if self.blinking:
            self.block_until = now + self.settings.post_blink_s
            self.blinking = False
        if self.pending is None:
            return
        command, received = self.pending
        if face.t < received:
            return
        self.pending = None
        self.poll()
        if self.permitted(now) and now - received <= self.settings.stale_s:
            self.dispatch(command)

    def dispatch(self, command: str) -> None:
        moved = self.target.aim(command)
        point = self.target.point
        if moved and point is not None and not self.dry_run:
            if not self.mouse.move(*point) or self.mouse.position() != point:
                self.fail("Windows could not place the cursor on the target")
                return
            self.expected = point
        elif command in ACTIONS:
            if point is None or (not self.dry_run and self.mouse.position() != point):
                self.clear()
                self.status.setText("Select a target with “show grid” first")
                return
            if not self.dry_run:
                if command.startswith("scroll"):
                    ok = self.mouse.scroll(command == "scroll up")
                else:
                    ok = self.mouse.click(2 if command == "double click" else 1, secondary=command == "right click")
                if not ok:
                    self.fail("Windows could not send the action")
                    return
            self.target.grid = None
        self.grid.refresh()
        self.status.setText(("Dry run • " if self.dry_run else "Active • ") + command)

    def stop(self) -> None:
        self.fault = True
        self.active = False
        self.timer.stop()
        self.grid.close()
        self.ear.kill()
        self.camera.stop()
        self.hotkeys.requestInterruption()
        self.hotkeys.stop()
        self.ear.waitForFinished()
        self.camera.wait()
        self.hotkeys.wait()
        if self.watchdog is not None:
            self.watchdog.cancel()


def run_voice(app: QApplication, config: AppConfig, dry_run: bool, aperture: float) -> int:
    session = VoiceSession(config, dry_run, aperture)
    previous = sys.excepthook

    def pause_on_error(kind: type[BaseException], exc: BaseException, trace: TracebackType | None) -> None:
        logging.getLogger("gazeopen").error("Voice pointer error", exc_info=(kind, exc, trace))
        session.fail(str(exc))

    def screen_changed(*_: object) -> None:
        session.fail("Primary screen changed. Restart the voice pointer.")

    devices = QMediaDevices(session)
    devices.videoInputsChanged.connect(lambda: session.fail("Camera setup changed. Restart the voice pointer."))
    screen = app.primaryScreen()
    app.primaryScreenChanged.connect(screen_changed)
    screen.geometryChanged.connect(screen_changed)
    screen.logicalDotsPerInchChanged.connect(screen_changed)
    sys.excepthook = pause_on_error
    try:
        session.hotkeys.start()
        session.exec()
    finally:
        session.stop()
        sys.excepthook = previous
        app.primaryScreenChanged.disconnect(screen_changed)
        screen.geometryChanged.disconnect(screen_changed)
        screen.logicalDotsPerInchChanged.disconnect(screen_changed)
    return 0
