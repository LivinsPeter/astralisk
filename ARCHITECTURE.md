# GazeOpen Architecture

This document is the technical contract. `IMPLEMENTATION_PLAN.md` says when to build each part; this file says how it must behave. Code blocks marked **normative** are to be implemented as written (add type hints and docstrings as needed).

## 1. Scope

Version 1 supports Windows 11 x64, one user, one webcam, the **primary monitor only**. Not in scope: multiple-monitor gaze mapping, right-click, drag, scrolling, text entry, cloud services, packaging as an `.exe`.

The **Voice pointer** extends that original scope with spoken targeting, secondary
click and scrolling. Windows desktop speech recognition runs locally in a persistent
worker. A command grammar competes with ordinary dictation. Only matching command
phrases can request actions. The controller starts paused. It validates the local
face profile and quit shortcut, tracks manual takeover, and checks fresh face and
blink data before dispatch. Face and hand positions never determine the voice target.
Grid regions recursively divide the primary monitor in physical pixels. Each number
selects a cell center and each nudge moves one pixel. Clicking is explicit.

## 2. Technology choices

| Concern | Choice | Note |
|---|---|---|
| Language | Python 3.12 x64 | |
| Camera | `opencv-contrib-python` | MediaPipe depends on the contrib build. Never also install `opencv-python`: both provide `cv2` and conflict |
| Landmarks | `mediapipe==1.2.3`, **Tasks API** `FaceLandmarker` | The legacy `mp.solutions` API no longer exists |
| Mapping | `scikit-learn` Ridge for fitting, plain NumPy for prediction | No pickle files |
| Smoothing | One Euro Filter, own implementation | |
| Mouse, hotkeys | `ctypes` on `user32.dll` | No `pyautogui`, no `pynput`: fewer dependencies and no keyboard hook |
| UI | PyQt6 | Scoped enums only, e.g. `Qt.WindowType.WindowTransparentForInput` |

## 3. Repository layout

```
requirements.txt
pyproject.toml
PROGRESS.md
install_startup.bat
uninstall_startup.bat
scripts/
  download_model.py
  verify_camera.py
  startup_shortcut.ps1
models/                      # face_landmarker.task, git-ignored
src/gazeopen/
  __init__.py
  __main__.py                # argument parsing, calls app.run()
  app.py                     # wiring and lifetime
  calibrate.py               # standalone calibration and gaze preview
  controller.py              # state machine, per-sample pipeline (no Win32, no Qt widgets)
  config.py                  # dataclasses, JSON load/save/validate
  paths.py                   # all filesystem locations
  logging_setup.py
  types.py                   # shared dataclasses
  capture.py                 # camera thread
  landmarks.py               # MediaPipe wrapper
  features.py                # landmarks -> features (pure)
  filtering.py               # One Euro (pure)
  dwell.py                   # dwell and pause-zone detectors (pure)
  zoom.py                    # lens geometry (pure)
  calibration/
    __init__.py
    model.py                 # fit and predict (pure)
    profile.py               # JSON persistence
    session.py               # sample collection state machine (pure)
    window.py                # full-screen PyQt6 UI
  platform_win/
    __init__.py
    dpi.py
    screen.py
    mouse.py
    hotkeys.py
    window_probe.py
    single_instance.py
  ui/
    __init__.py
    overlay.py               # reticle and progress ring
    lens.py                  # zoom assist window
    tray.py
tests/
```

Dependency rule: modules marked *pure*, and `controller.py`, must import and be testable on any OS without a camera, display or Win32. Only `platform_win/` may call `ctypes.WinDLL`. The controller receives mouse, overlay and clock objects by injection.

## 4. Coordinate system (read this first)

1. DPI awareness is set to **Per-Monitor V2** before any other GUI or Win32 coordinate call, and before `QApplication` is created.
2. Every pipeline value (model output, filter, dwell, cursor, config values ending in `_px`) is in **physical pixels** of the primary monitor, origin top-left.
3. Only `ui/` and `calibration/window.py` convert to Qt logical pixels: `logical = physical / screen.devicePixelRatio()`.

```python
# normative: platform_win/dpi.py
import ctypes

def enable_dpi_awareness() -> str:
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = ctypes.c_int
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):  # PER_MONITOR_AWARE_V2
            return "per-monitor-v2"
    except (AttributeError, OSError):
        pass
    try:
        if ctypes.WinDLL("shcore").SetProcessDpiAwareness(2) == 0:
            return "per-monitor"
    except (AttributeError, OSError):
        pass
    ctypes.WinDLL("user32").SetProcessDPIAware()
    return "system"
```

