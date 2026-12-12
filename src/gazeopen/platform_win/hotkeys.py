"""Registered global hotkeys on a dedicated Qt worker thread."""

from __future__ import annotations

import ctypes
import logging
import os
import threading
from ctypes import wintypes

from PyQt6.QtCore import QThread, pyqtSignal

MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
VK_ESCAPE = 0x1B
KEYS = {**{chr(ord("A") + i): ord("A") + i for i in range(26)}, **{str(i): ord(str(i)) for i in range(10)}, "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74, "F6": 0x75, "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B}


def parse_hotkey(value: str) -> tuple[int, int]:
    parts = [part.strip().upper() for part in value.split("+")]
    if len(parts) < 2 or len(set(parts)) != len(parts):
        raise ValueError("hotkey must include modifiers and one key")
    modifiers = 0
    for modifier in parts[:-1]:
        if modifier == "CTRL":
            modifiers |= MOD_CONTROL
        elif modifier == "SHIFT":
            modifiers |= MOD_SHIFT
        else:
            raise ValueError(f"unsupported hotkey modifier: {modifier}")
    if modifiers == 0:
        raise ValueError("hotkey requires at least one modifier")
    key = parts[-1]
    if key not in KEYS:
        raise ValueError(f"unsupported hotkey key: {key}")
    return modifiers | MOD_NOREPEAT, KEYS[key]


class HotkeyThread(QThread):
    activated = pyqtSignal(str)
    registration_error = pyqtSignal(str)
    registered = pyqtSignal(bool)

    def __init__(self, hotkeys: dict[str, str]) -> None:
        super().__init__()
        self._hotkeys = hotkeys
        self._thread_id = 0
        self._ready = threading.Event()
        self._quit_ok = False

    @property
    def quit_hotkey_ready(self) -> bool:
        return self._ready.is_set() and self._quit_ok

    def wait_ready(self, timeout_ms: int = 3000) -> bool:
        return self._ready.wait(timeout_ms / 1000)

    def stop(self) -> None:
        if self._thread_id:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.PostThreadMessageW.restype = wintypes.BOOL
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)

    def run(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        user32.RegisterHotKey.restype = wintypes.BOOL
        user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.UnregisterHotKey.restype = wintypes.BOOL
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = ctypes.c_int
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentThreadId.argtypes = []
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD
        self._thread_id = int(kernel32.GetCurrentThreadId())
        ids = {1: "toggle", 2: "calibrate", 3: "quit"}
        registered: list[int] = []
        try:
            for ident, name in ids.items():
                modifiers, vk = parse_hotkey(self._hotkeys[name])
                ok = bool(user32.RegisterHotKey(None, ident, modifiers, vk))
                if not ok:
                    self.registration_error.emit(f"Could not register {name} hotkey ({self._hotkeys[name]})")
                    if name == "quit":
                        self._quit_ok = False
                    continue
                registered.append(ident)
                if name == "quit":
                    self._quit_ok = True
            self._ready.set()
            self.registered.emit(self._quit_ok)
            message = wintypes.MSG()
            while not self.isInterruptionRequested():
                result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                if result <= 0:
                    break
                if message.message == WM_HOTKEY:
                    name = ids.get(int(message.wParam))
                    if name:
                        self.activated.emit(name)
        except Exception as exc:
            logging.getLogger("gazeopen").exception("Hotkey worker failed")
            self.registration_error.emit(str(exc))
            self._ready.set()
        finally:
            for ident in registered:
                user32.UnregisterHotKey(None, ident)


def arm_quit_watchdog() -> threading.Timer:
    timer = threading.Timer(3.0, os._exit, args=(1,))
    timer.daemon = True
    timer.start()
    return timer


def escape_pressed() -> bool:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    return bool(user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000)
