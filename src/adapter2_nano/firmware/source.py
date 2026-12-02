import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .. import SLUG
from . import profile as p
from .dat import FirmwareError, sha256

FILE_NAME = "adapter2-v1.10.dat"


@dataclass(frozen=True)
class Found:
    path: Path
    data: bytes


def find(folders: list[Path]) -> Found | None:
    """The first .dat in these folders whose SHA-256 is the official v1.10 one."""
    for folder in folders:
        if not folder.is_dir():
            continue

        for path in sorted(folder.glob("*.dat")):
            if path.stat().st_size != p.OFFICIAL_SIZE:
                continue

            data = path.read_bytes()
            if sha256(data) == p.OFFICIAL_SHA256:
                return Found(path, data)

    return None


def download(folder: Path, timeout: float = 30.0) -> Found:
    request = urllib.request.Request(p.OFFICIAL_URL, headers={"User-Agent": SLUG})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read(p.OFFICIAL_SIZE + 1)

    if sha256(data) != p.OFFICIAL_SHA256:
        raise FirmwareError("The downloaded file is not the official v1.10 firmware")

    folder.mkdir(parents=True, exist_ok=True)
    path = folder / FILE_NAME
    path.write_bytes(data)

    return Found(path, data)