Qt may log that it could not set DPI awareness again. That warning is harmless.

## 5. Data pipeline

```
Camera 1280x720 @30
  -> latest frame only (drop stale frames, never queue)
  -> RGB mp.Image, NOT mirrored
  -> FaceLandmarker.detect_for_video(image, monotonic_ms)
  -> FaceSample(t, face_found, features[9], aperture)
  -> [Qt queued signal to GUI thread]
  -> blink / face-lost gate
  -> MappingModel.predict -> (x, y) px, clamped to screen
  -> OneEuroFilter x, y
  -> pause-zone detector
  -> manual-override gate
  -> SetCursorPos
  -> DwellDetector -> (optional zoom lens) -> click
  -> overlay update
```

### 5.1 Threads

| Thread | Owns | Talks to others by |
|---|---|---|
| Main (GUI) | Qt, controller, mouse calls | |
| Camera worker (`QThread`) | `VideoCapture`, `FaceLandmarker` | Signal carrying `FaceSample` |
| Hotkey | `RegisterHotKey` and its message loop | Qt signal |

Create and close the camera and landmarker on the worker thread. If the GUI is busy, keep only the newest sample.

### 5.2 Camera

Open with `cv2.CAP_DSHOW`; on failure try `cv2.CAP_MSMF`. Request the configured size and FPS, then log what was actually granted. After 30 consecutive failed reads, release and reopen with backoff 1, 2, 4, 8, then every 10 s. This covers sleep/resume and another app taking the camera.

### 5.3 Landmarker

```python
options = vision.FaceLandmarkerOptions(
    base_options=BaseOptions(model_asset_buffer=model_bytes),  # buffer avoids non-ASCII path failures
    running_mode=vision.RunningMode.VIDEO,
    num_faces=1,
    min_face_detection_confidence=0.5,
    min_face_presence_confidence=0.5,
    min_tracking_confidence=0.5,
    output_facial_transformation_matrixes=True,
)
```

Timestamps passed to `detect_for_video` must strictly increase: `ts = max(now_ms, last_ts + 1)`.

Model: `https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task`, saved to `models/face_landmarker.task`. The result has 478 landmarks; 468-477 are the irises.

### 5.4 Features

Nine values, in this order: `u, v, aperture, yaw, pitch, roll, tx, ty, tz`.

```python
# normative: features.py
from dataclasses import dataclass
import numpy as np

@dataclass(frozen=True)
class Eye:
    left: int    # corner that is left in the unmirrored image
    right: int
    upper: int
    lower: int
    iris: int

EYE_A = Eye(33, 133, 159, 145, 468)
EYE_B = Eye(362, 263, 386, 374, 473)
FEATURE_NAMES = ("u", "v", "aperture", "yaw", "pitch", "roll", "tx", "ty", "tz")

def eye_features(pts: np.ndarray, eye: Eye) -> tuple[float, float, float]:
    """pts is (478, 2) in image PIXELS (normalized x*width, y*height)."""
    a, b = pts[eye.left], pts[eye.right]
    axis = b - a
    width = float(np.linalg.norm(axis))
    if width < 1e-6:
        raise ValueError("degenerate eye")
    ex = axis / width
    ey = np.array([-ex[1], ex[0]])               # points down the face
    offset = pts[eye.iris] - (a + b) / 2.0
    u = float(offset @ ex) / width
    v = float(offset @ ey) / width
    aperture = float(np.linalg.norm(pts[eye.upper] - pts[eye.lower])) / width
    return u, v, aperture

def head_pose(matrix: np.ndarray) -> tuple[float, ...]:
    """4x4 facial transformation matrix -> (yaw, pitch, roll) degrees, (tx, ty, tz)."""
    m = np.asarray(matrix, dtype=float)
    r = m[:3, :3] / np.linalg.norm(m[:3, :3], axis=0)
    yaw = np.degrees(np.arctan2(-r[2, 0], np.hypot(r[0, 0], r[1, 0])))
    pitch = np.degrees(np.arctan2(r[2, 1], r[2, 2]))
    roll = np.degrees(np.arctan2(r[1, 0], r[0, 0]))
    return (float(yaw), float(pitch), float(roll), *(float(t) for t in m[:3, 3]))

def extract(pts: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    ua, va, aa = eye_features(pts, EYE_A)
    ub, vb, ab = eye_features(pts, EYE_B)
    return np.array([(ua + ub) / 2, (va + vb) / 2, (aa + ab) / 2, *head_pose(matrix)])
```

