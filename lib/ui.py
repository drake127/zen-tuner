"""
Terminal utilities for Zen Tuner: session log file, ANSI colour constants, and helper functions.
"""

import datetime
from enum import StrEnum
import os
import re
import threading
from typing import Self

# ANSI Color codes
BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
MAGENTA = "\033[35m"
CYAN = "\033[36m"
WHITE = "\033[37m"
RESET = "\033[0m"

ANSI_ESCAPE_RE = re.compile(r"\x1B(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1B]*(?:\x07|\x1B\\))")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class Tone(StrEnum):
    """Semantic colour of a log line or table cell; each presenter maps it to its own palette."""
    DEFAULT = "default"
    PASS = "pass"
    FAIL = "fail"
    WARN = "warn"
    ACTIVE = "active"
    HEADER = "header"
    DISABLED = "disabled"
    SILVER = "silver"


ANSI_TONES: dict[Tone, str] = {
    Tone.DEFAULT: "",
    Tone.PASS: GREEN,
    Tone.FAIL: RED,
    Tone.WARN: YELLOW,
    Tone.ACTIVE: CYAN,
    Tone.HEADER: MAGENTA,
    Tone.DISABLED: DIM,
    Tone.SILVER: WHITE,
}


def style_ansi(text: str, tone: Tone | None, bold: bool = False) -> str:
    """Applies ANSI colour/bold styling for a semantic Tone."""
    color = ANSI_TONES.get(tone, "") if tone is not None else ""
    prefix = (BOLD if bold else "") + color
    return f"{prefix}{text}{RESET}" if prefix else text


def strip_ansi(text: str) -> str:
    """Removes ANSI CSI/OSC escape sequences and non-printable control characters, expanding tabs."""
    return CONTROL_CHARS_RE.sub("", ANSI_ESCAPE_RE.sub("", text).replace("\t", "    "))


def get_iso_timestamp() -> str:
    """Returns the current local date and time formatted in ISO 8601 (%Y-%m-%dT%H:%M:%S)."""
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


class Logger:
    """Persists an uncolored plain-text copy of session messages to a log file."""

    def __init__(self, log_path: str):
        self.log_path = log_path
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
        self.file = open(log_path, "a", encoding="utf-8")  # noqa: SIM115
        self._lock = threading.Lock()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def write(self, text: str) -> None:
        with self._lock:
            if not self.file.closed:
                self.file.write(strip_ansi(text) + "\n")
                self.file.flush()

    def close(self) -> None:
        with self._lock:
            if not self.file.closed:
                self.file.close()
