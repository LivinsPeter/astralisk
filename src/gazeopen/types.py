"""Immutable values passed between capture and processing threads."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class FaceSample:
    t: float
    face_found: bool
    features: np.ndarray | None
    aperture: float
    inference_ms: float
