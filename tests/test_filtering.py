from __future__ import annotations

import numpy as np

from gazeopen.filtering import OneEuroFilter


def test_constant_signal_stays_constant() -> None:
    filt = OneEuroFilter()
    assert [filt(4.0, i / 30) for i in range(60)] == [4.0] * 60


def test_noise_is_smoothed() -> None:
    rng = np.random.default_rng(42)
    signal = rng.normal(0, 20, 600)
    filt = OneEuroFilter()
    output = np.array([filt(float(x), i / 30) for i, x in enumerate(signal)])
    assert output[30:].std() < signal[30:].std() * 0.6


def test_step_converges_and_nonincreasing_time_is_safe() -> None:
    filt = OneEuroFilter()
    filt(0, 0)
    values = [filt(1000, i / 30) for i in range(1, 31)]
    assert abs(values[-1] - 1000) < 50
    assert filt(5, 0.5) == values[-1]


def test_lower_runtime_cutoff_reduces_fixation_jitter() -> None:
    rng = np.random.default_rng(21)
    noise = rng.normal(0.0, 20.0, 600)
    standard = OneEuroFilter(min_cutoff=1.0)
    smoother = OneEuroFilter(min_cutoff=0.7)
    standard_out = np.array([standard(500 + float(value), i / 30) for i, value in enumerate(noise)])
    smooth_out = np.array([smoother(500 + float(value), i / 30) for i, value in enumerate(noise)])
    assert smooth_out[30:].std() < standard_out[30:].std()
