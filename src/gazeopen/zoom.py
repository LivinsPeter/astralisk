"""Pure screen/lens geometry in physical pixels."""

from __future__ import annotations


Rect = tuple[float, float, float, float]
Point = tuple[float, float]


def _origin(center: float, extent: float, screen_extent: int) -> float:
    return min(max(center - extent / 2, 0.0), max(0.0, screen_extent - extent))


def lens_geometry(point: Point, screen_size: tuple[int, int], zoom: float) -> tuple[Rect, Rect]:
    """Return source and lens rectangles, each clamped to the primary screen."""
    width, height = screen_size
    if width <= 0 or height <= 0 or zoom < 1.0:
        raise ValueError("screen dimensions must be positive and zoom must be >= 1")
    lens_w, lens_h = width * 0.6, height * 0.6
    source_w, source_h = lens_w / zoom, lens_h / zoom
    lens_x, lens_y = _origin(point[0], lens_w, width), _origin(point[1], lens_h, height)
    source_x, source_y = _origin(point[0], source_w, width), _origin(point[1], source_h, height)
    return (source_x, source_y, source_w, source_h), (lens_x, lens_y, lens_w, lens_h)


def lens_to_screen(point: Point, source_rect: Rect, lens_rect: Rect, zoom: float) -> Point:
    if zoom <= 0:
        raise ValueError("zoom must be positive")
    sx, sy, _, _ = source_rect
    lx, ly, _, _ = lens_rect
    return sx + (point[0] - lx) / zoom, sy + (point[1] - ly) / zoom


def screen_to_lens(point: Point, source_rect: Rect, lens_rect: Rect, zoom: float) -> Point:
    """Locate a desktop point in the magnified image, including at screen edges."""
    return (lens_rect[0] + (point[0] - source_rect[0]) * zoom,
            lens_rect[1] + (point[1] - source_rect[1]) * zoom)


def apply_fine_control_gain(point: Point, lens_rect: Rect, gain: float,
                            *, anchor: Point | None = None) -> Point:
    """Reduce gaze movement around the current fixation in the magnified view."""
    if not 0.0 < gain <= 1.0:
        raise ValueError("fine-control gain must be > 0 and <= 1")
    lx, ly, width, height = lens_rect
    center = anchor if anchor is not None else (lx + width / 2, ly + height / 2)
    return center[0] + (point[0] - center[0]) * gain, center[1] + (point[1] - center[1]) * gain
