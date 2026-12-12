# GazeOpen Implementation Plan

Five phases, executed strictly in order. One phase per session unless the user says otherwise. `ARCHITECTURE.md` (cited as "A§n") defines behaviour; its normative code blocks are to be implemented as written.

## How each phase ends

1. All **automated checks** pass. Paste the real command output in your report.
2. Update `PROGRESS.md`:

   ```
   | Phase | Status | Date | Notes |
   |---|---|---|---|
   | 1 | awaiting-human | YYYY-MM-DD | ... |
   ```

   Status is one of `not-started`, `in-progress`, `awaiting-human`, `done`, `blocked`.
3. List the **human checks** for the user and stop.
4. Mark `done` only when the user confirms them.

All commands are PowerShell from the repository root. `PY` below means `.\.venv\Scripts\python.exe`; write it out in full when running.

Test markers (declare in `pyproject.toml`):

- *(unmarked)*: pure tests, no hardware, run anywhere.
- `desktop`: needs an unlocked Windows desktop; may open windows and move the mouse. Excluded by default. Tell the user before running these.
- `camera`: needs the webcam. Excluded by default.

---

## Phase 1: Scaffolding, environment, camera and iris verification

### Goal
A reproducible environment and proof that the webcam plus MediaPipe delivers iris landmarks and head pose on this laptop.

### Files to create
`requirements.txt`, `pyproject.toml`, `.gitignore`, `PROGRESS.md`, `scripts/download_model.py`, `scripts/verify_camera.py`, `src/gazeopen/{__init__,paths,logging_setup,types,capture,landmarks,features}.py`, `src/gazeopen/platform_win/{__init__,dpi,screen}.py`, `tests/test_features.py`, `tests/test_environment.py`

### Exact technical details

1. Check the interpreter: `py -3.12 -c "import sys, struct; print(sys.version, struct.calcsize('P')*8)"` must show 3.12 and 64. If missing, stop and ask the user to install it.
2. `requirements.txt`, exactly:

   ```
   mediapipe==1.2.3
   opencv-contrib-python
   numpy>=2.1,<3
   scikit-learn>=1.8,<2
   PyQt6>=6.11,<7
   pytest>=8
   ```

   Do not add `opencv-python`, `pyautogui` or `pynput`.
