"""Hand calibration, fixed-box mapping and pinch transitions."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil, dist, isfinite
from statistics import median

from gazeopen.config import HandConfig

Point = tuple[float, float]


@dataclass(frozen=True)
class HandSample:
    time: float
    tip: Point | None
    pinch: float
    aperture: float


@dataclass(frozen=True)
class HandAction:
    status: str
    position: Point | None = None
    click: bool = False


class HandPointer:
    def __init__(self, config: HandConfig, blink_ratio: float) -> None:
        self.config = config
        self.blink_ratio = blink_ratio
        self.center: Point | None = None
        self.candidate: Point | None = None
        self.started = 0.0
        self.last_time = float("-inf")
        self.block_until = 0.0
        self.aperture = config.initial_aperture
        self.eyes: list[float] = []
        self.armed = False

    def hold(self) -> None:
        self.armed = False
        self.candidate = None
        self.eyes.clear()

    def recenter(self) -> None:
        self.hold()
        self.center = None

    def update(self, sample: HandSample) -> HandAction:
        t, tip, cfg = sample.time, sample.tip, self.config
        if t - self.last_time > cfg.stale_s:
            self.hold()
        self.last_time = t
        if tip is None or not all(isfinite(v) for v in (*tip, sample.pinch)):
            self.hold()
            return HandAction("Point your index finger toward the camera")
        if not isfinite(sample.aperture) or sample.aperture < self.blink_ratio * self.aperture:
            self.block_until = t + cfg.post_blink_s
        if t < self.block_until:
            self.hold()
            return HandAction("Hold • keep your face visible and eyes open")
        if self.center is None:
            half_w, half_h = cfg.box_width / 2, cfg.box_height / 2
            if not (half_w <= tip[0] <= 1-half_w and half_h <= tip[1] <= 1-half_h):
                self.hold()
                return HandAction("Move your fingertip inward so the box fits")
            if sample.pinch < cfg.pinch_open:
                self.hold()
                return HandAction("Separate your thumb and index finger")
            if self.candidate is None or dist(tip, self.candidate) > cfg.steady_radius:
                self.candidate, self.started = tip, t
                self.eyes.clear()
            self.eyes.append(sample.aperture)
            remaining = cfg.countdown_s - (t - self.started)
            if remaining > 0:
                return HandAction(f"Hold your fingertip still • {ceil(remaining)}")
            self.center = tip
            self.aperture = median(self.eyes)
            self.eyes.clear()
        x = 0.5 + (tip[0] - self.center[0]) / cfg.box_width
        y = 0.5 + (tip[1] - self.center[1]) / cfg.box_height
        position = (min(1., max(0., x)), min(1., max(0., y)))
        click = self.armed and sample.pinch <= cfg.pinch_close
        if sample.pinch >= cfg.pinch_open:
            self.armed = True
        elif sample.pinch <= cfg.pinch_close:
            self.armed = False
        return HandAction("Active • pinch once to click", position, click)
