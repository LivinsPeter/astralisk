"""Click-through voice grid drawn in Qt logical coordinates."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPaintEvent, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from gazeopen.voice_pointer import VoiceTarget


class VoiceGrid(QWidget):
    def __init__(self, target: VoiceTarget) -> None:
        super().__init__()
        self.target = target
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput |
                            Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    def refresh(self) -> None:
        self.setVisible(self.target.grid is not None or self.target.point is not None)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        scale = self.devicePixelRatioF()
        painter.scale(1 / scale, 1 / scale)
        painter.setPen(QPen(QColor("#35E0FF"), scale))
        if self.target.grid is not None:
            for i in range(9):
                cell = self.target.grid.cell(i)
                rect = QRectF(cell.x, cell.y, cell.width, cell.height)
                painter.drawRect(rect)
                if min(cell.width, cell.height) >= painter.fontMetrics().height() * 1.3:
                    label = painter.boundingRect(rect, Qt.AlignmentFlag.AlignCenter, str(i+1))
                    painter.fillRect(label.adjusted(-2, 0, 2, 0), QColor("#152330"))
                    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(i+1))
        if self.target.point is not None:
            x, y = self.target.point
            painter.drawEllipse(QRectF(x-5*scale, y-5*scale, 10*scale, 10*scale))
