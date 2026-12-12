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


| 4 | awaiting-human | 2026-12-12 | Dwell opening and zoom assist implemented. Latest pure suite: 61 passed, 2 deselected. User estimates 16–17 intended openings out of 20 with enlarged Desktop icons after the zoom fixes. Remaining behavior checks are listed below. |

## Phase 4 human checks

With enlarged Desktop icons, the user estimates about 5 intended openings in 10 attempts.
Holding the pointer on an icon during dwell was difficult. This is the baseline before
startup sensitivity presets. Normal uses the existing configuration. Low and high scale
filter responsiveness and lens gain by 0.5 and 2 respectively (lens gain capped at 1).
In a subsequent 20 attempts with large icons, the user estimates about 14 intended
openings (target 16). The main difficulty was switching from the neighboring icon
in a column at the extreme left after zoom opened. The preset used was not reported.
Updated the zoom ring to start on the magnified item and to restart dwell where the
user looks after a larger gaze shift. Repeat the 20 attempts with this correction.

The user reports that switching from I2 to I1 now works. A dwell beside a folder
could open a view of another area. The lens now uses the first dwell position for
capture and selection geometry. The nearby clickable item still gates zoom.

- [x] User ran `\.venv\Scripts\python.exe -m pytest -q -m desktop`: 2 passed, 51 deselected in 2.78s; overlay click-through and cursor movement verified.
- [ ] Verify overlay follows the cursor, dwell progress is smooth, and it does not block physical clicks.
- [ ] Verify dwell opens Desktop folders once, Taskbar items single-click, and continued staring does not repeat clicks.
- [ ] Verify that dwelling beside a folder within 160 px opens a lens showing that area, a second dwell selects the magnified folder, and looking away cancels. Verify zoom skips areas with no nearby clickable item.
- [x] User estimates 16–17 intended Desktop icon openings out of 20 with enlarged icons, meeting the target of 16 by their estimate. Sensitivity preset not reported.

Taskbar icons and window close, minimize, and maximize buttons remain difficult
to aim at. The user is satisfied with large-icon opening and has deferred further calibration.

## Prototype control picker

At the user's request, the terminal command now opens a small control picker.
Selecting Vision starts the existing gaze runtime with its saved settings and manual
override. User verified that the picker and touchpad override work for gaze.
Windows login startup is deferred.

Hand pointer is now selectable. Its session profile is a fixed movement box
(44% of camera width, 50% of height) and an eye-aperture baseline collected
during the steady three-second countdown. Its pinch thresholds use thumb-to-index
distance divided by palm width. Crossing 0.28 triggers a single primary click
after release at 0.48. Mouse/touchpad override uses the existing safety settings.
Hand mode uses the existing Python packages and the official MediaPipe hand model.
This prototype extension was requested separately from Phase 5.

Pure tests: 68 passed, 2 deselected. The installed hand model loaded and returned
zero hands for a synthetic blank frame. Live checks pending: lock the box, reach
all edges, pinch/hold/release, lower and raise the hand, recenter, and test takeover.

After live use, the user reported that bending the index finger to pinch shifted
the click. The thumb tip now sets the box center and drives the guide and cursor.
Moving the index finger toward the thumb triggers the same single-click gesture.
Pure suite: 69 passed, 2 deselected. Thumb aiming during a live pinch is pending.

Hand mode now pauses when all five digits are extended. Resume is explicit and
preserves the calibrated box. Its panel has a session-only sensitivity slider
(50–200%, default 100%) that adjusts response inside the box. The synthetic gesture,
pause, and slider checks passed in the pure suite: 71 passed, 2 deselected in 3.03s.
Live checks pending: open-hand pause, resume after relaxing the hand, and slider feel.

Hand pointer now prompts to quit when only thumb and pinky are extended.
Holding for 1.5 seconds confirms through the existing quit path. Releasing
or losing tracking cancels the hold. Works while paused. Pure suite: 72 passed,
2 deselected in 3.06s. Live gesture recognition remains to be checked.

Removed the hand sensitivity slider at the user's request and restored the original
linear thumb-to-screen mapping. Pure suite: 72 passed, 2 deselected in 3.04s.

Hand pointer now toggles pause/resume once per open-palm presentation. A visible
relaxed hand for 0.25 s rearms the gesture. Pure suite: 73 passed, 2 deselected in
3.06s. Live check: open, relax, open again, then relax and aim.

User confirmed hand pause/resume and index-pinch single click. Added a dedicated
middle-finger-to-thumb pinch for a native double-click while the index stays clear.
Pure suite: 74 passed, 2 deselected in 3.03s. Live folder-opening check pending.

User confirmed live folder opening with the middle pinch. Hand mode now supports
a ring-to-thumb pinch for a secondary click as a requested exception to the original
scope. An ambiguous pinch requires release before retrying. Pure suite: 78 passed,
2 deselected in 3.11s. Opening a folder context menu on the live desktop is pending.

Removed the ring-pinch right-click at the user's request after reported accidental
pauses. Restored index-pinch single click and middle-pinch double click behavior.
Pure suite: 74 passed, 2 deselected in 3.12s.

## Offline conversation with hand control

The picker now offers Offline voice + hand pointer. Windows desktop speech
recognition and SAPI handle audio locally. The optional llama-cpp-python CPU
runtime and pinned Qwen2.5 1.5B Instruct model were installed with permission.
The model is 1,117,320,736 bytes and passed its SHA-256 check. Runtime 0.3.38
failed on this CPU with an illegal instruction; 0.3.2 passed real inference.
Recent dialogue stays in memory. Replies play sentence by sentence. This first
version takes turns listening and speaking and offers a Stop spoken reply button.

Spoken click, double-click, secondary click and scrolling use the target at
speech onset plus fresh hand safety checks. Hand gestures are unchanged. The
voice-only secondary click and scrolling extend the original gaze scope.
No cloud service, new hand gesture, or startup integration was added.

Verification: pytest -q reported 91 passed, 2 deselected in 3.00s. pip check
reported No broken requirements found. scripts/verify_voice.py completed two
offline turns with synthesized input and muted Windows playback. It recognized
"How do I open a folder" and the follow-up "Can you say that again"; both replies
described aiming with the thumb and saying "open this". Verified speech playback
completion before opening the next microphone turn after fixing a SAPI timing race.
Remaining human check: recognition with the actual microphone, audible reply
latency while tracking the hand, and pointing at a folder for a spoken right-click.

## New-computer gaze onboarding

Added setup.cmd and NEW_USER_SETUP.md for installing the pinned dependencies
and face/hand models into a fresh checkout. Selecting gaze with no compatible
local profile guides the user through calibration and goes straight into the
normal countdown. Reuse now checks the computer name and ordered Windows camera
inventory as well as screen size, configured camera index and frame size. A legacy
profile or unavailable device identity prompts calibration. This check runs at
startup; physically moving a webcam still requires manual recalibration.

Pure and offscreen checks: 99 passed, 2 deselected in 4.70s. pip check: No broken
requirements found. The new tests simulate first use, profile reuse, cancellation
and camera changes, and verify guided calibration saves and returns without the
standalone preview. A clean install and live calibration on a second PC remain
human checks. No startup-folder or voice changes were made for this request.
