import hashlib
import struct
import zlib
from dataclasses import dataclass

from . import cipher
from . import profile as p


class FirmwareError(ValueError):
    pass


@dataclass(frozen=True)
class Image:
    header: tuple[int, ...]
    plain: bytes
    used: int
    crc: int


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def decode(data: bytes) -> Image:
    if len(data) < 28:
        raise FirmwareError("The .dat file is too short")

    header = struct.unpack_from("<7I", data)
    if header[1] != p.BASE or header[3] != 0x3105 or header[2] != len(data) - 28:
        raise FirmwareError("The .dat file is not for the USB Wireless Adapter 2")

    plain = cipher.crypt(data[28:])
    if plain[:12] != p.APP_HEADER:
        raise FirmwareError("The decrypted image has an unknown header")

    used = struct.unpack_from("<I", plain, p.USED_OFFSET)[0]
    if not 64 < used <= len(plain) - 4:
        raise FirmwareError("The image length field is invalid")

    crc = zlib.crc32(plain[64:used])
    stored_crc = struct.unpack_from("<I", plain, used)[0]
    padding_ok = all(b == 0xFF for b in plain[used + 4 :])
    if stored_crc != crc or not padding_ok:
        raise FirmwareError("The image CRC or padding is invalid")

    return Image(header, plain, used, crc)


def decode_official(data: bytes) -> Image:
    if sha256(data) != p.OFFICIAL_SHA256:
        raise FirmwareError("This is not the official v1.10 firmware (SHA-256 mismatch)")

    image = decode(data)
    if image.header != p.DAT_HEADER or image.used != p.ORIGINAL_USED:
        raise FirmwareError("The official firmware layout is not the expected one")

    return image


def encode(header: tuple[int, ...], program: bytes) -> tuple[bytes, Image]:
    """Seals header + code (no CRC yet) into a .dat, then checks that it decodes back."""
    image = bytearray(program)
    used = len(image)
    if p.BASE + used + 4 > p.END:
        raise FirmwareError("The image does not fit the application area")

    image[p.IDENTITY_OFFSET : p.IDENTITY_OFFSET + 12] = b"\xff" * 12
    struct.pack_into("<I", image, p.USED_OFFSET, used)

    crc = zlib.crc32(image[64:])
    image += struct.pack("<I", crc)
    image += b"\xff" * (-len(image) % 512)

    fields = list(header)
    fields[2] = len(image)
    sealed = struct.pack("<7I", *fields) + cipher.crypt(bytes(image), encrypt=True)

    parsed = decode(sealed)
    if parsed.plain != image or (parsed.used, parsed.crc) != (used, crc):
        raise FirmwareError("The package did not survive a decrypt and CRC check")

    if (len(image) + 0x7FFF) & ~0x7FFF != p.ERASE_SIZE:
        raise FirmwareError("The package would not fill the expected erase range")

    return sealed, parsed


def encoded_identity(uid_words: list[int], official_plain: bytes) -> bytes:
    """The 12 bytes the bootloader stores at 0x20, derived from the chip UID."""
    if len(uid_words) != 3 or any(not 0 <= v <= 0xFFFFFFFF for v in uid_words):
        raise FirmwareError("Expected three 32-bit UID words")

    table = struct.unpack_from("<16I", official_plain, p.UID_TABLE_OFFSET)

    return struct.pack("<3I", *(v ^ table[v & 15] for v in uid_words))
