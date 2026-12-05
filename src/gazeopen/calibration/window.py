"""Full-screen calibration and gaze preview windows."""

from __future__ import annotations

import math
from collections.abc import Callable

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QKeyEvent, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QWidget


class CalibrationWindow(QWidget):
    def __init__(self, cancelled: Callable[[], None]) -> None:
        super().__init__()
        self._cancelled = cancelled
        self._phase, self._target, self._fraction = "instructions", (0.5, 0.5), 0.0
        self._started_ms = 0
        self._message: str | None = None
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet("background:#0B0F14;")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.showFullScreen()
        self._pulse_timer = QTimer(self)
        self._pulse_timer.timeout.connect(self.update)
        self._pulse_timer.start(33)

    def set_view(self, phase: str, target: tuple[float, float] | None, fraction: float) -> None:
        self._phase, self._target, self._fraction = phase, target, fraction
        self.update()

    def set_message(self, message: str) -> None:
        self._message = message
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._cancelled()
            self.close()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event: object) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(Qt.GlobalColor.white))
        if self._message is not None:
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._message)
        elif self._phase == "instructions":
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Look at each dot as it appears.\nCalibration starts shortly. Press Esc to cancel.")
        elif self._target is not None:
            dpr = self.devicePixelRatioF()
            x = self._target[0] * (self.width() * dpr - 1) / dpr
            y = self._target[1] * (self.height() * dpr - 1) / dpr
            pulse = 1.0 + 0.18 * math.sin(self._pulse_timer.remainingTime() / 33)
            radius = max(5, int(12 * (1 - self._fraction * 0.35) * pulse))
            painter.setPen(QPen(Qt.GlobalColor.cyan, 2))
            painter.drawEllipse(int(x-radius), int(y-radius), radius*2, radius*2)
            painter.setBrush(Qt.GlobalColor.cyan)
            painter.drawEllipse(int(x-3), int(y-3), 6, 6)
            painter.setPen(QPen(Qt.GlobalColor.white))
            instructions = "Keep looking at the dot and slowly turn your head left, right, up and down." if self._phase == "head" else "Look at each dot as it appears. Press Esc to cancel."
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, instructions)


class PreviewWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._point: tuple[float, float] | None = None
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet("background:#0B0F14;")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.showFullScreen()

    def set_point(self, point: tuple[float, float]) -> None:
        self._point = point
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event: object) -> None:
        del event
        if self._point is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(Qt.GlobalColor.cyan, 2))
        dpr = self.devicePixelRatioF()
        x, y = self._point[0] / dpr, self._point[1] / dpr
        painter.drawEllipse(int(x-8), int(y-8), 16, 16)

