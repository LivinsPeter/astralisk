"""Application filesystem paths."""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = REPO_ROOT / "models" / "face_landmarker.task"


def data_dir() -> Path:
    base = Path(os.environ.get("GAZEOPEN_HOME") or Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "GazeOpen")
    base.mkdir(parents=True, exist_ok=True)
    return base


def config_path() -> Path:
    return data_dir() / "config.json"


def profiles_dir() -> Path:
    path = data_dir() / "profiles"
    path.mkdir(parents=True, exist_ok=True)
    return path


def logs_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path
