# AGENTS.md

Instructions for the coding agent building GazeOpen: a Windows 11 webcam gaze-control app in Python.

## Read order
1. This file.
2. `PROGRESS.md` (if absent, nothing is built yet; start at Phase 1).
3. `ARCHITECTURE.md`, in full.
4. In `IMPLEMENTATION_PLAN.md`: the introduction and the current phase.

## Workflow
- Work on the **first phase not marked `done`**. Never start the next one in the same session unless the user explicitly says so.
- If that phase is `awaiting-human`, ask for the human check results. Do not build ahead.
- Create only what the current phase needs.
- Write tests with the code, run them, and fix failures before reporting.
- Do not commit or push unless the user asks.
- Finish with: files changed, commands run and their actual output, human checks to perform, and any deviation from the spec.

## When the spec and reality disagree
Do not ask about details you can settle from these documents. Precedence: safety rules below, then `ARCHITECTURE.md`, then `IMPLEMENTATION_PLAN.md`, then `README.md`. For an unspecified detail, take the simplest option and note it in `PROGRESS.md`. Stop and ask only if:
- a dependency will not install or an API differs from the spec,
- a safety rule would have to be broken,
- a normative code block is wrong (show the failing test),
- hardware or permissions are unavailable.

Never weaken a test, change a threshold or skip a check to make a phase pass. Never report a check as passed if you did not run it.

## Environment
- Windows 11 x64, PowerShell, Python 3.12 x64 in `.venv`.
- Always call `.\.venv\Scripts\python.exe` directly; do not rely on activation.
- Do not install anything globally. Do not add a dependency without asking.

## Coding standards
- Type hints on all functions; `from __future__ import annotations`.
- `@dataclass(frozen=True)` for values passed between threads.
- `pathlib.Path` for paths; `logging` instead of `print` in `src/`.
- `time.monotonic()` for all timing. Pure logic takes time as an argument and never sleeps.
- Modules stay focused and under about 300 lines.
- No import-time side effects: no camera, window or thread started on import.
- Catch specific exceptions. Broad `except` only at thread boundaries, always logged.
- Tunable numbers live in `config.py`, not scattered literals.

## Windows rules
- Call `enable_dpi_awareness()` before `QApplication` and before any coordinate API.
- Pipeline coordinates are physical pixels. Convert to logical pixels only in UI code.
- Declare `argtypes` and `restype` for every Win32 function; use `ctypes.WinDLL(..., use_last_error=True)` and `ctypes.wintypes`.
- Handle `sys.stdout is None` (`pythonw.exe`).
- Use PyQt6 scoped enums: `Qt.WindowType.Tool`, `Qt.WidgetAttribute.WA_TranslucentBackground`.
- Qt widgets are touched only from the GUI thread; other threads use signals.

## Safety rules (never break)
1. No mouse movement or click unless the controller is ACTIVE with a valid profile and a working quit hotkey.
2. `--dry-run` never moves or clicks.
3. Button down and up are sent in the same `SendInput` call.
4. No clicks while calibrating, paused, face lost, blinking or manually overridden.
5. Any unhandled error leads to PAUSED, not to continued control.
6. Never request administrator rights or bypass UAC.
7. Never save or transmit camera frames, screenshots or landmarks.
8. Before running `desktop` or `camera` tests, or changing the Startup folder, tell the user.
9. Do not leave the app running when your turn ends.

## Forbidden
- `mp.solutions.*` (removed from MediaPipe).
- Installing `opencv-python` alongside `opencv-contrib-python`.
- `pyautogui`, `pynput`, `keyboard`, `mouse`, low-level hooks (`SetWindowsHookEx`).
- Registering `Esc` or any unmodified key with `RegisterHotKey`.
- `pickle` or `joblib.dump` for profiles.
- Blocking calls or `time.sleep` on the GUI thread.
- Mirroring the frame before inference.
- Unbounded frame queues.
- Hard-coded screen sizes, user names or absolute paths.
- Network access from `src/`.
- Stubs, `TODO` placeholders or mocked behaviour presented as complete.

## Commands
```powershell
.\.venv\Scripts\python.exe -m pytest -q                 # pure tests
.\.venv\Scripts\python.exe -m pytest -q -m desktop      # needs unlocked desktop
.\.venv\Scripts\python.exe -m pytest -q -m camera       # needs webcam
.\.venv\Scripts\python.exe -m gazeopen --dry-run
```