**Blink gate:** a sample is a blink when `aperture < tracking.blink_ratio * profile.aperture_median`. Also ignore samples for 100 ms after a blink ends.

### 5.5 Calibration and mapping

**Procedure** (full screen, dark background, runs without any input):

1. Instructions, 3 s.
2. Grid targets in normalized coordinates over {0.08, 0.5, 0.92}: all 9 points, or 4 corners plus centre for 5-point mode. For each: 800 ms settle (discard), then collect at least 1200 ms and at least 20 non-blink samples. If 20 are not reached in 4 s, retry the point once, then abort with a message.
3. Head-motion step (on by default): dot at centre, "Keep looking at the dot and slowly turn your head left, right, up and down", 6 s. Without this step the model has no information to compensate for head movement.
4. Validation: 4 new points at {0.25, 0.75}. Error is the median Euclidean distance in physical pixels.
5. Rating: `good` <= 100 px, `fair` <= 200 px, else `poor`. On `poor`, repeat once automatically, then accept the better run and warn.

Per grid point, drop samples where `u` or `v` is more than 3 median absolute deviations from that point's median.

**Model rules**

- Targets are normalized (0..1) so regularization does not depend on resolution.
- Features are centred, then divided by `max(std, floor)`, so a barely varying feature is never amplified.
- A head feature (index 3 and up) whose 5th to 95th percentile range is below its floor is **excluded** (zeroed in training, so its coefficient is 0). Otherwise the model fits it to noise and a later head movement throws the cursor off.
- Each target group has total weight 1, regardless of how many samples it holds.
- 9-point: quadratic in `u, v`, linear in the rest. 5-point: all linear.
- Ridge `alpha` is chosen by leave-one-target-out error.

```python
# normative: calibration/model.py
import numpy as np
from sklearn.linear_model import Ridge

FLOORS = np.array([0.02, 0.01, 0.03, 5.0, 5.0, 5.0, 3.0, 3.0, 3.0])
ALPHAS = (0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1.0, 3.0)
HEAD_GROUP = -1   # group id of head-motion samples; their target is (0.5, 0.5)

def expand(z: np.ndarray, degree: int) -> np.ndarray:
    z = np.atleast_2d(z)
    if degree == 1:
        return z
    u, v = z[:, 0], z[:, 1]
    return np.column_stack([u, v, u * u, u * v, v * v, z[:, 2:]])

def _weights(groups: np.ndarray) -> np.ndarray:
    ids, counts = np.unique(groups, return_counts=True)
    per_group = dict(zip(ids, counts))
    return np.array([1.0 / per_group[g] for g in groups])

def _fit(X, Y, groups, degree, alpha):
    w = _weights(groups)
    center = np.average(X, axis=0, weights=w)
    std = np.sqrt(np.average((X - center) ** 2, axis=0, weights=w))
    scale = np.maximum(std, FLOORS)
    low, high = np.percentile(X, [5, 95], axis=0)
    active = (high - low) >= FLOORS
    active[:3] = True                             # eye features are always used
    Z = (X - center) / scale * active
    ridge = Ridge(alpha=alpha).fit(expand(Z, degree), Y, sample_weight=w)
    return {"degree": degree, "alpha": alpha, "center": center.tolist(), "scale": scale.tolist(),
            "coef": ridge.coef_.tolist(), "intercept": ridge.intercept_.tolist()}

def predict_normalized(params: dict, X: np.ndarray) -> np.ndarray:
    z = (np.atleast_2d(X) - np.array(params["center"])) / np.array(params["scale"])
    return expand(z, params["degree"]) @ np.array(params["coef"]).T + np.array(params["intercept"])

def fit(X: np.ndarray, Y: np.ndarray, groups: np.ndarray, degree: int) -> dict:
    """X (n, 9) features, Y (n, 2) normalized targets, groups (n,) target ids."""
    grid_ids = [g for g in np.unique(groups) if g != HEAD_GROUP]
    best_alpha, best_err = ALPHAS[0], np.inf
    for alpha in ALPHAS:
        errors = []
        for held in grid_ids:
            test = groups == held
            train = ~test
            if np.allclose(Y[test][0], 0.5):      # head samples share the centre target
                train &= groups != HEAD_GROUP
            p = _fit(X[train], Y[train], groups[train], degree, alpha)
            errors.append(np.linalg.norm(predict_normalized(p, X[test]) - Y[test], axis=1).mean())
        if np.mean(errors) < best_err:
            best_alpha, best_err = alpha, float(np.mean(errors))
    return _fit(X, Y, groups, degree, best_alpha)
```

