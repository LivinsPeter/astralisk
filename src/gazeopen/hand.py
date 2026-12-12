"""Hand calibration, fixed-box mapping and pinch transitions."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil, dist, isfinite
from statistics import median

from gazeopen.config import HandConfig

Point = tuple[float, float]


def control_gesture(points: list[tuple[float, float, float]], straight_ratio: float) -> str | None:
    """Recognize pause and quit poses in 3D for either hand."""
    if len(points) != 21 or not all(isfinite(v) for p in points for v in p):
        return None
    extended = []
    for base in (1, 5, 9, 13, 17):
        joints = points[base:base + 4]
        length = sum(dist(a, b) for a, b in zip(joints, joints[1:]))
        if any(a == b for a, b in zip(joints, joints[1:])):
            return None
        # A straight digit folded at its knuckle must still count as folded.
        reference = points[17] if base == 1 else points[0]
        extended.append(dist(joints[0], joints[-1]) >= straight_ratio * length
                        and dist(reference, joints[-1]) > dist(reference, joints[1]))
    if all(extended):
        return "pause"
    if extended == [True, False, False, False, True]:
        return "quit"
    return None


def open_hand(points: list[tuple[float, float, float]], straight_ratio: float) -> bool:
    return control_gesture(points, straight_ratio) == "pause"


def thumb_and_pinches(thumb: Point, index: Point, middle: Point, index_base: Point, little_base: Point,
                      width: int, height: int) -> tuple[Point | None, float, float]:
    """Mirror the thumb for aiming and measure pinch distances in palm widths."""
    def pixel(point: Point) -> Point:
        return point[0] * width, point[1] * height

    palm_width = dist(pixel(index_base), pixel(little_base))
    if palm_width <= 0:
        return None, 0.0, 0.0
    thumb_px = pixel(thumb)
    return ((1 - thumb[0], thumb[1]), dist(pixel(index), thumb_px) / palm_width,
            dist(pixel(middle), thumb_px) / palm_width)


@dataclass(frozen=True)
class HandSample:
    time: float
    tip: Point | None
    pinch: float
    aperture: float
    open_palm: bool = False
    quit_pose: bool = False
    middle_pinch: float = 1.0


@dataclass(frozen=True)
class HandAction:
    status: str
    position: Point | None = None
    click_count: int = 0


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
        pinches = (sample.pinch, sample.middle_pinch)
        if tip is None or not all(isfinite(v) for v in (*tip, *pinches)):
            self.hold()
            return HandAction("Keep your thumb and index finger in view")
        if not isfinite(sample.aperture) or sample.aperture < self.blink_ratio * self.aperture:
            self.block_until = t + cfg.post_blink_s
        if t < self.block_until:
            self.hold()
            return HandAction("Hold • keep your face visible and eyes open")
        if self.center is None:
            half_w, half_h = cfg.box_width / 2, cfg.box_height / 2
            if not (half_w <= tip[0] <= 1-half_w and half_h <= tip[1] <= 1-half_h):
                self.hold()
                return HandAction("Move your thumb inward so the box fits")
            if min(pinches) < cfg.pinch_open:
                self.hold()
                return HandAction("Keep your fingertips apart")
            if self.candidate is None or dist(tip, self.candidate) > cfg.steady_radius:
                self.candidate, self.started = tip, t
                self.eyes.clear()
            self.eyes.append(sample.aperture)
            remaining = cfg.countdown_s - (t - self.started)
            if remaining > 0:
                return HandAction(f"Hold your thumb still • {ceil(remaining)}")
            self.center = tip
            self.aperture = median(self.eyes)
            self.eyes.clear()
        x = 0.5 + (tip[0] - self.center[0]) / cfg.box_width
        y = 0.5 + (tip[1] - self.center[1]) / cfg.box_height
        position = (min(1., max(0., x)), min(1., max(0., y)))
        clicks = 0
        if min(pinches) >= cfg.pinch_open:
            self.armed = True
        elif self.armed and min(pinches) <= cfg.pinch_close:
            if sample.pinch <= cfg.pinch_close:
                clicks = 1
            elif sample.pinch >= cfg.pinch_open:
                clicks = 2
            self.armed = False
        return HandAction("Index pinch: click • Middle pinch: double-click", position, clicks)
