from __future__ import annotations

import sys

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from gazeopen.platform_win.mouse import Win32Mouse
from gazeopen.platform_win.dpi import enable_dpi_awareness
from gazeopen.platform_win.screen import primary_size
from gazeopen.platform_win.window_probe import window_at_point
from gazeopen.ui.overlay import OverlayWindow


class ClickTarget(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.mouse_events: list[str] = []
        self.setWindowTitle("GazeOpen click-through test target")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.mouse_events.append("press")
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.mouse_events.append("release")
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.mouse_events.append("double")
        event.accept()


@pytest.mark.desktop
@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop only")
def test_overlay_clicks_through_with_two_clicks() -> None:
    enable_dpi_awareness()
    app = QApplication.instance() or QApplication([])
    width, height = primary_size()
    screen = app.primaryScreen()
    assert screen is not None
    target = ClickTarget()
    target.resize(260, 180)
    dpr = screen.devicePixelRatio()
    center_px = (width // 2, height // 2)
    target.move(round(center_px[0] / dpr - target.width() / 2), round(center_px[1] / dpr - target.height() / 2))
    target.show()
    target.raise_()
    target.activateWindow()
    target.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
    overlay = OverlayWindow()
    overlay.set_status("ACTIVE")
    overlay.set_state(float(center_px[0]), float(center_px[1]), 0.0, False)
    expected_overlay = (round(center_px[0]/dpr-overlay.width()/2), round(center_px[1]/dpr-overlay.height()/2))
    assert (overlay.x(), overlay.y()) == expected_overlay
    assert overlay.input_transparent
    assert window_at_point(center_px) == int(target.winId()), "Windows hit-test did not reach the target beneath the overlay"
    mouse = Win32Mouse()
    try:
        QTest.qWait(300)
        assert mouse.move(*center_px)
        QTest.qWait(100)
        assert mouse.click(2)
        QTest.qWait(500)
        app.processEvents()
        expected_sequences = (
            ["press", "release", "press", "release"],
            ["press", "release", "double", "release"],
        )
        assert target.mouse_events in expected_sequences, (
            f"target did not receive both clicks; received events: {target.mouse_events}"
        )
    finally:
        overlay.hide()
        target.close()
        app.processEvents()