Pixel output: `x = clip(nx * (width - 1), 0, width - 1)`, same for `y`.

**Profile file** (`profiles/default.json`):

```json
{
  "version": 1,
  "created_utc": "2026-01-01T00:00:00Z",
  "screen": {"width": 1920, "height": 1080},
  "camera": {"index": 0, "width": 1280, "height": 720},
  "points": 9,
  "model": {"degree": 2, "alpha": 0.03, "center": [], "scale": [], "coef": [], "intercept": []},
  "aperture_median": 0.28,
  "head_baseline": {"yaw": 0.0, "pitch": 0.0, "tx": 0.0, "ty": 0.0, "tz": -50.0},
  "median_error_px": 120.0,
  "rating": "fair"
}
```

A profile is invalid, and recalibration is required, if the version, screen size, camera index or camera frame size differs, or any array has the wrong shape or a non-finite number.

**Posture drift:** if translation differs from `head_baseline` by more than 8 cm, or yaw or pitch by more than 15 degrees, for 5 s, show one tray notification suggesting recalibration. Do not recalibrate automatically.

### 5.6 One Euro Filter

One instance per axis.

```python
# normative: filtering.py
import math

def _alpha(cutoff: float, dt: float) -> float:
    return 1.0 / (1.0 + 1.0 / (2.0 * math.pi * cutoff * dt))

class OneEuroFilter:
    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.007, d_cutoff: float = 1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.reset()

    def reset(self) -> None:
        self._x = None
        self._dx = 0.0
        self._t = 0.0

    def __call__(self, x: float, t: float) -> float:
        if self._x is None:
            self._x, self._t = x, t
            return x
        dt = t - self._t
        if dt <= 0:
            return self._x
        self._dx += _alpha(self.d_cutoff, dt) * ((x - self._x) / dt - self._dx)
        cutoff = self.min_cutoff + self.beta * abs(self._dx)
        self._x += _alpha(cutoff, dt) * (x - self._x)
        self._t = t
        return self._x
```

Reset both filters after calibration, after resume, and after the face has been lost for more than 1 s.

### 5.7 Dwell detection and Anti-Midas

```python
# normative: dwell.py
from dataclasses import dataclass
from math import hypot

@dataclass(frozen=True)
class DwellResult:
    progress: float                      # 0..1
    anchor: tuple[float, float] | None
    fired: bool

class DwellDetector:
    MAX_STEP_S = 0.1    # most time a single sample may add
    MAX_GAP_S = 0.35    # a longer silence restarts the dwell

    def __init__(self, radius_px=60.0, dwell_s=1.2, grace_s=0.15, cooldown_s=1.5, rearm_factor=1.5):
        self.radius_px, self.dwell_s, self.grace_s = radius_px, dwell_s, grace_s
        self.cooldown_s, self.rearm_factor = cooldown_s, rearm_factor
        self._locked = None
        self._cooldown_until = 0.0
        self.reset()

    def reset(self) -> None:
        """Drop accumulated dwell. Cooldown and re-arm lock survive."""
        self._anchor = None
        self._count = 0
        self._held = 0.0
        self._last_t = None
        self._outside_since = None

    def _start(self, x, y):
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
```

Anti-Midas therefore has two conditions, **both** required before the next dwell: the cooldown has expired, and gaze has left `radius * rearm_factor` around the last click.

The click lands on the **anchor** (average gaze position), not on the last sample.

**Pause zone:** the rectangle `y <= pause_zone.height_px` and `|x - width/2| <= width * width_fraction / 2`. Because predictions are clamped to the screen, looking slightly above the top edge lands here. Holding for `pause_zone.dwell_ms` toggles ACTIVE/PAUSED once; gaze must leave the zone before it can toggle again. No clicks occur inside the zone.

### 5.8 Click type

`click.mode` is `auto`, `single` or `double`.

In `auto`: take the window under the target (`WindowFromPoint`), walk up with `GetParent`, and read each class with `GetClassNameW`. If any is `SHELLDLL_DefView` (Desktop icons, Explorer file list, file dialogs) use **double**; otherwise **single** (Taskbar, Start menu, buttons, Explorer navigation pane). The tray menu lets the user force `single` or `double`.

