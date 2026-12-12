"""Exercise two offline speech turns with synthetic input and muted playback."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from gazeopen.platform_win.dpi import enable_dpi_awareness
from gazeopen.voice_panel import VoicePanel


def main() -> int:
    enable_dpi_awareness()
    qt = QApplication(["verify_voice", "-platform", "offscreen"])
    panel = VoicePanel()
    panel.speaker.setVolume(0.)
    sample_script = Path(__file__).resolve().parents[1] / "src/gazeopen/offline_listen.ps1"
    original = sample_script.read_text(encoding="utf-8")
    marker = "$engine.SetInputToDefaultAudioDevice()"
    assert original.count(marker) == 1
    prompts = iter(("How do I open a folder", "Can you say that again"))
    turns: list[str] = []
    listen = panel.listen

    def synthetic_turn() -> None:
        if panel.phase != "next" or panel.ear.state() != panel.ear.ProcessState.NotRunning:
            return
        if panel.reply_done:
            turns.append(panel.caption.text())
        phrase = next(prompts, None)
        if phrase is None:
            qt.exit(0 if len(turns) == 2 else 1)
            return
        audio = f"""
        $wave = [System.IO.MemoryStream]::new()
        $synth = [System.Speech.Synthesis.SpeechSynthesizer]::new()
        $synth.SetOutputToWaveStream($wave)
        $synth.Speak('{phrase}')
        $synth.SetOutputToNull()
        $synth.Dispose()
        $wave.Position = 0
        $engine.SetInputToWaveStream($wave)
        """
        with patch.object(Path, "read_text", return_value=original.replace(marker, audio)):
            listen()

    def fail(detail: str) -> None:
        print(f"{detail} (stage: {panel.phase}, speech: {panel.speaker.state().name})", file=sys.stderr)
        qt.exit(1)

    panel.failed.connect(fail)
    with patch.object(panel, "listen", synthetic_turn):
        QTimer.singleShot(0, panel.start)
        QTimer.singleShot(120_000, lambda: fail("Voice verification timed out"))
        try:
            code = qt.exec()
        finally:
            panel.shutdown()
    for turn in turns:
        print(turn)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
