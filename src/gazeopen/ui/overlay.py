"""Small click-through gaze reticle and dwell progress overlay."""

from __future__ import annotations

import math
import logging
import time

from PyQt6.QtCore import QPoint, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QWidget

from gazeopen.platform_win.window_probe import enable_window_click_through, exclude_window_from_capture


class OverlayWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool |
                 Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.resize(160, 160)
        self._state = "PAUSED"
        self._x = self._y = 0.0
        self._progress = 0.0
        self._held = False
        self._pulse_until = 0.0
        self._last_topmost = 0.0
        self._visible = False
        self.capture_excluded = False
        self.input_transparent = False
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._refresh_topmost)
        self._timer.start()

    def set_state(self, x_px: float, y_px: float, progress: float, held: bool) -> None:
        self._x, self._y = x_px, y_px
        self._progress, self._held = min(max(progress, 0.0), 1.0), held
        screen = QApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen is not None else self.devicePixelRatioF()
        self.move(round(x_px / dpr - self.width() / 2), round(y_px / dpr - self.height() / 2))
        if not self._visible:
            self.show()
            self._visible = True
            try:
                self.input_transparent = enable_window_click_through(int(self.winId()))
            except OSError:
                logging.getLogger("gazeopen").exception("Could not enable native overlay click-through; hiding overlay")
                self.hide()
                return
            self.capture_excluded = self._exclude_from_capture()
        self.update()

    def set_status(self, state: str, held: bool = False) -> None:
        self._state, self._held = state, held
        self.update()

    def pulse(self) -> None:
        self._pulse_until = time.monotonic() + 0.2
        self.update()

    def hide(self) -> None:
        self._visible = False
        super().hide()

    def _exclude_from_capture(self) -> bool:
        try:
            return exclude_window_from_capture(int(self.winId()))
        except OSError:
            return False

    def _refresh_topmost(self) -> None:
        if not self._visible:
            return
        now = time.monotonic()
        if now - self._last_topmost >= 2.0:
            self.raise_()
            self._last_topmost = now
        if now < self._pulse_until:
            self.update()

    def paintEvent(self, event: object) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QPoint(self.width() // 2, self.height() // 2)
        held = self._held or self._state != "ACTIVE"
        color = QColor("#888888" if held else "#35E0FF")
        color.setAlpha(155)
        pen = QPen(color, 2)
        if held:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(center, 14, 14)
        now = time.monotonic()
        if now < self._pulse_until:
            fraction = 1.0 - (self._pulse_until - now) / 0.2
            pulse_pen = QPen(color, 2)
            painter.setPen(pulse_pen)
            radius = 18 + fraction * 20
            color.setAlpha(round(155 * (1.0 - fraction)))
            pulse_pen.setColor(color)
            painter.setPen(pulse_pen)
            painter.drawEllipse(center, round(radius), round(radius))
        for angle in (0, 90, 180, 270):
            radians = math.radians(angle)
            dx, dy = math.cos(radians), math.sin(radians)
            painter.drawLine(round(center.x()+dx*18), round(center.y()+dy*18), round(center.x()+dx*23), round(center.y()+dy*23))
        if not held and self._progress > 0:
            progress_pen = QPen(color, 4)
            painter.setPen(progress_pen)
            painter.drawArc(QRectF(center.x()-24, center.y()-24, 48, 48), 90*16, -round(360*16*self._progress))
