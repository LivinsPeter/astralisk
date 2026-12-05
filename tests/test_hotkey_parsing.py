from __future__ import annotations

import pytest

from gazeopen.platform_win.hotkeys import MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, parse_hotkey


def test_valid_hotkeys() -> None:
    assert parse_hotkey("ctrl+shift+e")== (MOD_CONTROL|MOD_SHIFT|MOD_NOREPEAT, ord("E"))
    assert parse_hotkey("ctrl+f12")[1]==0x7B


@pytest.mark.parametrize("value",["ctrl+wat","ctrl+shift","e","ctrl+e+shift","ctrl+ctrl+e"])
def test_invalid_hotkeys_raise(value: str) -> None:
    with pytest.raises(ValueError): parse_hotkey(value)
