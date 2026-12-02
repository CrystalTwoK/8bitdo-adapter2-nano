import os
import sys
from pathlib import Path

from .. import SLUG


def app_dir() -> Path:
    """The folder of the .exe, or the current folder when run from source."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent

    return Path.cwd()


def bundled_firmware_dir() -> Path | None:
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) / "firmware" if base else None


def firmware_dirs(extra: Path | None) -> list[Path]:
    candidates = (extra, app_dir() / "firmware", app_dir(), bundled_firmware_dir())
    return list(dict.fromkeys(d for d in candidates if d))


def data_dir() -> Path:
    """Next to the app when it can write there, otherwise under %LOCALAPPDATA%."""
    here = app_dir()

    try:
        probe = here / ".write-test"
        probe.write_bytes(b"")
        probe.unlink()
        return here
    except OSError:
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / SLUG