### 5.9 Zoom assist

`zoom_assist.mode` is `auto`, `on` or `off`. `auto` enables it when `profile.median_error_px > zoom_assist.auto_threshold_px`.

1. When the first dwell fires at point P, use Windows UI Automation to look for an enabled item supporting Invoke, SelectionItem, Toggle or ExpandCollapse within `clickable_radius_px`. Search P, then rings at half and full radius. If none is found or UI Automation is unavailable, skip the lens and click at P normally.
2. If an item is found, center the source and lens on the first dwell point P. Use the nearby item only to decide whether to open zoom. Lens size is 60% of screen width and height. Source size is lens size / `zoom`. Both rectangles are shifted to stay on screen.
3. Capture the source with `QScreen.grabWindow` (logical coordinates) and show it enlarged in the lens window.
4. During zoom, require gaze inside the lens rectangle. Start the ring at P's position in the enlarged image. Reduce small movements around that fixation by `fine_control_gain` (default 0.25). A gaze shift beyond the dwell radius establishes a new fixation at the gaze point and restarts the lens dwell.
5. Map the fired fine-control lens point L: `target = source_origin + (L - lens_origin) / zoom`. Within a fixation, effective target movement is `fine_control_gain / zoom` of raw gaze movement.
6. Hide the lens, move the cursor to `target`, choose the click type there, click.
7. Cancel without clicking if gaze stays outside the lens for 1 s, after `timeout_ms`, on `Esc`, or on pause.

After a click or a cancel, the main detector must be locked to the last gaze point with a fresh cooldown, so nothing fires immediately.

Overlay and lens windows call `SetWindowDisplayAffinity(hwnd, 0x11)` (`WDA_EXCLUDEFROMCAPTURE`) so they never appear in the capture. If the call fails, hide the overlay and wait 50 ms before capturing.

### 5.10 Mouse injection

- Move with `SetCursorPos` (physical pixels).
- Click with **one** `SendInput` call containing all events: down, up for single; down, up, down, up for double. A button can then never be left held.
- If `GetSystemMetrics(SM_SWAPBUTTON=23)` is non-zero, send the right-button flags so the primary button is pressed.
- Declare `argtypes` and `restype` for every function. `INPUT` must include the mouse, keyboard and hardware union members; `sizeof(INPUT) == 40` on x64.
- A failed `SetCursorPos` or a short `SendInput` count is logged at most once every 10 s and never crashes the app (this happens on the lock screen and UAC desktop).
- Windows (UIPI) silently blocks injection into elevated windows; the return value does not reveal it.

**Manual override:** after each move, record `GetCursorPos`. Before the next move, if the cursor is more than `safety.manual_override_px` from that record, the user is using the mouse or touchpad: suspend moving and dwell for `manual_override_ms`, restarting the timer while motion continues.

### 5.11 Hotkeys

Register with `RegisterHotKey(NULL, id, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, vk)` on a dedicated thread running `GetMessageW`; stop it with `PostThreadMessageW(WM_QUIT)`.

- If the **quit** hotkey cannot be registered, the app must stay PAUSED, show an error in the tray, and not allow resume.
- Quit also arms a daemon `threading.Timer(3.0, os._exit, args=(1,))` so a hung GUI cannot keep control of the mouse.
- `Esc` is handled by the focused calibration window. The lens never takes focus, so while it is open poll `GetAsyncKeyState(VK_ESCAPE)`. If `safety.esc_quits_globally` is true, poll all the time and quit on press. Never register `Esc` with `RegisterHotKey`; that would steal it from every application.

### 5.12 Overlay

A small window (160x160 logical) that follows the cursor, not a full-screen window: much less compositing work.

Flags: `FramelessWindowHint | WindowStaysOnTopHint | Tool | WindowTransparentForInput | WindowDoesNotAcceptFocus`. Attributes: `WA_TranslucentBackground`, `WA_ShowWithoutActivating`.

Look: thin cyan (`#35E0FF`) reticle ring of radius 14 with four short ticks, about 60% opacity; progress arc of radius 24, 4 px, clockwise from 12 o'clock; brief 200 ms expanding pulse on click; grey and dashed when held (blink, face lost, manual override). Repaint only on change, at most 60 Hz.