3. `pyproject.toml`: setuptools backend, `src` layout, `requires-python = ">=3.12,<3.13"`, package name `gazeopen`. Dependencies stay in `requirements.txt`. Under `[tool.pytest.ini_options]` set `testpaths = ["tests"]`, the two markers, and `addopts = "-m 'not desktop and not camera'"`.
4. Create the environment:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install --upgrade pip
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe -m pip install -e .
   .\.venv\Scripts\python.exe -m pip freeze --exclude-editable > requirements.lock.txt
   ```

   If resolution fails, report the full error and stop. Do not loosen the MediaPipe pin on your own.
5. `.gitignore`: `.venv/`, `models/`, `__pycache__/`, `*.egg-info/`, `*.log`, `.pytest_cache/`.
6. `download_model.py`: standard library only. Download the URL in A§5.3 to a temporary file, require size > 1,000,000 bytes, then `os.replace` into `models/face_landmarker.task`. Skip if present unless `--force`.
7. `paths.py`: repository root, model path, and `%LOCALAPPDATA%\GazeOpen\{config.json,profiles\,logs\}`, creating folders on demand. Environment variable `GAZEOPEN_HOME` overrides the base folder (tests use it).
8. `logging_setup.py`: rotating file handler (1 MB, 3 backups); add a console handler only if `sys.stderr` is not `None`.
9. `types.py`: frozen dataclass `FaceSample(t: float, face_found: bool, features: np.ndarray | None, aperture: float, inference_ms: float)`; `t` is `time.monotonic()` at frame capture.
10. `capture.py`, `landmarks.py`: A§5.2, A§5.3. `features.py`: A§5.4. `dpi.py`: A§4. `screen.py`: `primary_size()` via `GetSystemMetrics(0)` and `(1)`, after DPI awareness.
11. `verify_camera.py` options: `--frames N` (default 300), `--headless`, `--camera I`. Without `--headless`, show a **mirrored copy for display only** with iris and eye-corner points, FPS, and features; `Q` closes. Inference always uses the unmirrored frame. At the end print one JSON line:

    ```json
    {"frames":300,"fps":29.8,"face_ratio":0.99,"iris_between_corners_ratio":0.99,"inference_ms_median":14.2,"brightness_mean":118,"passed":true}
    ```

    `iris_between_corners_ratio` is the share of face frames where, for both eyes, the iris centre's x lies between that eye's two corners. This catches wrong landmark indices.
    `passed` requires `fps >= 24`, `face_ratio >= 0.95`, `iris_between_corners_ratio >= 0.95`. Exit code 0 if passed, else 1. Print a lighting warning if brightness < 60 or > 200.

### Tests
- `test_features.py`: synthetic 478-point array. Centred iris gives `u≈0, v≈0`; iris moved right gives `u>0`; moved down gives `v>0`; rotating all points by 10 degrees leaves `u, v` unchanged (tolerance 1e-6); scaling all points leaves them unchanged; identity matrix gives zero angles.
- `test_environment.py`: `mediapipe.tasks` imports; no file in `src/` or `scripts/` contains `mp.solutions`; exactly one of the `opencv-python` / `opencv-contrib-python` distributions is installed and it is contrib.

### Verification / acceptance criteria
**Automated**
```powershell
PY -m pytest -q
PY scripts\download_model.py
PY scripts\verify_camera.py --headless
```
All exit 0. The last one needs the user sitting in front of the camera; tell them first. If camera access is blocked in your sandbox, ask the user to run it and paste the JSON.

**Human**
- [ ] `PY scripts\verify_camera.py` shows points that stay on both irises while looking around and turning the head slightly.
- [ ] FPS shown is 24 or higher.

---

## Phase 2: Calibration UI, Ridge mapping and One Euro smoothing

### Goal
Full-screen calibration that produces a saved profile, a measured pixel error, and a smoothed on-screen gaze preview. No mouse control yet.

### Files to create or modify
`src/gazeopen/{filtering,config}.py`, `src/gazeopen/calibration/{__init__,model,profile,session,window}.py`, `src/gazeopen/calibrate.py`, `src/gazeopen/capture.py` (add the `QThread` worker), `tests/test_filtering.py`, `tests/test_model.py`, `tests/test_profile.py`, `tests/test_session.py`

### Exact technical details
1. `config.py`: dataclasses mirroring A§7 with defaults. This phase only needs in-memory defaults plus read-only JSON loading; full validation comes in Phase 5.
2. `filtering.py`: A§5.6. `calibration/model.py`: A§5.5 code.
3. `session.py`: pure state machine for A§5.5 steps. Interface: `start(t)`, `add(sample)`, `view() -> (phase, target_norm, fraction)`, `done`, `failed`, `result()`. It owns outlier rejection, group ids (0..8 grid, `HEAD_GROUP` for head motion), validation error, rating, `aperture_median`, and `head_baseline`. Time comes only from sample timestamps.
4. During validation, prediction uses the fitted model; for each validation point take the median predicted position, then the median of the 4 distances.
5. `profile.py`: save atomically, load, and validate per A§5.5. Return a reason string for rejection.
6. `window.py`: frameless, full screen on the primary monitor, background `#0B0F14`, pulsing cyan dot that shrinks during collection, short instruction text, `Esc` cancels. Dot positions are computed in physical pixels and divided by `devicePixelRatio()`.
7. `calibrate.py` (`PY -m gazeopen.calibrate [--points 5|9]`): enable DPI awareness, start the camera thread, run calibration, save the profile, show the error and rating for 3 s, then show a full-screen preview with a filtered gaze dot until `Esc`.
8. The camera worker is a `QThread` that emits `FaceSample` (A§5.1).

### Tests
Synthetic data generator, seeded: for normalized target `(tx, ty)` and head yaw `w` degrees:
`u = 0.16*(tx-0.5) - 0.004*w`, `v = 0.07*(ty-0.5)`, `aperture = 0.28`, pose `(yaw, pitch, roll, tx, ty, tz) = (w, 0, 0, 0, 0, -50)`; add Gaussian noise with std 0.002 to `u` and `v`, 0.2 to the angles and 0.1 to the translations; 30 samples per grid point; head group: 150 samples at centre with `w` uniform in [-10, 10].

