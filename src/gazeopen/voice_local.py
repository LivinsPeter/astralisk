"""Offline dialogue worker. JSON lines over private pipes, with no network tools."""

from __future__ import annotations

import json
import os
import re
import sys
from collections import deque
from contextlib import closing

from gazeopen.paths import MODEL_PATH
from gazeopen.config import VoiceConfig

VOICE_MODEL = MODEL_PATH.with_name("qwen2.5-1.5b-instruct-q4_k_m.gguf")
SYSTEM = (
    "You are GazeOpen's friendly offline voice assistant. Answer in conversational English, "
    "in one to three short sentences. Use the recent conversation to answer follow-ups. "
    "You cannot see the screen or perform actions yourself. Never claim to have done so. "
    "The user's thumb aims the pointer. Index pinch single-clicks, middle pinch double-clicks, "
    "To open a desktop folder, aim at it with the thumb and say 'open this', or touch the "
    "middle fingertip to the thumb once. A single index pinch selects the folder. "
    "open palm toggles pause, thumb and pinky held for 1.5 seconds quits. "
    "Spoken commands include click here, open this, right-click here, scroll up or down, pause pointer and resume pointer. "
    "Moving the physical mouse or touchpad takes priority."
)


def send(**message: object) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=True) + "\n")
    sys.stdout.flush()


def main() -> int:
    from llama_cpp import Llama

    config = VoiceConfig()
    with closing(Llama(model_path=str(VOICE_MODEL), n_ctx=config.context_tokens,
                       n_threads=min(config.cpu_threads, os.cpu_count() or 1),
                       n_gpu_layers=0, verbose=False)) as model:
        history: deque[dict[str, str]] = deque(maxlen=config.history_messages)
        send(ready=True)
        for line in sys.stdin:
            question = json.loads(line)["text"][:config.message_chars]
            user = {"role": "user", "content": question}
            stream = model.create_chat_completion(
                messages=[{"role": "system", "content": SYSTEM}, *history, user],
                max_tokens=config.reply_tokens, temperature=config.temperature, stream=True,
            )
            reply = pending = ""
            for packet in stream:
                chunk = packet["choices"][0]["delta"].get("content") or ""
                reply += chunk
                pending += chunk
                parts = re.split(r"(?<=[.!?])\s+", pending)
                pending = parts.pop()
                for sentence in parts:
                    if sentence.strip():
                        send(sentence=sentence.strip())
            if pending.strip():
                send(sentence=pending.strip())
            history.extend((user, {"role": "assistant", "content": reply[:config.message_chars]}))
            send(done=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
