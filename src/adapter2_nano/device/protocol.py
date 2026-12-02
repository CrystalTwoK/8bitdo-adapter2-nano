# Framing for the Adapter 2 BOOT bootloader (2dc8:3208), after packets.py in
# zxgzzxg-tech/8bitdo-adapter2-joycon2 (MIT).

import struct

MAX_CHUNK = 46

IDENTIFY = 0x08
INFO = 0xC0
READ = 0x05
ERASE = 0x04
STREAM = 0x03
METADATA = 0x02
EXIT = 0x07
WRITES = (METADATA, STREAM, ERASE)


class ProtocolError(RuntimeError):
    pass


def frame(command: int, count: int, total: int, address: int = 0, data: bytes = b"") -> bytes:
    """One 65-byte output report: report ID 0, then the 64-byte request."""
    if not 0 <= count <= MAX_CHUNK or (data and len(data) != count):
        raise ValueError("Invalid packet length")

    body = struct.pack("<BHHIII", 5, command, 0, count, total, address) + data

    return b"\0" + body.ljust(64, b"\0")


def is_reply(raw: bytes, command: int) -> bool:
    return len(raw) == 64 and raw[:2] == b"\0\x05" and int.from_bytes(raw[4:6], "little") == command


def status(raw: bytes) -> int:
    return int.from_bytes(raw[2:4], "little")


def reply_data(raw: bytes, command: int, count: int, total: int, address: int) -> bytes:
    """The reply payload, once the reply is confirmed to echo the request."""
    got_count, got_total, got_address = struct.unpack_from("<III", raw, 6)

    if command in WRITES:
        if got_count > MAX_CHUNK:
            raise ProtocolError("Write reply count is out of range")
        return raw[18 : 18 + got_count]

    # The info query answers 44 or 46 bytes, with total equal to what it sent.
    accepted = (44, 46) if command == INFO and count == 44 else (count,)
    expected_total = got_count if command == INFO and total == 44 else total

    echoed = got_count in accepted and got_total == expected_total and got_address == address
    if not echoed:
        raise ProtocolError(f"Reply to command {command:#04x} does not match the request")

    return raw[18 : 18 + got_count]
