"""Run the production offline grammar on synthesized audio without opening devices."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from gazeopen.config import VoiceConfig
from gazeopen.voice_pointer import COMMANDS
from gazeopen.voice_runtime import recognizer_args


def main() -> int:
    script = (Path(__file__).resolve().parents[1] / "src/gazeopen/voice_listen.ps1").read_text(encoding="utf-8")
    # Exercise the same grammar and event loop with known audio in memory.
    marker = "$engine.SetInputToDefaultAudioDevice()"
    if script.count(marker) != 1:
        raise RuntimeError("Unable to select the verification audio input")
    script = script.replace(marker, """
    $wave = [IO.MemoryStream]::new()
    $synth = [System.Speech.Synthesis.SpeechSynthesizer]::new()
    $synth.SetOutputToWaveStream($wave)
    $prompts = [System.Speech.Synthesis.PromptBuilder]::new()
    foreach ($phrase in ($env:GAZEOPEN_VERIFY | ConvertFrom-Json)) {
        $prompts.AppendText($phrase)
        $prompts.AppendBreak([TimeSpan]::FromSeconds(1))
    }
    $synth.Speak($prompts)
    $synth.SetOutputToNull()
    $synth.Dispose()
    $wave.Position = 0
    $engine.SetInputToWaveStream($wave)
    """)
    phrases = list(COMMANDS)
    unrelated = ["don't click", "do not double click", "can you explain how to scroll down",
                 "what time is it", "I would like some coffee", "the meeting starts tomorrow"]
    commands = recognize(script, phrases)
    false_actions = recognize(script, unrelated)
    print(f"Accepted {len(commands)} of {len(phrases)} synthesized commands.")
    print(", ".join(commands))
    print(f"False actions from {len(unrelated)} unrelated or negated phrases: {len(false_actions)}")
    return int(commands != phrases or bool(false_actions))


def recognize(script: str, prompts: list[str]) -> list[str]:
    environment = {**os.environ, "GAZEOPEN_CONFIDENCE": str(VoiceConfig().pointer_confidence),
                   "GAZEOPEN_COMMANDS": json.dumps(COMMANDS), "GAZEOPEN_VERIFY": json.dumps(prompts)}
    result = subprocess.run(["powershell.exe", *recognizer_args(script)], capture_output=True,
                            text=True, timeout=150, env=environment)
    if result.returncode:
        raise RuntimeError(f"Windows speech verification failed: {result.stderr}")
    accepted = []
    started = False
    for line in result.stdout.splitlines():
        packet = json.loads(line)
        if packet["event"] == "start":
            started = True
        elif packet["event"] == "command":
            if started and packet["confidence"] >= VoiceConfig().pointer_confidence:
                accepted.append(packet["text"])
            started = False
        elif packet["event"] == "rejected":
            started = False
    return accepted


if __name__ == "__main__":
    raise SystemExit(main())
