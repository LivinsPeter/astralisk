from __future__ import annotations

import importlib.util
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_mediapipe_tasks_imports() -> None:
    import mediapipe.tasks  # noqa: F401


def test_no_legacy_solutions_reference() -> None:
    files = list((ROOT / "src").rglob("*.py")) + list((ROOT / "scripts").rglob("*.py"))
    assert all("mp.solutions" not in path.read_text(encoding="utf-8") for path in files)


def test_only_opencv_contrib_distribution_installed() -> None:
    try:
        contrib = version("opencv-contrib-python")
    except PackageNotFoundError:
        contrib = None
    try:
        standard = version("opencv-python")
    except PackageNotFoundError:
        standard = None
    assert contrib is not None and standard is None
