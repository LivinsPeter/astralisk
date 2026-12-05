"""Pure gaze-control state machine; platform effects are injected."""

from __future__ import annotations

import logging
from enum import StrEnum
from typing import Protocol

import numpy as np

from gazeopen.calibration.model import predict_normalized
from gazeopen.config import AppConfig
from gazeopen.dwell import DwellDetector, PauseZone
from gazeopen.filtering import OneEuroFilter
from gazeopen.types import FaceSample


class State(StrEnum):
    STARTING = "STARTING"
    NEEDS_CALIBRATION = "NEEDS_CALIBRATION"
    PAUSED = "PAUSED"
    COUNTDOWN = "COUNTDOWN"
    ACTIVE = "ACTIVE"
    CALIBRATING = "CALIBRATING"
    ERROR = "ERROR"


class Mouse(Protocol):
    def move(self, x: int, y: int) -> bool: ...
    def position(self) -> tuple[int, int]: ...


class View(Protocol):
    def update(self, state: State, x: float | None, y: float | None, held: bool = False) -> None: ...
    def message(self, text: str) -> None: ...


class Controller:
    def __init__(self, config: AppConfig, model: dict | None, screen_size: tuple[int, int], mouse: Mouse, view: View, clock: callable, logger: logging.Logger | None = None, dry_run: bool = False, quit_hotkey_ready: bool = True) -> None:
        self.config, self.model, self.screen_size = config, model, screen_size
        self.mouse, self.view, self.clock = mouse, view, clock
        self.logger = logger or logging.getLogger("gazeopen")
        self.dry_run, self.quit_hotkey_ready = dry_run, quit_hotkey_ready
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

    def pause(self) -> None:
        self.state = State.PAUSED
        self.dwell.reset()
        self._report()

    def resume(self) -> bool:
        if self.model is None or not self.quit_hotkey_ready or self.state == State.CALIBRATING:
            return False
        self.fx.reset(); self.fy.reset()
        self._countdown_until = self.clock() + 3.0
        self.state = State.COUNTDOWN
        self._report()
        return True

    def toggle_pause(self) -> None:
        if self.state == State.ACTIVE:
            self.pause()
        elif self.state in (State.PAUSED, State.NEEDS_CALIBRATION):
            self.resume()

    def begin_calibration(self) -> None:
        self._previous_state = self.state
        self.state = State.CALIBRATING
        self.pause()
        self.state = State.CALIBRATING
        self._report()

    def calibration_finished(self, model: dict | None, cancelled: bool = False) -> None:
        self.model = model if not cancelled else self.model
        if cancelled:
            self.state = getattr(self, "_previous_state", State.PAUSED)
            self._report()
        elif model is not None:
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
        if self.state not in (State.ACTIVE, State.PAUSED):
            return
        if not sample.face_found or sample.features is None or self.model is None:
            if self._face_lost_since is None:
                self._face_lost_since = now
            if now - self._face_lost_since > 0.35:
                self.dwell.reset()
            if now - self._face_lost_since > 1.0:
                self.fx.reset(); self.fy.reset()
            self._report(held=True)
            return
        self._face_lost_since = None
        aperture_threshold = self.config.tracking.blink_ratio * float(self._profile_aperture)
        if sample.aperture < aperture_threshold:
            self._blink_active = True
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
            self._report(x, y, held=True)
            return
        if self._manual_override(now):
            self._report(x, y, held=True)
            return
        if not self.dry_run:
            if self.mouse.move(round(x), round(y)):
                self._last_mouse_pos = self.mouse.position()
        else:
            self.logger.debug("dry-run would move to (%d, %d)", round(x), round(y))
        self._report(x, y)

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
