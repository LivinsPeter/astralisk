from __future__ import annotations

import ctypes
import sys

import pytest

from gazeopen.platform_win.mouse import INPUT, Win32Mouse


def test_input_layout_is_40_bytes_on_windows_x64() -> None:
    if sys.platform == "win32" and ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(INPUT)==40


class FakeFunction:
    def __init__(self,result:int=0)->None: self.result=result; self.calls=[]; self.argtypes=None; self.restype=None
    def __call__(self,*args): self.calls.append(args); return self.result


def test_click_sends_down_up_pairs_in_one_sendinput_call() -> None:
    mouse=object.__new__(Win32Mouse)
    metrics=FakeFunction(0); send=FakeFunction(4)
    mouse._user32=type("User32",(),{"GetSystemMetrics":metrics,"SendInput":send})()
    mouse._logger=__import__("logging").getLogger("test")
    mouse._last_error_log=0.0
    assert mouse.click(2)
    assert len(send.calls)==1
    count,events,size=send.calls[0]
    assert count==4 and size==ctypes.sizeof(INPUT)
    assert [event.mi.dwFlags for event in events]==[0x0002,0x0004,0x0002,0x0004]


@pytest.mark.desktop
@pytest.mark.skipif(sys.platform!="win32",reason="Windows desktop only")
def test_mouse_move_roundtrip_and_restore() -> None:
    from gazeopen.platform_win.mouse import Win32Mouse
    from gazeopen.platform_win.screen import primary_size
    mouse=Win32Mouse(); original=mouse.position(); width,height=primary_size()
    try:
        for x,y in ((10,10),(width//2,height//2),(width-10,10),(10,height-10),(width-10,height-10)):
            assert mouse.move(x,y)
            actual=mouse.position()
            assert abs(actual[0]-x)<=1 and abs(actual[1]-y)<=1
    finally:
        mouse.move(*original)
