"""Choose a control mode before starting device input."""

from __future__ import annotations

from PyQt6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout


class ControlPicker(QDialog):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("GazeOpen")
        self.mode = "gaze"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        heading = QLabel("Choose a control")
        font = heading.font()
        font.setBold(True)
        heading.setFont(font)
        layout.addWidget(heading)

        start = QPushButton("Start vision (gaze)")
        start.setDefault(True)
        start.clicked.connect(self.accept)
        layout.addWidget(start)
        hand = QPushButton("Start hand pointer")
        hand.clicked.connect(self.select_hand)
        layout.addWidget(hand)
        voice = QPushButton("Offline voice + hand pointer")
        voice.clicked.connect(self.select_voice)
        layout.addWidget(voice)
        layout.addWidget(QLabel("Move the mouse or touchpad to take over."))

    def select_hand(self) -> None:
        self.mode = "hand"
        self.accept()

    def select_voice(self) -> None:
        self.mode = "voice"
        self.accept()
