import struct

from ..firmware import cipher
from ..firmware import profile as p
from ..firmware.builder import Identity


class MemoryBoot:
    """A simulated BOOT bootloader, used by --self-check and the tests."""

    def __init__(self, identity: Identity, flash: bytes, fail_after_writes: int | None = None):
        self.identity_value = identity
        self.flash = bytearray(flash)
        self.commands: list[str] = []

        self._stream = bytearray()
        self._fail_after = fail_after_writes

    def identity(self) -> Identity:
        return self.identity_value

    def read(self, address: int, count: int) -> bytes:
        off = address - p.BASE
        return bytes(self.flash[off : off + count])

    def erase(self, address: int, length: int) -> None:
        if (address, length) != (p.BASE, p.ERASE_SIZE):
            raise ValueError("unexpected erase range")

        self.commands.append("erase")
        self.flash[:] = b"\xff" * length
        self._stream.clear()

    def stream(self, address: int, data: bytes, total: int) -> None:
        if address != p.BASE + len(self._stream):
            raise ValueError("out-of-order stream")

        if self._fail_after is not None and len(self._stream) >= self._fail_after:
            raise OSError("simulated unplug")

        self._stream += data
        if len(self._stream) < total:
            return

        # Like the real bootloader: decrypt, then store the image CRC in the header.
        self.flash[:total] = cipher.crypt(bytes(self._stream))
        used = struct.unpack_from("<I", self.flash, p.USED_OFFSET)[0]
        crc = struct.unpack_from("<I", self.flash, used)[0]
        struct.pack_into("<I", self.flash, p.CRC_OFFSET, crc)

    def metadata(self, address: int, data: bytes) -> None:
        off = address - p.BASE
        self.flash[off : off + len(data)] = data

    def exit(self) -> None:
        self.commands.append("exit")

    def close(self) -> None:
        pass
