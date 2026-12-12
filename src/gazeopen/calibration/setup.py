"""Identify the local camera setup without storing Windows device identifiers."""

from __future__ import annotations

import hashlib
import json
import platform

from PyQt6.QtMultimedia import QMediaDevices


def setup_key(computer: str, devices: list[bytes]) -> str | None:
    if not computer or not devices or not all(devices):
        return None
    payload = json.dumps([computer, [device.hex() for device in devices]])
    return hashlib.sha256(payload.encode()).hexdigest()


def current_setup() -> str | None:
    # OpenCV and Qt can enumerate in different orders. Fingerprint the entire
    # ordered inventory; the OpenCV index is validated separately in the profile.
    return setup_key(platform.node(), [bytes(d.id()) for d in QMediaDevices.videoInputs()])
