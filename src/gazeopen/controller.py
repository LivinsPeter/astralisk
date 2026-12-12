"""Pure gaze-control state machine; platform effects are injected."""

from __future__ import annotations

import logging
from enum import StrEnum
from typing import Callable, Protocol

import numpy as np

from gazeopen.calibration.model import predict_normalized
from gazeopen.config import AppConfig
from gazeopen.dwell import DwellDetector, PauseZone
from gazeopen.filtering import OneEuroFilter
from gazeopen.types import FaceSample
from gazeopen.zoom import apply_fine_control_gain, lens_to_screen, screen_to_lens


class State(StrEnum):
    STARTING = "STARTING"
    NEEDS_CALIBRATION = "NEEDS_CALIBRATION"
    PAUSED = "PAUSED"
    COUNTDOWN = "COUNTDOWN"
    ACTIVE = "ACTIVE"
    CALIBRATING = "CALIBRATING"
    ERROR = "ERROR"
    ZOOMING = "ZOOMING"


class Mouse(Protocol):
    def move(self, x: int, y: int) -> bool: ...
    def position(self) -> tuple[int, int]: ...
    def click(self, count: int = 1) -> bool: ...


class View(Protocol):
    def update(self, state: State, x: float | None, y: float | None, held: bool = False) -> None: ...
    def message(self, text: str) -> None: ...


