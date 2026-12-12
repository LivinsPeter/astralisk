"""Phase 2 configuration defaults and read-only JSON loading."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from gazeopen.paths import config_path


@dataclass(frozen=True)
class CameraConfig:
    index: int = 0
    width: int = 1280
    height: int = 720
    fps: int = 30


@dataclass(frozen=True)
class CalibrationConfig:
    points: int = 9
    head_motion: bool = True
    camera_timeout_s: float = 15.0


@dataclass(frozen=True)
class TrackingConfig:
    blink_ratio: float = 0.55


@dataclass(frozen=True)
class FilterConfig:
    min_cutoff: float = 0.7
    beta: float = 0.007
    d_cutoff: float = 1.0


@dataclass(frozen=True)
class DwellConfig:
    radius_px: float = 60
    dwell_ms: int = 1200
    grace_ms: int = 150
    cooldown_ms: int = 1500
    rearm_factor: float = 1.5


@dataclass(frozen=True)
class ClickConfig:
    mode: str = "auto"


@dataclass(frozen=True)
class ZoomAssistConfig:
    mode: str = "auto"
    zoom: float = 3.0
    auto_threshold_px: int = 50
    timeout_ms: int = 6000
    clickable_radius_px: float = 160.0
    fine_control_gain: float = 0.25


@dataclass(frozen=True)
class PauseZoneConfig:
    enabled: bool = True
    dwell_ms: int = 2000
    height_px: int = 40
    width_fraction: float = 0.2


@dataclass(frozen=True)
class SafetyConfig:
    manual_override_ms: int = 2000
    manual_override_px: int = 8
    esc_quits_globally: bool = False


@dataclass(frozen=True)
class HotkeysConfig:
    toggle: str = "ctrl+shift+e"
    calibrate: str = "ctrl+shift+c"
    quit: str = "ctrl+shift+q"


@dataclass(frozen=True)
class HandConfig:
    palm_release_s: float = 0.25
    quit_hold_s: float = 1.5
    straight_digit_ratio: float = 0.90
    box_width: float = 0.44
    box_height: float = 0.50
    steady_radius: float = 0.018
    countdown_s: float = 3.0
    pinch_close: float = 0.28
    pinch_open: float = 0.48
    stale_s: float = 0.30
    post_blink_s: float = 0.10
    initial_aperture: float = 0.28
    poll_ms: int = 16


@dataclass(frozen=True)
class StartupConfig:
    start_paused: bool = False


@dataclass(frozen=True)
class AppConfig:
    version: int = 1
    camera: CameraConfig = field(default_factory=CameraConfig)
    calibration: CalibrationConfig = field(default_factory=CalibrationConfig)
    tracking: TrackingConfig = field(default_factory=TrackingConfig)
    filter: FilterConfig = field(default_factory=FilterConfig)
    dwell: DwellConfig = field(default_factory=DwellConfig)
    click: ClickConfig = field(default_factory=ClickConfig)
    zoom_assist: ZoomAssistConfig = field(default_factory=ZoomAssistConfig)
    pause_zone: PauseZoneConfig = field(default_factory=PauseZoneConfig)
    safety: SafetyConfig = field(default_factory=SafetyConfig)
    hotkeys: HotkeysConfig = field(default_factory=HotkeysConfig)
    startup: StartupConfig = field(default_factory=StartupConfig)


def defaults() -> AppConfig:
    return AppConfig()


SENSITIVITY_FACTORS = {"low": 0.5, "normal": 1.0, "high": 2.0}


@dataclass(frozen=True)
class VoiceConfig:
    pointer_confidence: float = 0.75
    max_command_s: float = 5.0
    stale_s: float = 0.35
    post_blink_s: float = 0.10
    poll_ms: int = 40
    command_confidence: float = 0.55
    context_tokens: int = 2048
    reply_tokens: int = 96
    history_messages: int = 6
    message_chars: int = 512
    cpu_threads: int = 4
    temperature: float = 0.5


def with_sensitivity(config: AppConfig, sensitivity: str) -> AppConfig:
    """Adjust tracking response and lens gain for this run only."""
    factor = SENSITIVITY_FACTORS[sensitivity]
    if sensitivity == "normal":
        return config
    tracking_filter = replace(
        config.filter,
        min_cutoff=config.filter.min_cutoff * factor,
        beta=config.filter.beta * factor,
    )
    lens_gain = min(1.0, config.zoom_assist.fine_control_gain * factor)
    return replace(config, filter=tracking_filter,
                   zoom_assist=replace(config.zoom_assist, fine_control_gain=lens_gain))


def load_config(path: Path | None = None) -> AppConfig:
    source = path or config_path()
    if not source.exists():
        return defaults()
    data = json.loads(source.read_text(encoding="utf-8"))
    base = asdict(defaults())
    for key, value in data.items():
        if key in base and isinstance(value, dict) and isinstance(base[key], dict):
            base[key].update({k: v for k, v in value.items() if k in base[key]})
        elif key in base:
            base[key] = value
    def build(cls: type, key: str) -> object:
        return cls(**base[key])
    return AppConfig(
        version=base["version"], camera=build(CameraConfig, "camera"), calibration=build(CalibrationConfig, "calibration"),
        tracking=build(TrackingConfig, "tracking"), filter=build(FilterConfig, "filter"), dwell=build(DwellConfig, "dwell"),
        click=build(ClickConfig, "click"), zoom_assist=build(ZoomAssistConfig, "zoom_assist"), pause_zone=build(PauseZoneConfig, "pause_zone"),
        safety=build(SafetyConfig, "safety"), hotkeys=build(HotkeysConfig, "hotkeys"), startup=build(StartupConfig, "startup"))
