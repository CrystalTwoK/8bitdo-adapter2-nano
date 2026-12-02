import struct
import time
from collections.abc import Callable

from ..firmware import profile as p
from ..firmware.builder import Identity
from . import protocol as proto

VID = 0x2DC8
BOOT_PID = 0x3208
USAGE_PAGE = 0x8C


class BootError(RuntimeError):
    pass


def _boot_entries() -> list[dict]:
    import hid

    return [
        d
        for d in hid.enumerate(VID, BOOT_PID)
        if d.get("usage_page") == USAGE_PAGE and d.get("usage") == 1
    ]


def present() -> bool:
    return bool(_boot_entries())


class Boot:
    def __init__(self, entry: dict):
        import hid

        self.serial = entry.get("serial_number") or ""
        if not self.serial:
            raise BootError("The receiver reports no serial number")

        self._dev = hid.device()
        try:
            self._dev.open_path(entry["path"])

            # Windows reports an empty product string for this device.
            name = self._dev.get_product_string() or ""
            if name not in ("", "BOOT"):
                raise BootError(f"The device calls itself {name!r}, not BOOT")
        except BaseException:
            self._dev.close()
            raise

    def close(self) -> None:
        self._dev.close()

    def _query(
        self,
        command: int,
        count: int,
        total: int,
        address: int = 0,
        data: bytes = b"",
        timeout: float = 2.0,
    ) -> bytes:
        report = proto.frame(command, count, total, address, data)
        if self._dev.write(report) != 65:
            raise BootError("Short HID write; the adapter may have gone to sleep")

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            raw = bytes(self._dev.read(64, 300))
            if not proto.is_reply(raw, command):
                continue

            if proto.status(raw):
                raise BootError(f"The bootloader rejected command {command:#04x}")

            return proto.reply_data(raw, command, count, total, address)

        raise TimeoutError(f"No reply to command {command:#04x}")

    def identity(self) -> Identity:
        product = self._query(proto.IDENTIFY, 2, 2)
        info = self._query(proto.INFO, 44, 44)

        if product != b"\x05\x31" or int.from_bytes(info[:2], "little") != 0x3105:
            raise BootError("This is not a USB Wireless Adapter 2 (product 0x3105)")

        uid = struct.unpack_from("<3I", info, 8)
        if not any(uid) or all(v == 0xFFFFFFFF for v in uid):
            raise BootError("The chip UID is blank")

        metadata = struct.unpack_from("<2I", info, 36)
        if metadata != (p.BASE + p.IDENTITY_OFFSET, p.BASE + p.VERSION_OFFSET):
            raise BootError("The bootloader uses an unknown metadata layout")

        return Identity(self.serial, uid)

    def read(self, address: int, count: int) -> bytes:
        return self._query(proto.READ, count, count, address)

    def erase(self, address: int, length: int) -> None:
        self._query(proto.ERASE, 0, length, address, timeout=8.0)

    def stream(self, address: int, data: bytes, total: int) -> None:
        self._query(proto.STREAM, len(data), total, address, data)

    def metadata(self, address: int, data: bytes) -> None:
        self._query(proto.METADATA, len(data), len(data), address, data)

    def exit(self) -> None:
        self._query(proto.EXIT, 0, 0, timeout=0.6)


def _try_open(entry: dict) -> tuple[Boot, Identity]:
    boot = Boot(entry)
    try:
        return boot, boot.identity()
    except BaseException:
        boot.close()
        raise


def wait_for_boot(
    timeout: float,
    on_retry: Callable[[Exception], None] | None = None,
    on_tick: Callable[[], None] | None = None,
) -> tuple[Boot, Identity]:
    """Opens the adapter the moment it appears in BOOT mode.

    Windows suspends an idle BOOT receiver within seconds and later writes fail, so the
    adapter is opened at once and kept busy instead of changing any power setting.
    """
    deadline = time.monotonic() + timeout
    waiting_for_unplug = False

    while time.monotonic() < deadline:
        entries = _boot_entries()

        if waiting_for_unplug:
            waiting_for_unplug = bool(entries)
        elif len(entries) == 1:
            try:
                return _try_open(entries[0])
            except (BootError, OSError, TimeoutError, proto.ProtocolError) as exc:
                if on_retry:
                    on_retry(exc)
                waiting_for_unplug = True

        if on_tick:
            on_tick()
        time.sleep(0.03)

    raise TimeoutError("No adapter appeared in BOOT mode")
