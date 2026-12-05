"""Pure dwell and pause-zone detectors."""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot


@dataclass(frozen=True)
class DwellResult:
    progress: float
    anchor: tuple[float, float] | None
    fired: bool


class DwellDetector:
    MAX_STEP_S = 0.1
    MAX_GAP_S = 0.35

    def __init__(self, radius_px: float = 60.0, dwell_s: float = 1.2, grace_s: float = 0.15, cooldown_s: float = 1.5, rearm_factor: float = 1.5) -> None:
        self.radius_px, self.dwell_s, self.grace_s = radius_px, dwell_s, grace_s
        self.cooldown_s, self.rearm_factor = cooldown_s, rearm_factor
        self._locked: tuple[float, float] | None = None
        self._cooldown_until = 0.0
        self.reset()

    def reset(self) -> None:
        self._anchor: tuple[float, float] | None = None
        self._count = 0
        self._held = 0.0
        self._last_t: float | None = None
        self._outside_since: float | None = None

    def lock(self, point: tuple[float, float], now: float) -> None:
        self._locked = point
        self._cooldown_until = now + self.cooldown_s
        self.reset()

    def _start(self, x: float, y: float) -> None:
        self._anchor, self._count, self._held, self._outside_since = (x, y), 1, 0.0, None

    def update(self, x: float, y: float, t: float) -> DwellResult:
        if self._last_t is not None and t - self._last_t > self.MAX_GAP_S:
            self.reset()
        dt = 0.0 if self._last_t is None else min(t - self._last_t, self.MAX_STEP_S)
        self._last_t = t
        if self._locked and hypot(x - self._locked[0], y - self._locked[1]) > self.radius_px * self.rearm_factor:
            self._locked = None
        if self._locked or t < self._cooldown_until:
            self._anchor, self._held = None, 0.0
            return DwellResult(0.0, None, False)
        if self._anchor is None:
            self._start(x, y)
            return DwellResult(0.0, self._anchor, False)
        ax, ay = self._anchor
        if hypot(x - ax, y - ay) > self.radius_px:
            if self._outside_since is None:
                self._outside_since = t
            if t - self._outside_since > self.grace_s:
                self._start(x, y)
            return DwellResult(min(self._held / self.dwell_s, 1.0), self._anchor, False)
        self._outside_since = None
        self._count += 1
        self._anchor = (ax + (x - ax) / self._count, ay + (y - ay) / self._count)
        self._held += dt
        if self._held >= self.dwell_s - 1e-9:
            anchor = self._anchor
            self._locked = anchor
            self._cooldown_until = t + self.cooldown_s
            self.reset()
            return DwellResult(1.0, anchor, True)
        return DwellResult(self._held / self.dwell_s, self._anchor, False)


class PauseZone:
    def __init__(self, screen_size: tuple[int, int], height_px: int = 40, width_fraction: float = 0.2, dwell_s: float = 2.0) -> None:
        self.width, self.height = screen_size
        self.height_px, self.width_fraction, self.dwell_s = height_px, width_fraction, dwell_s
        self._entered: float | None = None
        self._latched = False

    def update(self, x: float, y: float, t: float) -> bool:
        inside = y <= self.height_px and abs(x - self.width / 2) <= self.width * self.width_fraction / 2
        if not inside:
            self._entered, self._latched = None, False
            return False
        if self._entered is None:
            self._entered = t
        if not self._latched and t - self._entered >= self.dwell_s:
            self._latched = True
            return True
        return False
