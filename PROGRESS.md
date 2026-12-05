# GazeOpen Progress

| Phase | Status | Date | Notes |
|---|---|---|---|
| 1 | done | 2026-12-04 | Python 3.12 x64 environment, scaffold, editable install, and model download completed. Pure tests: 8 passed. Camera verification passed: headless 29.7 FPS and visual 29.6 FPS; face and iris ratios 1.0; inference median 16.0 ms; brightness 137.5 and 135.4. User confirmed iris points stayed aligned during movement and head turns. |
| 2 | done | 2026-12-04 | Added defaults, One Euro filtering, Ridge mapping, calibration session/UI, profile persistence, and camera worker. Automated tests: 19 passed. Profile created; final median validation error 103 px (fair), following earlier runs at 71 px (good) and 133 px (fair). User confirms preview moves in the correct direction and approaches gaze targets, with a small residual offset. Fair/poor calibrations repeat once and retain the lower error. Quadratic profile validation uses 12 coefficients. Targets intentionally use 8%/92% margins. |
| 3 | done | 2026-12-05 | Implemented controller, dwell and pause-zone logic, Win32 mouse/hotkeys/single-instance, dry-run, and runtime wiring. Automated checks: 40 passed, 1 desktop test deselected; user desktop test passed (1 passed). User verified dry-run did not move the cursor, normal gaze movement across the full screen including Taskbar and Start, pause/resume, recalibration, touchpad override, pause zone, Esc in another app, and Ctrl+Shift+Q exit. Filter cutoff 0.7 reduced vibration without feeling slow. Residual small gaze-to-cursor offset remains. |


## Phase 1 human checks

- [x] Headless camera verification: 300 frames, 29.7 FPS, face ratio 1.0, iris ratio 1.0, inference median 16.0 ms, brightness 137.5, passed=true.
- [x] Visual camera verification: 300 frames, 29.6 FPS, face ratio 1.0, iris ratio 1.0, inference median 16.0 ms, brightness 135.4, passed=true; user confirmed points stayed on irises while looking around and turning the head.

## Phase 2 human checks

- [x] Calibration completed; profile exists in `%LOCALAPPDATA%\GazeOpen\profiles\default.json`.
- [x] Calibration targets were near screen edges at current scaling; positions are intentionally inset 8%/92%.
- [x] Validation error 103 px, fair (earlier runs 71 px good; 133 px fair), below the 250 px stop threshold.
- [x] Preview follows gaze in the correct direction and approaches targets; user reports a small residual offset.

## Phase 3 human checks

- [x] User ran `\.venv\Scripts\python.exe -m pytest -q -m desktop`: 1 passed, 39 deselected in 11.30s; cursor movement/readback succeeded.
- [x] User ran `\.venv\Scripts\python.exe -m gazeopen --dry-run`; output reached ACTIVE and shut down PAUSED; user reports real cursor stayed still.
- [x] User confirmed gaze cursor movement across the entire screen, including Desktop, Taskbar, and Start button; small residual offset remains.
- [x] Ctrl+Shift+E pause/resume works; Ctrl+Shift+C recalibration completed but gaze tracking remains somewhat offset.
- [x] Ctrl+Shift+Q exits GazeOpen correctly.
- [x] User confirmed touchpad override works correctly.
- [x] User confirmed pause-zone pause/resume works correctly.
- [x] User tested Esc in Notepad Find while GazeOpen was running; Find closed and GazeOpen remained running.


