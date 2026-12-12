"""Atomic JSON persistence and compatibility checks for calibration profiles."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np


def save_profile(profile: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f"{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(profile, stream, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    finally:
        Path(tmp_name).unlink(missing_ok=True)


def load_profile(path: Path, screen_size: tuple[int, int], camera_index: int, frame_size: tuple[int, int]) -> tuple[dict[str, Any] | None, str | None]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, f"cannot read profile: {exc}"
    return data, validate_profile(data, screen_size, camera_index, frame_size)


def validate_profile(profile: dict[str, Any], screen_size: tuple[int, int], camera_index: int, frame_size: tuple[int, int]) -> str | None:
    try:
        if profile["version"] != 1:
            return "unsupported profile version"
        if (profile["screen"]["width"], profile["screen"]["height"]) != screen_size:
            return "screen size changed"
        camera = profile["camera"]
        if camera["index"] != camera_index:
            return "camera index changed"
        if (camera["width"], camera["height"]) != frame_size:
            return "camera frame size changed"
        model = profile["model"]
        degree = model["degree"]
        feature_count = 9 if degree == 1 else 12 if degree == 2 else 0
        shapes = {"center": (9,), "scale": (9,), "coef": (2, feature_count), "intercept": (2,)}
        for key, shape in shapes.items():
            value = np.asarray(model[key], dtype=float)
            if value.shape != shape:
                return f"model {key} has wrong shape"
            if not np.isfinite(value).all():
                return f"model {key} contains non-finite values"
        for key in ("alpha",):
            if not np.isfinite(float(model[key])):
                return f"model {key} contains non-finite values"
        if not np.isfinite(float(profile["aperture_median"])) or not np.isfinite(float(profile["median_error_px"])):
            return "profile contains non-finite values"
    except (KeyError, TypeError, ValueError, IndexError):
        return "profile fields are missing or invalid"
    return None
