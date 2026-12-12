"""Click-through zoom-assist lens backed by an in-memory screen capture."""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QWidget

from gazeopen.ui.overlay import OverlayWindow
from gazeopen.platform_win.window_probe import exclude_window_from_capture
from gazeopen.zoom import Rect, lens_geometry


class ZoomLens(QWidget):
    def __init__(self, overlay: OverlayWindow, on_cancel: Callable[[], None]) -> None:
        super().__init__()
        self.overlay, self.on_cancel = overlay, on_cancel
        self._pixmap: QPixmap | None = None
        self._source: Rect | None = None
        self._lens: Rect | None = None
        self._hide_for_capture = False
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool |
                            Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._capture)

    @property
    def rects(self) -> tuple[Rect, Rect] | None:
        return (self._source, self._lens) if self._source is not None and self._lens is not None else None

    def begin(self, point: tuple[float, float], screen_size: tuple[int, int], zoom: float) -> None:
        self._source, self._lens = lens_geometry(point, screen_size, zoom)
        screen = QApplication.primaryScreen()
        if screen is None:
            self.on_cancel()
            return
        dpr = screen.devicePixelRatio()
        lx, ly, lw, lh = self._lens
        self.setGeometry(round(lx/dpr), round(ly/dpr), round(lw/dpr), round(lh/dpr))
        self.show()
        self.raise_()
        excluded = self._exclude_from_capture()
        if excluded and self.overlay.capture_excluded:
            self._capture()
        else:
            self.overlay.hide()
            self._hide_for_capture = True
            self.hide()
            self._timer.start(50)

    def _exclude_from_capture(self) -> bool:
        try:
            return exclude_window_from_capture(int(self.winId()))
        except OSError:
            return False

    def _capture(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None or self._source is None:
            self.cancel()
            return
        dpr = screen.devicePixelRatio()
        sx, sy, sw, sh = self._source
        pixmap = screen.grabWindow(0, round(sx/dpr), round(sy/dpr), round(sw/dpr), round(sh/dpr))
        if pixmap.isNull():
            self.cancel()
            return
        self._pixmap = pixmap
        if self._hide_for_capture:
            self._hide_for_capture = False
            self.show()
            self.raise_()
        self.update()
        self.overlay.capture_excluded = self.overlay._exclude_from_capture() if self.overlay.isVisible() else self.overlay.capture_excluded

    def cancel(self) -> None:
        self._timer.stop()
        self._pixmap = None
        self._source = self._lens = None
        self.hide()
        self.on_cancel()

    def hide(self) -> None:
        self._timer.stop()
        self._pixmap = None
        super().hide()

    def paintEvent(self, event: object) -> None:
        del event
        painter = QPainter(self)
        if self._pixmap is not None:
            painter.drawPixmap(self.rect(), self._pixmap)
        painter.setPen(QPen(Qt.GlobalColor.cyan, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(self.rect().adjusted(1, 1, -1, -1))
