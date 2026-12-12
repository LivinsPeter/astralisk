"""Inspect the native window class chain beneath a screen point."""

from __future__ import annotations

import ctypes
import logging
import math
from functools import lru_cache
from ctypes import wintypes


def class_chain_at(point: tuple[int, int]) -> tuple[str, ...]:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]
    user32.WindowFromPoint.argtypes = [POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    hwnd = user32.WindowFromPoint(POINT(*point))
    chain: list[str] = []
    while hwnd and len(chain) < 32:
        buffer = ctypes.create_unicode_buffer(256)
        if user32.GetClassNameW(hwnd, buffer, len(buffer)):
            chain.append(buffer.value)
        hwnd = user32.GetParent(hwnd)
    return tuple(chain)


def window_at_point(point: tuple[int, int]) -> int:
    """Return the native window Windows hit-tests at a physical screen point."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]
    user32.WindowFromPoint.argtypes = [POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    return int(user32.WindowFromPoint(POINT(*point)) or 0)


def clickable_item_center_near(point: tuple[int, int], radius_px: float) -> tuple[float, float] | None:
    """Find the center of a nearby enabled UI Automation item with an action pattern."""
    import comtypes
    from comtypes import COMError
    from comtypes.client import CreateObject

    initialized = False
    try:
        comtypes.CoInitialize()
        initialized = True
        uia_module = _uia_types()
        automation = CreateObject(uia_module.CUIAutomation, interface=uia_module.IUIAutomation)
        rings = ((0.0, 1), (0.5, 16), (1.0, 32))
        patterns = (
            uia_module.UIA_InvokePatternId,
            uia_module.UIA_SelectionItemPatternId,
            uia_module.UIA_TogglePatternId,
            uia_module.UIA_ExpandCollapsePatternId,
        )
        for fraction, count in rings:
            candidates: list[tuple[float, tuple[float, float]]] = []
            for index in range(count):
                angle = 0.0 if count == 1 else 2.0 * math.pi * index / count
                sample = uia_module.tagPOINT(
                    round(point[0] + radius_px * fraction * math.cos(angle)),
                    round(point[1] + radius_px * fraction * math.sin(angle)),
                )
                try:
                    element = automation.ElementFromPoint(sample)
                    if element is None or not element.CurrentIsEnabled or element.CurrentIsOffscreen:
                        continue
                    clickable = False
                    for pattern_id in patterns:
                        try:
                            clickable = element.GetCurrentPattern(pattern_id) is not None
                        except COMError:
                            continue
                        if clickable:
                            break
                    if not clickable:
                        continue
                    bounds = element.CurrentBoundingRectangle
                    dx = max(bounds.left - point[0], 0, point[0] - bounds.right)
                    dy = max(bounds.top - point[1], 0, point[1] - bounds.bottom)
                    distance = math.hypot(dx, dy)
                    if distance <= radius_px:
                        center = ((bounds.left + bounds.right) / 2, (bounds.top + bounds.bottom) / 2)
                        candidates.append((distance, center))
                except COMError:
                    continue
            if candidates:
                return min(candidates, key=lambda candidate: candidate[0])[1]
    except (COMError, OSError, AttributeError) as exc:
        logging.getLogger("gazeopen").debug("UI Automation target probe unavailable: %s", exc)
        return None
    finally:
        if initialized:
            comtypes.CoUninitialize()
    return None


@lru_cache(maxsize=1)
def _uia_types() -> object:
    """Load generated COM declarations once, on first runtime probe."""
    from comtypes.client import GetModule

    return GetModule("UIAutomationCore.dll")


def exclude_window_from_capture(hwnd: int) -> bool:
    """Set WDA_EXCLUDEFROMCAPTURE on a native Qt window handle."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
    return bool(user32.SetWindowDisplayAffinity(hwnd, 0x11))


def enable_window_click_through(hwnd: int) -> bool:
    """Set the native extended style that passes mouse input to windows below."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    get_style = user32.GetWindowLongPtrW
    get_style.argtypes = [wintypes.HWND, ctypes.c_int]
    get_style.restype = ctypes.c_ssize_t
    set_style = user32.SetWindowLongPtrW
    set_style.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    set_style.restype = ctypes.c_ssize_t
    set_position = user32.SetWindowPos
    set_position.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wintypes.UINT]
    set_position.restype = wintypes.BOOL

    extended_style_index = -20  # GWL_EXSTYLE
    transparent_input = 0x00000020  # WS_EX_TRANSPARENT
    ctypes.set_last_error(0)
    style = get_style(hwnd, extended_style_index)
    if style == 0 and ctypes.get_last_error():
        raise ctypes.WinError(ctypes.get_last_error())
    if style & transparent_input:
        return True
    ctypes.set_last_error(0)
    previous = set_style(hwnd, extended_style_index, style | transparent_input)
    if previous == 0 and ctypes.get_last_error():
        raise ctypes.WinError(ctypes.get_last_error())
    flags = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020  # no move/size/z-order/activate + frame changed
    if not set_position(hwnd, None, 0, 0, 0, 0, flags):
        raise ctypes.WinError(ctypes.get_last_error())
    return True


def choose_clicks(mode: str, class_chain: tuple[str, ...] | list[str]) -> int:
    if mode == "single":
        return 1
    if mode == "double":
        return 2
    if mode != "auto":
        raise ValueError("click mode must be auto, single, or double")
    return 2 if "SHELLDLL_DefView" in class_chain else 1
