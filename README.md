# GazeOpen

**New computer?** Follow [New user setup](NEW_USER_SETUP.md) to install the local environment and calibrate gaze on your own webcam.

Hands-free navigation of Windows 11 with a laptop webcam. Look at a folder, file, application or button and hold your gaze; GazeOpen moves the real mouse cursor there and clicks.

## Vision

- Runs quietly in the background and can start at Windows login.
- Works on the Desktop, File Explorer, Taskbar and Start menu.
- Needs only a built-in RGB webcam. All video is processed on the laptop.
- Always gives you a way to stop it: hotkeys, tray icon, physical mouse, and a gaze-operated pause zone.

## What to expect from a webcam

A plain webcam is far less precise than a dedicated infrared eye tracker. Expect the gaze estimate to be off by roughly 100 to 200 pixels in many conditions, which is larger than a desktop icon. GazeOpen is designed around this:

1. **Calibration reports your actual error** in pixels.
2. **Zoom assist** turns on automatically when that error is high: the first dwell magnifies the area, the second dwell picks the target inside the magnified view.
3. **Larger icons help.** On the Desktop, hold `Ctrl` and scroll to enlarge icons; display scaling of 150% also helps.

When zoom assist is enabled, GazeOpen opens the lens when Windows UI Automation finds an enabled clickable control within 160 px of the dwell point. If no supported control is found, it performs the normal dwell click. If the ring starts on a neighboring icon, look at the intended icon **inside the magnified image**. A shift larger than the dwell radius moves the ring there and restarts its progress. Smaller movements use your fine-control sensitivity while the ring fills.

Do not rely on GazeOpen as your only way to operate the computer until you have measured its accuracy on your own setup.

## Architecture

```
 +----------+   BGR frame   +-----------------+  478 landmarks  +------------------+
 |  Webcam  |-------------->| MediaPipe Face  |---------------->| Feature          |
 | (OpenCV) |               | Landmarker      |  + head matrix  | extraction       |
 +----------+               +-----------------+                 +--------+---------+
                                                                         | 9 features
             capture + inference thread                                  v
 ===============================================================  Qt queued signal  ===
             GUI thread                                                  |
                                                                         v
 +------------------+   +------------------+   +------------------+   +--------------+
 | Dwell detector + |<--| One Euro filter  |<--| Ridge mapping    |<--| Controller   |
 | zoom assist      |   | (screen pixels)  |   | model (profile)  |   | state machine|
 +--------+---------+   +--------+---------+   +------------------+   +------+-------+
          |                      |                                           ^
          v                      v                                           |
 +------------------+   +------------------+   +------------------+          |
 | SendInput click  |   | SetCursorPos     |   | PyQt6 overlay    |   +------+-------+
 | (user32.dll)     |   | (user32.dll)     |   | ring, lens, tray |   | Hotkey thread|
 +------------------+   +------------------+   +------------------+   +--------------+
```

Details are in [ARCHITECTURE.md](ARCHITECTURE.md).

## Prerequisites

| Item | Requirement |
|---|---|
| OS | Windows 11, 64-bit (x64) |
| Python | 3.12, 64-bit, from python.org, with the `py` launcher |
| Git | Any recent version |
| Camera | Built-in or USB RGB webcam, 720p preferred |
| Display | Primary monitor only in version 1 |
| Network | Needed once, for packages and the face model |
| Disk | About 1 GB for the virtual environment |

### Windows settings

1. **Settings > Privacy & security > Camera**: turn on *Camera access* and *Let desktop apps access your camera*.
2. Close other apps that hold the camera (Teams, Zoom, Camera).
3. Administrator rights are **not** needed. Windows blocks a normal app from clicking inside administrator windows, UAC prompts and the lock screen; use the physical mouse or keyboard there.
4. Antivirus tools may ask about an app that moves the mouse. Allow it only for your own build.

### Your posture and lighting

Face a light source rather than sitting with a window behind you, keep the camera near eye level, sit about 50 to 70 cm away, and avoid glare on glasses.

## Building it with OpenAI Codex

This repository starts as specification only. Codex writes the code.

1. Commit `README.md`, `ARCHITECTURE.md`, `IMPLEMENTATION_PLAN.md` and `AGENTS.md` to the repository root.
2. Clone it on your Windows 11 laptop and open Codex in that folder.
3. Give Codex this prompt:

   > Read AGENTS.md, ARCHITECTURE.md and IMPLEMENTATION_PLAN.md. Execute the next incomplete phase only, run its automated checks, update PROGRESS.md, then stop and tell me which human checks to run.

4. Approve network access when Codex needs `pip install` or the model download.
5. Run the human checks yourself. Codex cannot see your eyes or judge what is on your screen.
6. If they pass, reply: `Phase N human checks passed. Continue.` If they fail, paste what you saw and the log file.
7. Commit after each passed phase.

## Quickstart (after all five phases)

PowerShell, from the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe scripts\download_model.py
.\.venv\Scripts\python.exe scripts\download_model.py --model hand
.\.venv\Scripts\python.exe scripts\verify_camera.py

# Safe first run: shows the overlay, never moves or clicks the mouse
.\.venv\Scripts\python.exe -m gazeopen --dry-run

# Real run
.\.venv\Scripts\python.exe -m gazeopen

