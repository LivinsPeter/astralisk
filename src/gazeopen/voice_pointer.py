"""Physical-pixel targets and the vocabulary for offline voice pointing."""

from __future__ import annotations

from dataclasses import dataclass

NUMBERS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
DIRECTIONS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}
ACTIONS = ("click", "double click", "right click", "scroll up", "scroll down")
COMMANDS = (
    "show grid", "cancel grid", "pause pointer", "resume pointer", "quit pointer",
    *NUMBERS, *(f"nudge {direction}" for direction in DIRECTIONS), *ACTIONS,
)


@dataclass(frozen=True)
class Region:
    """Half-open rectangle on the primary screen."""

    x: int
    y: int
    width: int
    height: int

    def cell(self, index: int) -> Region:
        row, col = divmod(index, 3)
        left, right = col * self.width // 3, (col + 1) * self.width // 3
        top, bottom = row * self.height // 3, (row + 1) * self.height // 3
        return Region(self.x + left, self.y + top, right - left, bottom - top)

    def center(self) -> tuple[int, int]:
        return self.x + self.width // 2, self.y + self.height // 2


class VoiceTarget:
    def __init__(self, size: tuple[int, int]) -> None:
        if min(size) <= 0:
            raise ValueError("Primary screen dimensions must be positive")
        self.screen = Region(0, 0, *size)
        self.grid: Region | None = None
        self.point: tuple[int, int] | None = None

    def clear(self) -> None:
        self.grid = None
        self.point = None

    def aim(self, command: str) -> bool:
        """Return True only when an explicit command selects a new cursor position."""
        if command == "show grid":
            self.clear()
            self.grid = self.screen
        elif command == "cancel grid":
            self.clear()
        elif command in NUMBERS and self.grid is not None:
            chosen = self.grid.cell(NUMBERS.index(command))
            if min(chosen.width, chosen.height) > 0:
                self.point = chosen.center()
                self.grid = chosen if min(chosen.width, chosen.height) >= 3 else None
                return True
        elif self.point is not None and command.startswith("nudge "):
            delta = DIRECTIONS.get(command.removeprefix("nudge "))
            if delta is not None:
                x, y = self.point
                self.point = (min(max(x + delta[0], 0), self.screen.width - 1),
                              min(max(y + delta[1], 0), self.screen.height - 1))
                self.grid = None
                return True
        return False
