import hashlib
import json
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from ..firmware import builder
from ..firmware import profile as p
from ..firmware.builder import Identity, Package
from ..firmware.dat import FirmwareError

READ_CHUNK = 32
WRITE_CHUNK = 46

# (stage, done, total). A stage without measurable progress reports (0, 0) when it starts
# and (1, 1) when it ends.
Progress = Callable[[str, int, int], None]


class Receiver(Protocol):
    def read(self, address: int, count: int) -> bytes: ...

    def erase(self, address: int, length: int) -> None: ...

    def stream(self, address: int, data: bytes, total: int) -> None: ...

    def metadata(self, address: int, data: bytes) -> None: ...

    def exit(self) -> None: ...


class InstallError(RuntimeError):
    def __init__(self, message: str, erased: bool):
        super().__init__(message)
        self.erased = erased


@dataclass
class Result:
    kind: str
    folder: Path
    recovered_from: Path | None
    exit_acknowledged: bool
    log: dict = field(default_factory=dict)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_flash(boot: Receiver, length: int, stage: str, progress: Progress | None) -> bytes:
    out = bytearray()

    for off in range(0, length, READ_CHUNK):
        out += boot.read(p.BASE + off, min(READ_CHUNK, length - off))

        if progress and (off % 2048 == 0 or len(out) == length):
            progress(stage, len(out), length)

    if len(out) != length:
        raise InstallError("Incomplete read", erased=False)

    return bytes(out)


def save_backup(root: Path, identity: Identity, data: bytes) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder = root / identity.serial / stamp
    folder.mkdir(parents=True, exist_ok=False)

    (folder / "application.bin").write_bytes(data)
    _write_json(
        folder / "backup.json",
        {
            "serial": identity.serial,
            "uid_words": list(identity.uid_words),
            "base": p.BASE,
            "bytes": len(data),
            "sha256": _sha256(data),
            "created_utc": _now(),
        },
    )

    return folder


def _load_backup(folder: Path, identity: Identity) -> bytes | None:
    try:
        meta = json.loads((folder / "backup.json").read_text(encoding="utf-8"))
        data = (folder / "application.bin").read_bytes()
    except (OSError, ValueError):
        return None

    same_receiver = (
        meta.get("serial") == identity.serial
        and tuple(meta.get("uid_words", ())) == identity.uid_words
    )
    intact = len(data) == p.ERASE_SIZE and _sha256(data) == meta.get("sha256")

    return data if same_receiver and intact else None


def interrupted_backup(root: Path, identity: Identity) -> tuple[Path, bytes] | None:
    """The backup of the newest run on this adapter, if that run erased and never verified."""
    journals = sorted((root / identity.serial).glob("*/install.json"), reverse=True)

    for journal in journals:
        try:
            log = json.loads(journal.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue

        if not log.get("erase_started"):
            continue
        if log.get("readback_verified"):
            return None

        # A recovery run records the older backup it built from; follow it.
        folder = Path(log.get("baseline") or journal.parent)
        data = _load_backup(folder, identity)

        return (folder, data) if data else None

    return None


def _build(
    official_dat: bytes,
    backup: bytes,
    identity: Identity,
    kind: str,
    backups: Path,
) -> tuple[Package, Path | None]:
    try:
        return builder.build(official_dat, backup, identity, kind), None
    except FirmwareError:
        saved = interrupted_backup(backups, identity)
        if saved is None:
            raise

    folder, data = saved
    return builder.build(official_dat, data, identity, kind), folder


def _report(progress: Progress | None, stage: str, work: Callable):
    if progress:
        progress(stage, 0, 0)

    result = work()

    if progress:
        progress(stage, 1, 1)

    return result


def _write(boot: Receiver, package: Package, progress: Progress | None) -> None:
    payload = package.dat[28:]
    total = len(payload)

    for off in range(0, total, WRITE_CHUNK):
        boot.stream(p.BASE + off, payload[off : off + WRITE_CHUNK], total)

        if progress and (off % (WRITE_CHUNK * 32) == 0 or off + WRITE_CHUNK >= total):
            progress("write", min(off + WRITE_CHUNK, total), total)

    boot.metadata(p.BASE + p.IDENTITY_OFFSET, package.encoded_identity)
    boot.metadata(p.BASE + p.VERSION_OFFSET, struct.pack("<I", p.VERSION))


def _flash(
    boot: Receiver,
    package: Package,
    log: dict,
    journal: Path,
    progress: Progress | None,
) -> bool:
    log["erase_started"] = True
    _write_json(journal, log)

    _report(progress, "erase", lambda: boot.erase(p.BASE, p.ERASE_SIZE))
    _write(boot, package, progress)

    readback = read_flash(boot, package.used, "verify", progress)
    if readback != package.expected_flash():
        raise InstallError("The written firmware does not read back correctly", erased=True)

    log["readback_verified"] = True
    _write_json(journal, log)

    # The adapter may reboot before acknowledging; the verified readback is what counts.
    try:
        _report(progress, "restart", boot.exit)
        return True
    except (OSError, TimeoutError, RuntimeError):
        return False


def run(
    boot: Receiver,
    identity: Identity,
    official_dat: bytes,
    kind: str,
    backups: Path,
    progress: Progress | None = None,
) -> Result:
    """Backs up, builds, erases, writes and verifies; nothing is erased before the backup."""
    first = read_flash(boot, p.ERASE_SIZE, "backup1", progress)
    second = read_flash(boot, p.ERASE_SIZE, "backup2", progress)
    if first != second:
        raise InstallError("Two reads of the adapter differ; nothing was erased", erased=False)

    folder = save_backup(backups, identity, first)
    package, recovered_from = _report(
        progress,
        "build",
        lambda: _build(official_dat, first, identity, kind, backups),
    )
    (folder / f"{kind}.dat").write_bytes(package.dat)

    journal = folder / "install.json"
    log = {
        "kind": kind,
        "serial": identity.serial,
        "started_utc": _now(),
        "package_sha256": _sha256(package.dat),
        "used": package.used,
        "baseline": str(recovered_from or folder),
        "erase_started": False,
        "readback_verified": False,
    }
    _write_json(journal, log)

    try:
        acknowledged = _flash(boot, package, log, journal, progress)
    except InstallError:
        raise
    except Exception as exc:
        raise InstallError(str(exc), erased=log["erase_started"]) from exc
    finally:
        log["finished_utc"] = _now()
        _write_json(journal, log)

    return Result(kind, folder, recovered_from, acknowledged, log)