# Optional: start at login
.\install_startup.bat
```

## Controls

Run `.\.venv\Scripts\python.exe -m gazeopen` and select **Start vision (gaze)**,
**Start hand pointer**, or **Offline voice + hand pointer**. The picker opens before
the webcam starts. Closing it exits. Gaze uses your current settings and calibration profile.

### Offline voice and hand

On a fresh checkout, install the optional CPU runtime and download the local
1.12 GB Qwen2.5 1.5B Instruct model once:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt
.\.venv\Scripts\python.exe scripts\download_model.py --model voice
```

Choose **Offline voice + hand pointer**. Complete the thumb countdown and wait
for **Listening • offline**. Ask “How do I double-click with my hand?” and then
“What about with my voice?” The local model uses recent turns as context. Windows
recognizes speech through the default microphone and speaks the reply through the
default output device. Install an English Windows desktop speech recognizer and
voice, and enable microphone access for desktop apps. The microphone listens
between replies. **Stop spoken reply** lets you take the next turn early.

For desktop actions, aim with your thumb and say **click here**, **open this**,
**right-click here**, **scroll up**, or **scroll down**. The cursor holds the
speech-start position during recognition. Moving the physical mouse or losing
tracking cancels the target. **Pause pointer** and **resume pointer** control the
hand session. Questions go to the local model; only recognized command phrases can
request input. Voice actions respect dry-run. Audio, transcripts, and conversation
history are processed locally, and dialogue history lasts only for this session.

To verify the local speech and model setup without using the webcam or microphone,
run `.\.venv\Scripts\python.exe scripts\verify_voice.py`. It feeds two synthesized
questions to the recognizer, mutes reply playback, and prints the conversation.

### Hand pointer

For hand control, keep your face visible, separate your thumb and index finger, and
hold your thumb still for the three-second countdown. The white dot tracks your
thumb tip and the outlined box maps to the primary screen. After the countdown, your
starting position maps to screen center. Move your thumb right to move the cursor
right. Touch your index fingertip to your thumb for a single click. For a double-click,
keep your index finger clear and touch your middle fingertip to your thumb.
Separate both fingertips from your thumb before the next click. Lowering your hand suspends input and preserves the box.
Use **Recenter** or `Ctrl+Shift+C` to set a new center. Move your mouse or touchpad
to take over, use `Ctrl+Shift+E` to pause, or `Ctrl+Shift+Q` to quit.
In `--dry-run`, the guide works and pinches are logged without sending mouse input.

Extend all five fingers on the tracked hand to pause. Relax your hand in view
for a moment, then open it again to resume. Relax it again before aiming.
You can also use **Pause / resume** or `Ctrl+Shift+E`. Thumb movement maps linearly
across the calibrated box, with each box corner corresponding to a screen corner.

To quit hands-free, extend only your thumb and pinky and curl the other three
fingers. Keep holding for 1.5 seconds to confirm, or release early to cancel.
The gesture also works while hand control is paused.

For a steadier pointer while holding your gaze on an icon, start with
`.\.venv\Scripts\python.exe -m gazeopen --sensitivity low`.
Low smooths small gaze movements more and reduces movement inside the zoom lens.
High responds faster. Normal (the default) uses your current settings.
Each choice applies only to that run and keeps the full desktop reachable.

| Control | Action |
|---|---|
| `Ctrl+Shift+E` | Pause or resume |
| `Ctrl+Shift+C` | Recalibrate |
| `Ctrl+Shift+Q` | Quit |
| `Esc` | Cancels calibration or the zoom lens. Quits only if `esc_quits_globally` is enabled |
| Look above the top-centre edge for 2 s | Pause or resume without hands |
| Move the physical mouse | Gaze control yields for 2 s |
| Tray icon | Status, click mode, zoom assist, recalibrate, quit |

While GazeOpen runs, its hotkeys override the same shortcuts in other apps (for example copy in some terminals uses `Ctrl+Shift+C`). Change them in the config file if that gets in the way.

`Esc` does not quit globally by default because you press it constantly to close dialogs and menus.

## Files on your machine

| Path | Content |
|---|---|
| `%LOCALAPPDATA%\GazeOpen\config.json` | Settings |
| `%LOCALAPPDATA%\GazeOpen\profiles\default.json` | Calibration profile |
| `%LOCALAPPDATA%\GazeOpen\logs\gazeopen.log` | Rotating log |

## Privacy

GazeOpen never saves or uploads camera frames. Note that Google's MediaPipe package states that its Tasks APIs send performance and usage metrics to Google, while input data is processed on the device. Review the [MediaPipe privacy notice](https://pypi.org/project/mediapipe/) before use; if this matters to you, block the app's outbound network access in Windows Firewall after setup.

## Troubleshooting

| Symptom | Try |
|---|---|
| Camera will not open | Check the privacy setting, close other camera apps, set `camera.index` to 1 |
| Cursor drifts after a while | You moved; press `Ctrl+Shift+C` |
| Cursor shakes | Lower `filter.min_cutoff` (for example 0.6) |
| Cursor lags behind | Raise `filter.beta` (for example 0.02) |
| Ring never fills | Raise `dwell.radius_px` or improve lighting |
| Accidental clicks | Raise `dwell.dwell_ms` |
| Nothing happens in one app | It is probably running as administrator |

## Licensing note

PyQt6 is licensed under GPL v3 or a commercial licence. Decide this before distributing GazeOpen to others.