Some Windows system surfaces (Start menu, some shell flyouts) can draw above topmost windows, so the ring may be hidden there while clicking still works. Re-assert topmost every 2 s without activating.

## 6. Controller states

```
STARTING -> NEEDS_CALIBRATION        no valid profile
STARTING -> PAUSED                   valid profile and startup.start_paused
STARTING -> COUNTDOWN(3 s) -> ACTIVE valid profile
ACTIVE  <-> PAUSED                   hotkey, tray, pause zone
any     -> CALIBRATING               hotkey, tray; returns to COUNTDOWN, or to the previous state on cancel
any     -> ERROR                     camera or model failure; leaves ERROR when it recovers, into PAUSED
any     -> exit                      quit
```

Within ACTIVE, `face_lost`, `blink` and `manual_override` are temporary **holds**: no cursor movement, no clicks. Face lost for more than 0.35 s resets the dwell. The pause zone works in both ACTIVE and PAUSED; hotkey or tray resume goes through COUNTDOWN. In NEEDS_CALIBRATION, calibration starts automatically after a 5 s notification unless cancelled.

## 7. Configuration

`config.json`, with these defaults. Unknown keys are ignored with a warning; an invalid value falls back to its default; a corrupt file is renamed to `config.json.bad` and replaced. Writes are atomic (temp file then `os.replace`).

```json
{
  "version": 1,
  "camera": {"index": 0, "width": 1280, "height": 720, "fps": 30},
  "calibration": {"points": 9, "head_motion": true},
  "tracking": {"blink_ratio": 0.55},
  "filter": {"min_cutoff": 1.0, "beta": 0.007, "d_cutoff": 1.0},
  "dwell": {"radius_px": 60, "dwell_ms": 1200, "grace_ms": 150, "cooldown_ms": 1500, "rearm_factor": 1.5},
  "click": {"mode": "auto"},
  "zoom_assist": {"mode": "auto", "zoom": 3.0, "auto_threshold_px": 50, "timeout_ms": 6000, "clickable_radius_px": 160.0, "fine_control_gain": 0.25},
  "pause_zone": {"enabled": true, "dwell_ms": 2000, "height_px": 40, "width_fraction": 0.2},
  "safety": {"manual_override_ms": 2000, "manual_override_px": 8, "esc_quits_globally": false},
  "hotkeys": {"toggle": "ctrl+shift+e", "calibrate": "ctrl+shift+c", "quit": "ctrl+shift+q"},
  "startup": {"start_paused": false}
}
```

## 8. Performance targets

| Metric | Target | Measure |
|---|---|---|
| Processed frame rate, ACTIVE | >= 30 FPS if the camera delivers it; never below 24 | 60 s average in log |
| Frame rate, PAUSED | about 10 FPS | log |
| Inference time | median <= 25 ms | log |
| Frame capture to cursor move | median <= 80 ms | timestamps |
| CPU | <= 25% of total on a recent 8-thread laptop | Task Manager |
| Memory | <= 500 MB | Task Manager |
| Start to tracking | <= 8 s with a saved profile | stopwatch |

These are targets to measure, not guarantees. If CPU is too high, first lower the camera to 640x480 and report the accuracy change.

Log one performance line every 30 s. Never log images or landmarks.

## 9. Edge cases

| Case | Required behaviour |
|---|---|
| Poor lighting or no face | Hold; after 3 s show "face not found" in the tray |
| Strong backlight | Verification script warns if mean frame brightness < 60 or > 200 |
| Glasses glare | Documented; calibration rating exposes it |
| Two faces | Only the first detected face is used (`num_faces=1`) |
| Multiple monitors | Gaze maps to the primary monitor only. Never move outside it. Log a notice |
| DPI scaling | Section 4 |
| Resolution or scale change at runtime | Pause, notify, require recalibration if physical size changed |
| Sleep, lock, camera unplugged | Reopen with backoff; resume as PAUSED |
| Second instance | Exit quietly using named mutex `Local\GazeOpen` |
| Launched by `pythonw` | `sys.stdout` and `sys.stderr` are `None`; log to file only |
| Camera not ready at login | Retry for 60 s before showing an error |
| Unhandled exception in any thread | Log, stop moving the mouse, show tray error |

## 10. Security and privacy

No network calls from GazeOpen's own code except the explicit model download script. No frame, screenshot or landmark is written to disk. The zoom capture stays in memory and is discarded when the lens closes. Never require or request elevation. MediaPipe itself states that it sends usage metrics; see README.
