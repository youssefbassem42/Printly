"""System default-printer integration behind the adapter boundary."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

_PRINT_COMMAND_TIMEOUT_SECONDS = 60


class PrinterUnavailable(RuntimeError):
    """Raised when the system cannot hand a PDF to a default printer."""


def _is_windows() -> bool:
    return os.name == "nt"


def _windows_print(path: Path) -> None:
    startfile = getattr(os, "startfile", None)
    if startfile is None:
        raise PrinterUnavailable("Windows shell print handler is unavailable")
    try:
        startfile(str(path), "print")
    except OSError as exc:
        raise PrinterUnavailable("system print handler rejected the file") from exc


def printing_available() -> bool:
    if _is_windows():
        return True
    return shutil.which("lp") is not None


def send_to_default_printer(file_path: str | Path) -> None:
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"print file not found: {path}")
    if _is_windows():
        _windows_print(path)
        return
    lp_command = shutil.which("lp")
    if lp_command is None:
        raise PrinterUnavailable("no system print command is installed")
    try:
        subprocess.run(
            [lp_command, str(path)],
            check=True,
            capture_output=True,
            timeout=_PRINT_COMMAND_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PrinterUnavailable("system print handler failed") from exc
