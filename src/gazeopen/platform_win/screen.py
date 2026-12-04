"""Primary monitor physical dimensions."""

from __future__ import annotations

import ctypes

from gazeopen.platform_win.dpi import enable_dpi_awareness


def primary_size() -> tuple[int, int]:
    enable_dpi_awareness()
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
