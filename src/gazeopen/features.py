"""Pure conversion of MediaPipe landmarks into gaze features."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Eye:
    left: int
    right: int
    upper: int
    lower: int
    iris: int


EYE_A = Eye(33, 133, 159, 145, 468)
EYE_B = Eye(362, 263, 386, 374, 473)
FEATURE_NAMES = ("u", "v", "aperture", "yaw", "pitch", "roll", "tx", "ty", "tz")


def eye_features(pts: np.ndarray, eye: Eye) -> tuple[float, float, float]:
    a, b = pts[eye.left], pts[eye.right]
    axis = b - a
    width = float(np.linalg.norm(axis))
    if width < 1e-6:
        raise ValueError("degenerate eye")
    ex = axis / width
    ey = np.array([-ex[1], ex[0]])
    offset = pts[eye.iris] - (a + b) / 2.0
    u = float(offset @ ex) / width
    v = float(offset @ ey) / width
    aperture = float(np.linalg.norm(pts[eye.upper] - pts[eye.lower])) / width
    return u, v, aperture


def head_pose(matrix: np.ndarray) -> tuple[float, ...]:
    """Convert a 4x4 facial transformation matrix to angles and translation."""
    m = np.asarray(matrix, dtype=float)
    r = m[:3, :3] / np.linalg.norm(m[:3, :3], axis=0)
    yaw = np.degrees(np.arctan2(-r[2, 0], np.hypot(r[0, 0], r[1, 0])))
    pitch = np.degrees(np.arctan2(r[2, 1], r[2, 2]))
    roll = np.degrees(np.arctan2(r[1, 0], r[0, 0]))
    return (float(yaw), float(pitch), float(roll), *(float(t) for t in m[:3, 3]))


def extract(pts: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    ua, va, aa = eye_features(pts, EYE_A)
    ub, vb, ab = eye_features(pts, EYE_B)
    return np.array([(ua + ub) / 2, (va + vb) / 2, (aa + ab) / 2, *head_pose(matrix)])
