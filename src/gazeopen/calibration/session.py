"""Timestamp-driven calibration collection and validation state machine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from gazeopen.calibration.model import HEAD_GROUP, fit, predict_normalized
from gazeopen.types import FaceSample

GRID = ((0.08, 0.08), (0.5, 0.08), (0.92, 0.08), (0.08, 0.5), (0.5, 0.5), (0.92, 0.5), (0.08, 0.92), (0.5, 0.92), (0.92, 0.92))
VALIDATION = ((0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75))


@dataclass(frozen=True)
class CalibrationResult:
    model: dict[str, Any]
    aperture_median: float
    head_baseline: dict[str, float]
    median_error_px: float
    rating: str
    points: int


class CalibrationSession:
    def __init__(self, screen_size: tuple[int, int], points: int = 9, head_motion: bool = True) -> None:
        if points not in (5, 9):
            raise ValueError("points must be 5 or 9")
        self.screen_size, self.points, self.head_motion = screen_size, points, head_motion
        self._phase = "idle"
        self._target_index = self._retry = 0
        self._phase_started = 0.0
        self._samples: list[np.ndarray] = []
        self._targets: list[tuple[float, float]] = []
        self._groups: list[int] = []
        self._apertures: list[float] = []
        self._head: list[np.ndarray] = []
        self._validation: list[list[np.ndarray]] = []
        self._result: CalibrationResult | None = None
        self.failed = False
        self._run = 1
        self._best_result: CalibrationResult | None = None
        self._last_t = 0.0

    @property
    def done(self) -> bool:
        return self._phase == "done"

    @property
    def attempt(self) -> int:
        return self._run

    def start(self, t: float) -> None:
        self._phase, self._phase_started = "instructions", t

    def _grid(self) -> list[tuple[float, float]]:
        return [GRID[i] for i in (0, 2, 4, 6, 8)] if self.points == 5 else list(GRID)

    def _next_target(self, t: float) -> None:
        self._target_index += 1
        self._retry = 0
        self._phase, self._phase_started = "settle", t

    def add(self, sample: FaceSample) -> None:
        self._last_t = sample.t
        if self._phase == "idle" or self._phase in ("done", "failed"):
            return
        if self._phase == "instructions":
            if sample.t - self._phase_started >= 3:
                self._phase, self._phase_started, self._target_index = "settle", sample.t, 0
            return
        if self._phase == "settle":
            if sample.t - self._phase_started >= 0.8:
                self._phase, self._phase_started = "collect", sample.t
                self._samples = []
            return
        if self._phase == "collect":
            if sample.face_found and sample.features is not None:
                self._samples.append(np.asarray(sample.features, float))
                self._apertures.append(sample.aperture)
            elapsed = sample.t - self._phase_started
            if elapsed >= 1.2 and len(self._samples) >= 20:
                arr = np.asarray(self._samples)
                med = np.median(arr[:, :2], axis=0)
                mad = np.median(np.abs(arr[:, :2] - med), axis=0)
                keep = np.all(np.abs(arr[:, :2] - med) <= 3 * np.maximum(mad, 1e-12), axis=1)
                arr = arr[keep]
                target = self._grid()[self._target_index]
                group = self._target_index
                if not hasattr(self, "_feature_rows"):
                    self._feature_rows: list[np.ndarray] = []
                    self._target_rows: list[tuple[float, float]] = []
                    self._group_rows: list[int] = []
                self._feature_rows.extend(arr)
                self._target_rows.extend([target] * len(arr))
                self._group_rows.extend([group] * len(arr))
                self._next_target(sample.t)
                if self._target_index >= len(self._grid()):
                    self._phase, self._phase_started = ("head" if self.head_motion else "fit"), sample.t
            elif elapsed >= 4:
                if self._retry == 0:
                    self._retry = 1
                    self._phase, self._phase_started = "settle", sample.t
                else:
                    self.failed, self._phase = True, "failed"
            return
        if self._phase == "head":
            if sample.face_found and sample.features is not None:
                row = np.asarray(sample.features, float)
                self._head.append(row)
                self._feature_rows.append(row)
                self._target_rows.append((0.5, 0.5))
                self._group_rows.append(HEAD_GROUP)
            if sample.t - self._phase_started >= 6:
                self._phase, self._phase_started = "fit", sample.t
            return
        if self._phase == "fit":
            self._fit_model()
            self._phase, self._target_index, self._phase_started = "validation", 0, sample.t
            self._validation = [[] for _ in VALIDATION]
            return
        if self._phase == "validation":
            elapsed = sample.t - self._phase_started
            if sample.face_found and sample.features is not None and elapsed >= 0.8:
                self._validation[self._target_index].append(np.asarray(sample.features, float))
            if elapsed >= 2.0 and len(self._validation[self._target_index]) >= 20:
                self._target_index += 1
                self._phase_started = sample.t
                if self._target_index >= len(VALIDATION):
                    self._finish()
            elif elapsed >= 4:
                self.failed, self._phase = True, "failed"

    def _fit_model(self) -> None:
        X = np.asarray(self._feature_rows)
        Y = np.asarray(self._target_rows)
        groups = np.asarray(self._group_rows)
        self._model = fit(X, Y, groups, 2 if self.points == 9 else 1)

    def _finish(self) -> None:
        errors = []
        for point, rows in zip(VALIDATION, self._validation):
            pred = predict_normalized(self._model, np.asarray(rows))
            median = np.median(pred, axis=0)
            px = (median - np.asarray(point)) * np.asarray((self.screen_size[0] - 1, self.screen_size[1] - 1))
            errors.append(float(np.linalg.norm(px)))
        error = float(np.median(errors))
        head = np.median(np.asarray(self._head), axis=0) if self._head else np.median(np.asarray(self._feature_rows), axis=0)
        rating = "good" if error <= 100 else "fair" if error <= 200 else "poor"
        result = CalibrationResult(self._model, float(np.median(self._apertures)), {"yaw": float(head[3]), "pitch": float(head[4]), "tx": float(head[6]), "ty": float(head[7]), "tz": float(head[8])}, error, rating, self.points)
        if self._best_result is None or result.median_error_px < self._best_result.median_error_px:
            self._best_result = result
        if rating != "good" and self._run == 1:
            self._run = 2
            self._target_index = 0
            self._phase_started = self._last_t
            self._feature_rows = []
            self._target_rows = []
            self._group_rows = []
            self._apertures = []
            self._head = []
            self._validation = []
            self._phase = "instructions"
            return
        self._result = self._best_result
        self._phase = "done"

    def view(self) -> tuple[str, tuple[float, float] | None, float]:
        if self._phase in ("instructions", "idle", "done", "failed"):
            return self._phase, None, 0.0
        target = self._grid()[self._target_index] if self._phase in ("settle", "collect") and self._target_index < len(self._grid()) else VALIDATION[self._target_index] if self._phase == "validation" and self._target_index < 4 else (0.5, 0.5)
        fraction = min(1.0, max(0.0, (len(self._samples) / 20 if self._phase == "collect" else 0.0)))
        return self._phase, target, fraction

    def result(self) -> CalibrationResult:
        if self._result is None:
            raise RuntimeError("calibration is not complete")
        return self._result