class Controller:
    def __init__(self, config: AppConfig, model: dict | None, screen_size: tuple[int, int], mouse: Mouse, view: View, clock: Callable[[], float], logger: logging.Logger | None = None, dry_run: bool = False, quit_hotkey_ready: bool = True, *, overlay: object | None = None, lens: object | None = None, profile_error_px: float = 0.0, class_chain_at: Callable[[tuple[int, int]], tuple[str, ...]] | None = None, clickable_target_near: Callable[[tuple[int, int], float], tuple[float, float] | None] | None = None, escape_pressed: Callable[[], bool] | None = None) -> None:
        self.config, self.model, self.screen_size = config, model, screen_size
        self.mouse, self.view, self.clock = mouse, view, clock
        self.logger = logger or logging.getLogger("gazeopen")
        self.dry_run, self.quit_hotkey_ready = dry_run, quit_hotkey_ready
        self.overlay, self.lens = overlay, lens
        self.profile_error_px = profile_error_px
        self.class_chain_at = class_chain_at or (lambda point: ())
        self.clickable_target_near = clickable_target_near or (lambda point, radius: None)
        self.escape_pressed = escape_pressed or (lambda: False)
        self.state = State.STARTING
        self.dwell = DwellDetector(config.dwell.radius_px, config.dwell.dwell_ms / 1000, config.dwell.grace_ms / 1000, config.dwell.cooldown_ms / 1000, config.dwell.rearm_factor)
        self.pause_zone = PauseZone(screen_size, config.pause_zone.height_px, config.pause_zone.width_fraction, config.pause_zone.dwell_ms / 1000)
        self.fx = OneEuroFilter(config.filter.min_cutoff, config.filter.beta, config.filter.d_cutoff)
        self.fy = OneEuroFilter(config.filter.min_cutoff, config.filter.beta, config.filter.d_cutoff)
        self._countdown_until = 0.0
        self._blink_until = 0.0
        self._blink_active = False
        self._face_lost_since: float | None = None
        self._last_mouse_pos: tuple[int, int] | None = None
        self._override_until = 0.0
        self._last_override_motion: float | None = None
        self._startup = self.clock()
        self._zoom_started: float | None = None
        self._zoom_outside_since: float | None = None
        self._zoom_point: tuple[float, float] | None = None
        self._lens_anchor: tuple[float, float] | None = None
        self._zoom_rects: tuple[tuple[float, float, float, float], tuple[float, float, float, float]] | None = None
        self._lens_dwell: DwellDetector | None = None
        self._dwell_progress = 0.0

    def start(self) -> State:
        if self.model is None:
            self.state = State.NEEDS_CALIBRATION
        elif not self.quit_hotkey_ready:
            self.state = State.PAUSED
            self.view.message("Quit hotkey registration failed; control stays paused")
        elif self.config.startup.start_paused:
            self.state = State.PAUSED
        else:
            self.resume()
        self._report()
        return self.state

    def _report(self, x: float | None = None, y: float | None = None, held: bool = False) -> None:
        self.view.update(self.state, x, y, held)
        if self.overlay is None:
            return
        set_status = getattr(self.overlay, "set_status", None)
        set_state = getattr(self.overlay, "set_state", None)
        if x is not None and y is not None and set_state is not None:
            set_state(x, y, self._dwell_progress, held)
        elif set_status is not None:
            set_status(str(self.state), held)

    def pause(self) -> None:
        self._cancel_zoom()
        self.state = State.PAUSED
        self.dwell.reset()
        self._report()

    def resume(self) -> bool:
        if self.model is None or not self.quit_hotkey_ready or self.state == State.CALIBRATING:
            return False
        self.fx.reset(); self.fy.reset(); self.dwell.reset()
        self._countdown_until = self.clock() + 3.0
        self.state = State.COUNTDOWN
        self._report()
        return True

    def toggle_pause(self) -> None:
        if self.state == State.ACTIVE:
            self.pause()
        elif self.state in (State.PAUSED, State.NEEDS_CALIBRATION, State.ZOOMING):
            if self.state == State.ZOOMING:
                self.pause()
                return
            self.resume()

    def begin_calibration(self) -> None:
        self._previous_state = self.state
        self.state = State.CALIBRATING
        self.pause()
        self.state = State.CALIBRATING
        self._report()
        if self.overlay is not None:
            hide = getattr(self.overlay, "hide", None)
            if hide is not None:
                hide()

    def calibration_finished(self, model: dict | None, cancelled: bool = False) -> None:
        self.model = model if not cancelled else self.model
        if cancelled:
            self.state = getattr(self, "_previous_state", State.PAUSED)
            self._report()
        elif model is not None:
            self.state = State.PAUSED
            self.resume()

    def fail(self, message: str) -> None:
        self.pause()
        self.state = State.ERROR
        self.view.message(message)
        self._report()

    def recover(self) -> None:
        if self.state == State.ERROR:
            self.state = State.PAUSED
            self._report()

    def on_sample(self, sample: FaceSample) -> None:
        now = sample.t
        if self.state == State.COUNTDOWN:
            if now >= self._countdown_until:
                self.state = State.ACTIVE
                self._report()
            else:
                return
        if self.state == State.ZOOMING:
            self._on_zoom_sample(sample)
            return
        if self.state not in (State.ACTIVE, State.PAUSED):
            return
        if not sample.face_found or sample.features is None or self.model is None:
            if self._face_lost_since is None:
                self._face_lost_since = now
            if now - self._face_lost_since > 0.35:
                self.dwell.reset()
                self._dwell_progress = 0.0
            if now - self._face_lost_since > 1.0:
                self.fx.reset(); self.fy.reset()
            self._report(held=True)
            return
        self._face_lost_since = None
        aperture_threshold = self.config.tracking.blink_ratio * float(self._profile_aperture)
        if sample.aperture < aperture_threshold:
            self._blink_active = True
            self.dwell.reset()
            self._dwell_progress = 0.0
            self._report(held=True)
            return
        if self._blink_active:
            self._blink_active = False
            self._blink_until = now + 0.1
        if now < self._blink_until:
            self._report(held=True)
            return
        norm = predict_normalized(self.model, sample.features)[0]
        width, height = self.screen_size
        x = float(np.clip(norm[0], 0, 1) * (width - 1))
        y = float(np.clip(norm[1], 0, 1) * (height - 1))
        x = self.fx(x, now); y = self.fy(y, now)
        if self.config.pause_zone.enabled and self.pause_zone.update(x, y, now):
            self.toggle_pause()
        if self.state != State.ACTIVE:
            self.dwell.reset()
            self._dwell_progress = 0.0
            self._report(x, y, held=True)
            return
        if self._manual_override(now):
            self.dwell.reset()
            self._dwell_progress = 0.0
            self._report(x, y, held=True)
            return
        if self.config.pause_zone.enabled and y <= self.pause_zone.height_px and abs(x-width/2) <= width*self.pause_zone.width_fraction/2:
            self.dwell.reset()
            self._dwell_progress = 0.0
            self._report(x, y, held=True)
            return
        if not self.dry_run:
            if self.mouse.move(round(x), round(y)):
                self._last_mouse_pos = self.mouse.position()
        else:
            self.logger.info("dry-run would move to (%d, %d)", round(x), round(y))
        dwell = self.dwell.update(x, y, now)
        self._dwell_progress = dwell.progress
        if dwell.fired and dwell.anchor is not None:
            target = None
            if self._zoom_enabled():
                target = self.clickable_target_near(
                    (round(dwell.anchor[0]), round(dwell.anchor[1])),
                    self.config.zoom_assist.clickable_radius_px,
                )
            if target is not None:
                self._begin_zoom(dwell.anchor, now)
            else:
                self._click_point(dwell.anchor, now)
        if self.state != State.ZOOMING:
            self._report(x, y)

    def _zoom_enabled(self) -> bool:
        mode = self.config.zoom_assist.mode
        return mode == "on" or (mode == "auto" and self.profile_error_px > self.config.zoom_assist.auto_threshold_px)

    def _click_point(self, point: tuple[float, float], now: float) -> None:
        if self.state != State.ACTIVE or self.model is None or not self.quit_hotkey_ready:
            return
        x, y = round(point[0]), round(point[1])
        if self.dry_run:
            count = self._choose_clicks(point)
            self.logger.info("dry-run would click x%d at (%d, %d)", count, x, y)
            return
        if not self.mouse.move(x, y):
            return
        self._last_mouse_pos = self.mouse.position()
        count = self._choose_clicks(point)
        if self.mouse.click(count) and self.overlay is not None:
            pulse = getattr(self.overlay, "pulse", None)
            if pulse is not None:
                pulse()

    def _choose_clicks(self, point: tuple[float, float]) -> int:
        from gazeopen.platform_win.window_probe import choose_clicks
        mode = self.config.click.mode
        return choose_clicks(mode, self.class_chain_at((round(point[0]), round(point[1]))))

    def _begin_zoom(self, point: tuple[float, float], now: float) -> None:
        if self.lens is None or self.model is None or not self.quit_hotkey_ready:
            self._click_point(point, now)
            return
        from gazeopen.zoom import lens_geometry
        self._zoom_rects = lens_geometry(point, self.screen_size, self.config.zoom_assist.zoom)
        self._zoom_point = point
        self._lens_anchor = screen_to_lens(point, *self._zoom_rects, self.config.zoom_assist.zoom)
        self._dwell_progress = 0.0
        self._zoom_started, self._zoom_outside_since = now, None
        self._lens_dwell = DwellDetector(self.config.dwell.radius_px, self.config.dwell.dwell_ms/1000, self.config.dwell.grace_ms/1000, self.config.dwell.cooldown_ms/1000, self.config.dwell.rearm_factor)
        self.state = State.ZOOMING
        begin = getattr(self.lens, "begin", None)
        if begin is not None:
            begin(point, self.screen_size, self.config.zoom_assist.zoom)
        self._report(*self._lens_anchor, held=True)

    def _on_zoom_sample(self, sample: FaceSample) -> None:
        now = sample.t
        if self._zoom_started is None or self._zoom_rects is None or self._lens_dwell is None:
            self._cancel_zoom()
            return
        if now - self._zoom_started >= self.config.zoom_assist.timeout_ms/1000 or self.escape_pressed():
            self._finish_zoom(now)
            return
        if not sample.face_found or sample.features is None:
            if self._zoom_outside_since is None:
                self._zoom_outside_since = now
            elif now - self._zoom_outside_since >= 1.0:
                self._finish_zoom(now)
            return
        if sample.aperture < self.config.tracking.blink_ratio * self._profile_aperture:
            self._lens_dwell.reset()
            return
        if self._manual_override(now):
            self.pause()
            return
        pred = predict_normalized(self.model, sample.features)[0]
        gaze = (float(np.clip(pred[0],0,1)*(self.screen_size[0]-1)),float(np.clip(pred[1],0,1)*(self.screen_size[1]-1)))
        lx, ly, lw, lh = self._zoom_rects[1]
        inside = lx <= gaze[0] <= lx+lw and ly <= gaze[1] <= ly+lh
        if not inside:
            if self._zoom_outside_since is None:
                self._zoom_outside_since = now
            elif now - self._zoom_outside_since >= 1.0:
                self._finish_zoom(now)
            return
        self._zoom_outside_since = None
        if self._lens_anchor is None or np.hypot(gaze[0] - self._lens_anchor[0],
                                                 gaze[1] - self._lens_anchor[1]) > self.config.dwell.radius_px:
            self._lens_anchor = gaze
            self._lens_dwell.reset()
        lens_point = apply_fine_control_gain(gaze, self._zoom_rects[1],
                                             self.config.zoom_assist.fine_control_gain,
                                             anchor=self._lens_anchor)
        result=self._lens_dwell.update(*lens_point,now)
        self._dwell_progress=result.progress
        self._report(lens_point[0],lens_point[1])
        if result.fired and result.anchor is not None:
            target=lens_to_screen(result.anchor,self._zoom_rects[0],self._zoom_rects[1],self.config.zoom_assist.zoom)
            self._finish_zoom(now, target)

    def _finish_zoom(self, now: float, target: tuple[float,float] | None = None) -> None:
        last = target or self._zoom_point or (0.0,0.0)
        if self.lens is not None:
            hide=getattr(self.lens,"hide",None)
            if hide is not None: hide()
        self._zoom_started=None; self._zoom_outside_since=None; self._zoom_rects=None; self._lens_dwell=None; self._zoom_point=None
        self.state=State.ACTIVE
        # Normal tracking was suspended during zoom. Its old filter history
        # belongs to the first dwell, which may be on a different icon.
        self.fx.reset()
        self.fy.reset()
        self.dwell.lock(last,now)
        self._dwell_progress=0.0
        if target is not None:
            self._click_point(target,now)
        self._report(last[0],last[1])

    def _cancel_zoom(self) -> None:
        if self._zoom_started is not None:
            if self.lens is not None:
                hide=getattr(self.lens,"hide",None)
                if hide is not None: hide()
            self.dwell.lock(self._zoom_point or (0.0,0.0),self.clock())
        self._zoom_started=None; self._zoom_outside_since=None; self._zoom_rects=None; self._lens_dwell=None; self._zoom_point=None
        self._dwell_progress=0.0

    def cancel_zoom(self) -> None:
        if self._zoom_started is not None:
            self._finish_zoom(self.clock())

    @property
    def _profile_aperture(self) -> float:
        return float(getattr(self, "aperture_median", 0.28))

    def set_profile_aperture(self, aperture: float) -> None:
        self.aperture_median = aperture

    def _manual_override(self, now: float) -> bool:
        if self.dry_run or self._last_mouse_pos is None:
            return now < self._override_until
        actual = self.mouse.position()
        distance = np.hypot(actual[0] - self._last_mouse_pos[0], actual[1] - self._last_mouse_pos[1])
        if distance > self.config.safety.manual_override_px:
            self._last_override_motion = now
            self._override_until = now + self.config.safety.manual_override_ms / 1000
        if self._last_override_motion is not None and now - self._last_override_motion < self.config.safety.manual_override_ms / 1000:
            self._last_mouse_pos = actual
            return True
        return False
