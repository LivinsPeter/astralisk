from __future__ import annotations

import pytest

from gazeopen.platform_win.window_probe import choose_clicks


@pytest.mark.parametrize("mode,expected",[("single",1),("double",2)])
def test_forced_click_modes(mode:str,expected:int)->None:
    assert choose_clicks(mode,["SHELLDLL_DefView"])==expected


def test_auto_uses_shell_class_chain()->None:
    assert choose_clicks("auto",["Child","SHELLDLL_DefView","WorkerW"])==2
    assert choose_clicks("auto",["Shell_TrayWnd"])==1


def test_unknown_click_mode_rejected()->None:
    with pytest.raises(ValueError): choose_clicks("triple",[])
