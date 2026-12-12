"""Native Windows cursor and primary-button injection."""

from __future__ import annotations

import ctypes
import logging
import time
from ctypes import wintypes


ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else wintypes.ULONG


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("data",)
    _fields_ = [("type", wintypes.DWORD), ("data", _INPUTUNION)]


class Win32Mouse:
    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        self._user32.SetCursorPos.restype = wintypes.BOOL
        self._user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        self._user32.GetCursorPos.restype = wintypes.BOOL
        self._user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        self._user32.GetSystemMetrics.restype = ctypes.c_int
        self._user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
        self._user32.SendInput.restype = wintypes.UINT
        self._logger = logger or logging.getLogger("gazeopen")
        self._last_error_log = 0.0

    def _log_failure(self, operation: str) -> None:
        now = time.monotonic()
        if now - self._last_error_log >= 10.0:
            self._logger.warning("%s failed; Windows may be blocking input", operation)
            self._last_error_log = now

    def move(self, x: int, y: int) -> bool:
        ok = bool(self._user32.SetCursorPos(x, y))
        if not ok:
            self._log_failure("SetCursorPos")
        return ok

    def position(self) -> tuple[int, int]:
        point = wintypes.POINT()
        if not self._user32.GetCursorPos(ctypes.byref(point)):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(point.x), int(point.y)

    def click(self, count: int = 1, *, secondary: bool = False) -> bool:
        if count not in (1, 2):
            raise ValueError("click count must be 1 or 2")
        swapped = bool(self._user32.GetSystemMetrics(23))
        down, up = (0x0008, 0x0010) if swapped != secondary else (0x0002, 0x0004)
        events = (INPUT * (count * 2))()
        for index in range(count * 2):
            events[index].type = 0
            events[index].mi = MOUSEINPUT(0, 0, 0, down if index % 2 == 0 else up, 0, 0)
        sent = self._user32.SendInput(len(events), events, ctypes.sizeof(INPUT))
        if sent != len(events):
            self._log_failure("SendInput")
            return False
        return True

    def scroll(self, up: bool) -> bool:
        event = INPUT(type=0)
        event.mi = MOUSEINPUT(0, 0, 120 if up else -120, 0x0800, 0, 0)
        return self._user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT)) == 1
