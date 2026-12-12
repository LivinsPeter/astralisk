from __future__ import annotations

import sys
from dataclasses import replace
from unittest.mock import patch

import pytest

from gazeopen import __main__ as cli
from gazeopen.config import AppConfig, FilterConfig, with_sensitivity
from gazeopen.filtering import OneEuroFilter


@pytest.mark.parametrize("args, expected", [
    ([], "normal"), (["--sensitivity", "normal"], "normal"),
    (["--sensitivity", "low"], "low"), (["--sensitivity", "high"], "high"),
])
def test_startup_sensitivity(args: list[str], expected: str) -> None:
    with patch.object(sys, "argv", ["gazeopen", "--dry-run", *args]), patch.object(cli, "run") as run:
        cli.main()
    run.assert_called_once_with(True, False, False, sensitivity=expected)


def test_sensitivity_relative_to_current_settings() -> None:
    config = AppConfig(filter=FilterConfig(min_cutoff=0.85))
    assert with_sensitivity(config, "normal") is config
    responses = []
    gains = []
    for preset in ("low", "normal", "high"):
        selected = with_sensitivity(config, preset)
        assert selected.dwell == config.dwell
        settings = selected.filter
        filt = OneEuroFilter(settings.min_cutoff, settings.beta, settings.d_cutoff)
        filt(500, 0)
        responses.append(filt(520, 1 / 30))
        gains.append(selected.zoom_assist.fine_control_gain)
    assert 500 < responses[0] < responses[1] < responses[2] < 520
    assert gains == [0.125, 0.25, 0.5]
    custom = replace(config, zoom_assist=replace(config.zoom_assist, fine_control_gain=0.8))
    assert with_sensitivity(custom, "high").zoom_assist.fine_control_gain == 1
