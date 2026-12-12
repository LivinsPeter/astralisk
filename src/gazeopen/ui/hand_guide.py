"""A camera-free diagram of the fixed box and fingertip."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPaintEvent, QPainter
from PyQt6.QtWidgets import QWidget

from gazeopen.config import HandConfig
from gazeopen.hand import Point


class HandGuide(QWidget):
    def __init__(self, config: HandConfig) -> None:
        super().__init__()
        self.config = config
        self.tip: Point | None = None
        self.center: Point | None = None
        self.setFixedSize(240, 144)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#18232d"))
        w, h = self.width(), self.height()
        if self.center is not None:
            bw, bh = self.config.box_width, self.config.box_height
            x, y = self.center
            painter.setPen(QColor("#35e0ff"))
            painter.drawRect(QRectF((x-bw/2)*w, (y-bh/2)*h, bw*w, bh*h))
        if self.tip is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("white"))
            painter.drawEllipse(QPointF(self.tip[0]*w, self.tip[1]*h), 4, 4)
