"""Set process DPI awareness before any coordinate or GUI API use."""

from __future__ import annotations

import ctypes


def enable_dpi_awareness() -> str:
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = ctypes.c_int
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per-monitor-v2"
    except (AttributeError, OSError):
        pass
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_long
        if shcore.SetProcessDpiAwareness(2) == 0:
            return "per-monitor"
    except (AttributeError, OSError):
        pass
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetProcessDPIAware.argtypes = []
    user32.SetProcessDPIAware.restype = ctypes.c_int
    user32.SetProcessDPIAware()
    return "system"
