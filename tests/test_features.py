from __future__ import annotations

import numpy as np
import pytest

from gazeopen.features import EYE_A, eye_features, head_pose


def points() -> np.ndarray:
    pts = np.zeros((478, 2), dtype=float)
    for eye in (EYE_A,):
        pts[eye.left] = [0, 0]
        pts[eye.right] = [10, 0]
        pts[eye.upper] = [5, -2]
        pts[eye.lower] = [5, 2]
        pts[eye.iris] = [5, 0]
    return pts


def test_eye_features_centered_right_and_down() -> None:
    pts = points()
    assert eye_features(pts, EYE_A)[:2] == pytest.approx((0, 0))
    pts[EYE_A.iris] = [7, 0]
    assert eye_features(pts, EYE_A)[0] > 0
    pts[EYE_A.iris] = [5, 2]
    assert eye_features(pts, EYE_A)[1] > 0


@pytest.mark.parametrize("scale", [0.4, 2.5])
def test_eye_features_scale_invariant(scale: float) -> None:
    pts = points()
    pts[EYE_A.iris] += [1, 1]
    assert eye_features(pts, EYE_A) == pytest.approx(eye_features(pts * scale, EYE_A))


def test_eye_features_rotation_invariant() -> None:
    pts = points()
    pts[EYE_A.iris] += [1, 1]
    angle = np.deg2rad(10)
    rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    assert eye_features(pts, EYE_A) == pytest.approx(eye_features(pts @ rotation.T, EYE_A), abs=1e-6)


def test_identity_pose_is_zero() -> None:
    assert head_pose(np.eye(4)) == pytest.approx((0, 0, 0, 0, 0, 0))