- `test_model.py`:
  - 9-point, still head: median error on a 5x5 test grid (0.1 to 0.9, `w = 0`) < 0.05 (normalized).
  - With head group, `w = 8` on the test grid: median error < 0.08.
  - **Without** head group: the coefficients of all six head features are exactly 0, and adding `(8, 8, 8, 5, 5, 8)` to the six pose values of the test samples changes no prediction by more than 1e-9.
  - 5-point linear: median error < 0.05.
  - `predict_normalized` after a JSON round trip equals the original within 1e-12.
- `test_filtering.py`: constant input stays constant; for a still signal at 30 Hz with Gaussian noise of std 20 px (seeded, 600 samples, first 30 skipped), output std is below 0.6 of input std; after a 1000 px step the output is within 50 px after 0.5 s; non-increasing timestamps do not raise.
- `test_profile.py`: round trip; rejects wrong version, screen size, camera index or frame size, bad shape, and NaN.
- `test_session.py`: drives a full run with synthetic samples; too few valid samples leads to one retry then failure; blinks are not collected.

### Verification / acceptance criteria
**Automated:** `PY -m pytest -q` exits 0.

**Human**
- [ ] `PY -m gazeopen.calibrate` runs from start to finish with no keyboard or mouse input.
- [ ] Dots reach the screen corners correctly at your display scaling (for example 150%).
- [ ] A profile file appears in `%LOCALAPPDATA%\GazeOpen\profiles\`.
- [ ] Record the reported `median_error_px` and rating in `PROGRESS.md`.
- [ ] The preview dot follows your gaze in the right direction (not mirrored, not inverted) and does not visibly shake when you stare.

If the median error is above 250 px, stop and improve lighting and camera position before Phase 3.

---

## Phase 3: Native cursor control and safety hotkeys

### Goal
Gaze moves the real Windows cursor, with every safety control working. No clicking yet.

### Build order
Safety first: hotkeys and watchdog, then `--dry-run`, then cursor movement.

### Files to create or modify
`src/gazeopen/{__main__,app,controller,dwell}.py`, `src/gazeopen/platform_win/{mouse,hotkeys,single_instance}.py`, `tests/test_controller.py`, `tests/test_dwell.py`, `tests/test_hotkey_parsing.py`, `tests/test_win32.py`; reuse `calibration/`

### Exact technical details
1. `hotkeys.py`: parse strings such as `ctrl+shift+e` into `(modifiers, vk)`; thread, registration, failure reporting, watchdog and `Esc` polling per A§5.11. Constants: `MOD_CONTROL=0x2`, `MOD_SHIFT=0x4`, `MOD_NOREPEAT=0x4000`, `WM_HOTKEY=0x0312`, `WM_QUIT=0x0012`.
2. `mouse.py`: `move(x, y)`, `position()`, `click(count)` per A§5.10. Implement `click` now with tests, but do not call it from the app until Phase 4.
3. `single_instance.py`: `CreateMutexW`, `ctypes.get_last_error() == 183` means already running.
4. `dwell.py`: A§5.7 code, plus `PauseZone` per A§5.7.
5. `controller.py`: states and holds per A§6; per-sample order per A§5. Constructor: `Controller(config, model, screen_size, mouse, view, clock)`. `mouse` and `view` are protocols so tests use fakes. Manual override per A§5.10.
6. `__main__.py` flags: `--dry-run` (uses a mouse object that only logs; nothing moves or clicks), `--recalibrate`, `--debug`.
7. `app.py` start order: DPI awareness, logging, single instance, `QApplication` with `setQuitOnLastWindowClosed(False)`, config, hotkeys, profile (run calibration if invalid), camera thread, controller. Shutdown order: stop moving, stop hotkeys, stop and join camera thread, quit Qt.
8. Wrap `sys.excepthook` and `threading.excepthook`: log and force PAUSED.
9. Until the tray exists (Phase 5), report state changes in the log and console.

### Tests
- `test_controller.py` with fakes: no movement while PAUSED, blinking, face lost, or overridden; cursor stays within the primary screen; pause zone toggles once per entry; countdown precedes ACTIVE; failed quit-hotkey registration prevents resume; dry-run never calls the real mouse.
- `test_dwell.py` (30 Hz synthetic, all times in seconds):
  - still gaze fires once, between 1.19 and 1.30 s;
  - continuing to stare for 10 s fires no second time;
  - after leaving the re-arm radius and returning once cooldown has passed, it fires again;
  - after a fire at 1.2 s, leaving at once and returning within the cooldown produces no fire before 3.8 s;
  - a 0.1 s excursion does not reset progress; a 0.3 s excursion does;
  - a 1 s gap in samples resets progress;
  - noise with std 10 px still fires.
- `test_hotkey_parsing.py`: valid strings, unknown key, missing modifier rejected.
- `test_win32.py` (skip unless `sys.platform == "win32"`): `ctypes.sizeof(INPUT) == 40` (unmarked); `desktop`: move to 5 points and read each back within 1 px, restoring the original position.

### Verification / acceptance criteria
**Automated**
```powershell
PY -m pytest -q
PY -m pytest -q -m desktop      # warn the user first
```

**Human** (run `--dry-run` first, then normally)
- [ ] In dry-run the real cursor never moves.
- [ ] Normally, the cursor follows your gaze on Desktop, Taskbar and Start menu.
- [ ] `Ctrl+Shift+E` pauses and resumes instantly, even with another app focused.
- [ ] `Ctrl+Shift+C` recalibrates. `Ctrl+Shift+Q` exits and no `python` process remains.
- [ ] Touching the touchpad takes control back for about 2 s.
- [ ] Looking above the top-centre edge for 2 s pauses; doing it again resumes.
- [ ] `Esc` in another app behaves normally and does not quit GazeOpen.

---

## Phase 4: HUD overlay, dwell-to-open, click type and zoom assist

### Goal
Complete hands-free opening with visible feedback.

### Files to create or modify
`src/gazeopen/zoom.py`, `src/gazeopen/ui/{__init__,overlay,lens}.py`, `src/gazeopen/platform_win/window_probe.py`, `controller.py`, `app.py`, `tests/test_zoom.py`, `tests/test_click_mode.py`, `tests/test_overlay_desktop.py`

### Exact technical details
1. `overlay.py`: A§5.12. API: `set_state(x_px, y_px, progress, held)`, `pulse()`, `hide()`.
2. Connect `DwellDetector` to the controller; on `fired`, click at the anchor.
3. `window_probe.py`: returns the class-name chain at a point (A§5.8). The decision `choose_clicks(mode, class_chain) -> 1 | 2` is a pure function.
4. `zoom.py`: pure `lens_geometry(point, screen_size, zoom) -> (source_rect, lens_rect)` and `lens_to_screen(point, source_rect, lens_rect)`.
5. `lens.py` and the controller sub-state `ZOOMING`: A§5.9. Same click-through flags as the overlay. Thin cyan border; progress ring still drawn by the overlay.
6. `SetWindowDisplayAffinity(int(widget.winId()), 0x11)` after each window is shown.
7. Start with `--dry-run` support intact: in dry-run, log `would click xN at (x, y)`.

### Tests
- `test_zoom.py`: rectangles stay on screen at all four corners; `lens_to_screen` of the lens centre equals the source centre.
- `test_click_mode.py`: forced modes; chain containing `SHELLDLL_DefView` gives 2 in auto; `Shell_TrayWnd` gives 1.
- `test_overlay_desktop.py` (`desktop`): open a target widget, place the overlay over it, inject two clicks at the centre with `mouse.click(2)`, and assert the Windows hit-test reaches the target and it receives both click sequences. A Qt test widget may not expose a native double-click notification, so accept either two press/release pairs or a press/release/double/release sequence.

### Verification / acceptance criteria
**Automated:** `PY -m pytest -q` and `PY -m pytest -q -m desktop` exit 0.

**Human**
- [ ] The ring follows the cursor, fills smoothly, and never blocks a physical click.
- [ ] Dwelling on a large Desktop folder opens it exactly once (two dwells when zoom assist is on).
- [ ] Dwelling on a Taskbar icon single-clicks it.
- [ ] Continuing to stare does not click again.
  - [ ] With zoom assist on, the lens appears only near an enabled UI Automation clickable item, magnifies the area around the first dwell, uses reduced fine-control sensitivity, and looking away cancels.
- [ ] Out of 20 attempts on Desktop icons, record how many hit the intended one in `PROGRESS.md`. Target: at least 16. If lower, tune per README and record the settings.

---

## Phase 5: Tray, persistence and Windows startup

### Goal
A background app that survives restarts and starts at login.

### Files to create or modify
`src/gazeopen/ui/tray.py`, `config.py`, `calibration/profile.py`, `app.py`, `install_startup.bat`, `uninstall_startup.bat`, `scripts/startup_shortcut.ps1`, `tests/test_config.py`, `README.md` (only to correct anything that differs from the build)

### Exact technical details
1. `tray.py`: `QSystemTrayIcon` with an icon drawn in code: cyan active, amber paused, red error, grey calibrating. Menu: status line (disabled); Pause/Resume; Recalibrate; Click mode (Auto, Single, Double); Zoom assist (Auto, On, Off); Dwell time (0.8, 1.2, 1.6, 2.0 s); Start paused; Open settings file; Open log folder; Quit. Menu changes save immediately. Use tray messages for notifications.
2. `config.py`: full A§7 rules. Accept numeric ranges: `dwell_ms` 400..5000, `radius_px` 15..300, `cooldown_ms` 300..10000, `zoom` 1.5..6, `blink_ratio` 0.2..0.9, `points` 5 or 9. Add "Reload settings" to the menu.
3. Profiles: load at start; on screen-size or camera mismatch, say why and recalibrate. Keep one backup `default.prev.json`.
4. Camera retry at login, posture-drift notice, and resolution-change handling per A§9.
5. `scripts/startup_shortcut.ps1`:

   ```powershell
   param([ValidateSet('Install','Uninstall')][string]$Action = 'Install')
   $ErrorActionPreference = 'Stop'
   $repo = Split-Path -Parent $PSScriptRoot
   $link = Join-Path ([Environment]::GetFolderPath('Startup')) 'GazeOpen.lnk'
   if ($Action -eq 'Uninstall') {
       if (Test-Path -LiteralPath $link) { Remove-Item -LiteralPath $link }
       Write-Host 'GazeOpen startup entry removed.'
       exit 0
   }
   $pythonw = Join-Path $repo '.venv\Scripts\pythonw.exe'
   if (-not (Test-Path -LiteralPath $pythonw)) { Write-Error "Not found: $pythonw" }
   $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
   $shortcut.TargetPath = $pythonw
   $shortcut.Arguments = '-m gazeopen'
   $shortcut.WorkingDirectory = $repo
   $shortcut.Description = 'GazeOpen hands-free control'
   $shortcut.Save()
   Write-Host "Installed: $link"
   ```

6. `install_startup.bat`:

   ```bat
   @echo off
   powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\startup_shortcut.ps1" -Action Install
   exit /b %ERRORLEVEL%
   ```

   `uninstall_startup.bat` is identical with `-Action Uninstall`.

### Tests
- `test_config.py` (using `GAZEOPEN_HOME`): defaults created; partial file merged; unknown key ignored; out-of-range value replaced by default; corrupt file renamed to `.bad`; atomic round trip.

### Verification / acceptance criteria
**Automated**
```powershell
PY -m pytest -q
PY -m pytest -q -m desktop
.\install_startup.bat
Test-Path "$([Environment]::GetFolderPath('Startup'))\GazeOpen.lnk"   # True
.\uninstall_startup.bat
Test-Path "$([Environment]::GetFolderPath('Startup'))\GazeOpen.lnk"   # False
```
Warn the user before touching the Startup folder.

**Human**
- [ ] Tray icon colour matches state and every menu item works.
- [ ] After restarting the app, no recalibration is needed.
- [ ] After `install_startup.bat` and a reboot, GazeOpen starts with no console window.
- [ ] Launching a second copy does nothing.
- [ ] After sleep and resume, it comes back paused and can be resumed.
- [ ] Over 10 minutes of use, CPU and memory are recorded in `PROGRESS.md` against A§8.

---

## Definition of done
All five phases are `done`, `PY -m pytest -q` passes, and measured accuracy, frame rate, CPU and memory are written in `PROGRESS.md`. Anything missing a target is listed there, not hidden.
