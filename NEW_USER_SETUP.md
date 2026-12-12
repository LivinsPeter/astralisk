# Run GazeOpen on a new Windows PC

You need **Windows 11 x64**, a working webcam, and a primary monitor. Each person
calibrates using their own Windows account, screen, webcam position, and seating
position. Your gaze profile lives outside the Git checkout.

## 1. Install the prerequisites

- Install **64-bit Python 3.12** with the Windows Python launcher (`py`).
  Check in PowerShell with `py -3.12-64 --version`. Expect `Python 3.12.x`.
- Install **Git for Windows** to clone and pull updates.
- Open **Settings → Privacy & security → Camera**. Enable camera access and
  access for desktop apps. Check the webcam in Windows Camera, then close Camera.

## 2. Get the app and run setup once

From PowerShell in your usual projects folder:

```powershell
git clone https://github.com/LivinsPeter/astralisk.git
cd astralisk
.\setup.cmd
```

If you already cloned the repo, open PowerShell in that checkout and use
`git pull` followed by `.\setup.cmd`. Use a revision that contains this guide
and `setup.cmd`. Setup needs internet to install the pinned packages into
the project's own `.venv` and download the face and hand models. Wait for
**Ready**. You can rerun setup after an interruption or dependency update.
No administrator prompt, activation command, or voice download is required.

## 3. Start and calibrate

```powershell
.\.venv\Scripts\python.exe -m gazeopen
```

1. Choose **Start vision (gaze)**. On first use, accept **First gaze setup**.
2. Sit as you normally will when using the app. Keep your face visible, look
   at each dot, and follow the head-movement instruction. Press **Esc** to cancel.
3. After successful calibration, the app saves your profile and continues into
   the normal gaze startup countdown. **Ctrl+Shift+E** pauses or resumes,
   **Ctrl+Shift+Q** quits, and moving the physical mouse or touchpad takes over.
   To try calibration and tracking without moving or clicking the real mouse,
   add `--dry-run` to the launch command above.
4. On later launches, use the same command. A matching profile is reused from
   `%LOCALAPPDATA%\GazeOpen\profiles\default.json`. Changing the primary screen
   resolution, configured camera index or frame size, or the detected camera
   inventory triggers calibration again. Older profiles need a one-time refresh.
   If Windows cannot identify the cameras, the app calibrates each launch.

## If the camera or setup changes

- **Webcam moved, or a different person is using this account:** restart with
  `.\.venv\Scripts\python.exe -m gazeopen --recalibrate`. Physical position,
  seating changes and a same-resolution monitor replacement cannot be identified
  reliably from device IDs. Restart after connecting or disconnecting cameras.
- **Wrong webcam:** GazeOpen starts with OpenCV camera index 0. Close the app.
  In `%LOCALAPPDATA%\GazeOpen\config.json`, set `camera.index` to 1 to try
  the next device. If the file doesn't exist, create it containing
  `{"camera":{"index":1}}`. Preserve other settings if the file already exists.
  Restart and follow calibration. Windows camera indices can change after reconnecting devices.
- **No frames or too few samples:** close apps using the camera, check permissions,
  face a light source, and retry. More detail is available in
  `%LOCALAPPDATA%\GazeOpen\logs\gazeopen.log`.
- **Python or pip fails:** check the 3.12 x64 launcher command above and the first
  error printed by setup. Create a fresh checkout if you copied a virtual
  environment from another PC. Never copy a `.venv` or someone else's gaze profile.

For voice control, choose **Start voice pointer**. Enable microphone access for
desktop apps and use an English Windows desktop speech recognizer. Your saved face
profile supplies the blink check. Say **resume pointer**, **show grid**, and a
number from **one** to **nine** to aim. Say **double click** to open a folder.
See [Voice pointer](README.md#voice-pointer) for all commands. Hand pointer has
its own separate countdown.
