"""Offline speech turns and brief, in-memory dialogue in the hand panel."""

from __future__ import annotations

import base64
import json
import re
import sys
from importlib.util import find_spec
from pathlib import Path

from PyQt6.QtCore import QProcess, QTimer, Qt, pyqtSignal
from PyQt6.QtTextToSpeech import QTextToSpeech
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from gazeopen.config import VoiceConfig
from gazeopen.voice_local import VOICE_MODEL


def command_for(text: str) -> str | None:
    words = re.sub(r"\s+", " ", text.casefold().strip().rstrip(".!?").replace("-", " "))
    words = words.removeprefix("please ").removesuffix(" please")
    phrases = {
        "click": ("click", "click here", "click this", "select this"),
        "double": ("double click", "double click here", "open this", "open this one"),
        "right": ("right click", "right click here", "show me the options for this"),
        "scroll_up": ("scroll up", "scroll up here"),
        "scroll_down": ("scroll down", "scroll down here"),
        "pause": ("pause", "pause pointer", "pause the pointer"),
        "resume": ("resume", "resume pointer", "resume the pointer"),
        "cancel": ("cancel", "never mind"),
    }
    return next((name for name, aliases in phrases.items() if words in aliases), None)


class VoicePanel(QWidget):
    began = pyqtSignal()
    command = pyqtSignal(str)
    cancelled = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self.phase = "idle"
        self.reply_done = False
        self.muted_reply = False
        self.playing = False
        self.sentences: list[str] = []
        self.status = QLabel("Offline conversation")
        self.caption = QLabel()
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.caption.setWordWrap(True)
        self.caption.setFixedWidth(280)
        self.interrupt = QPushButton("Stop spoken reply")
        self.interrupt.setEnabled(False)
        layout = QVBoxLayout(self)
        for widget in (self.status, self.caption, self.interrupt):
            layout.addWidget(widget)
        self.speaker = QTextToSpeech("sapi", self)
        self.speaker.stateChanged.connect(self.speech_state)
        self.interrupt.clicked.connect(self.stop_reply)
        self.model = QProcess(self)
        self.ear = QProcess(self)
        for proc in (self.model, self.ear):
            proc.errorOccurred.connect(lambda error, p=proc: self.error(p.errorString()))
        self.model.readyReadStandardOutput.connect(self.model_data)
        self.model.finished.connect(lambda *_: self.error("Local language model stopped"))
        self.ear.readyReadStandardOutput.connect(self.heard)
        self.ear.finished.connect(self.ear_finished)

    def start(self) -> None:
        if find_spec("llama_cpp") is None:
            self.error("Install the optional offline voice runtime following the README.")
            return
        if not VOICE_MODEL.is_file():
            self.error(r"Install the model with scripts\download_model.py --model voice")
            return
        self.phase = "loading"
        self.status.setText("Loading local voice model…")
        self.model.start(sys.executable, ["-u", "-m", "gazeopen.voice_local"])

    def error(self, detail: str) -> None:
        if self.phase in ("stopped", "error"):
            return
        self.phase = "error"
        self.cancelled.emit()
        self.failed.emit(detail)
        self.status.setText("Voice unavailable")
        self.caption.setText(detail)
        self.speaker.stop()
        self.ear.kill()
        self.model.kill()

    def listen(self) -> None:
        if self.phase != "next" or self.ear.state() != QProcess.ProcessState.NotRunning:
            return
        self.phase = "starting"
        self.status.setText("Opening microphone…")
        script = Path(__file__).with_name("offline_listen.ps1").read_text(encoding="utf-8")
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        self.ear.start("powershell.exe", ["-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded])

    def next_turn(self) -> None:
        self.phase = "next"
        QTimer.singleShot(0, self.listen)

    def model_data(self) -> None:
        while self.model.canReadLine():
            packet = json.loads(bytes(self.model.readLine()))
            if self.phase == "loading" and packet.get("ready"):
                self.next_turn()
            elif self.phase in ("thinking", "speaking"):
                if "sentence" in packet:
                    if not self.muted_reply:
                        self.sentences.append(packet["sentence"])
                    self.caption.setText((self.caption.text() + " " + packet["sentence"]).strip())
                if packet.get("done"):
                    self.reply_done = True
                self.play_next()

    def stop_reply(self) -> None:
        self.sentences.clear()
        self.muted_reply = True
        self.interrupt.setEnabled(False)
        self.speaker.stop()
        self.playing = False
        self.play_next()

    def play_next(self) -> None:
        if self.phase not in ("speaking", "thinking") or self.playing:
            return
        if self.speaker.state() == QTextToSpeech.State.Error:
            self.error("Windows voice playback unavailable")
        elif self.speaker.state() == QTextToSpeech.State.Ready:
            if self.sentences:
                self.phase = "speaking"
                self.status.setText("Speaking • microphone off")
                self.interrupt.setEnabled(True)
                self.playing = True
                self.speaker.say(self.sentences.pop(0))
            elif self.reply_done:
                self.interrupt.setEnabled(False)
                self.next_turn()

    def speech_state(self, state: QTextToSpeech.State) -> None:
        if state == QTextToSpeech.State.Ready:
            self.playing = False
            QTimer.singleShot(0, self.play_next)
        elif self.phase in ("speaking", "thinking") and state == QTextToSpeech.State.Error:
            self.error("Windows voice playback failed")

    def heard(self) -> None:
        while self.ear.canReadLine():
            packet = json.loads(bytes(self.ear.readLine()))
            if self.phase not in ("starting", "listening"):
                continue
            event = packet["event"]
            if event == "listening":
                self.phase = "listening"
                self.status.setText("Listening • offline")
            elif event == "start":
                self.began.emit()
            elif event == "result":
                text = packet["text"].strip()
                action = command_for(text)
                if not text or (action is not None and packet["confidence"] < VoiceConfig().command_confidence):
                    self.cancelled.emit()
                    self.caption.setText("I didn’t catch that. Please try again.")
                    self.next_turn()
                    continue
                self.caption.setText(text)
                if action is not None:
                    self.command.emit(action)
                    self.next_turn()
                else:
                    self.cancelled.emit()
                    self.phase = "thinking"
                    self.reply_done = self.muted_reply = False
                    self.caption.setText(f"You: {text}\n")
                    self.status.setText("Thinking locally…")
                    self.model.write((json.dumps({"text": text}) + "\n").encode("utf-8"))

    def ear_finished(self, code: int, _: QProcess.ExitStatus) -> None:
        if self.phase in ("error", "stopped"):
            return
        self.heard()
        if code or self.phase in ("starting", "listening"):
            self.error("Windows speech recognition could not listen. Check the default microphone, "
                       "desktop microphone permissions and installed Windows speech language.")
        elif self.phase == "next":
            self.listen()

    def shutdown(self) -> None:
        self.phase = "stopped"
        self.speaker.stop()
        for proc in (self.ear, self.model):
            if proc.state() != QProcess.ProcessState.NotRunning:
                proc.kill()
                proc.waitForFinished(1500)
