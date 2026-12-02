import struct
from dataclasses import dataclass

from . import patch_blob
from . import profile as p


@dataclass(frozen=True)
class Site:
    address: int
    stock: bytes
    patched: bytes
    reason: str


def thumb_bl(site: int, target: int) -> bytes:
    off = (target & ~1) - (site + 4)
    s = (off >> 24) & 1
    j1 = 1 ^ (((off >> 23) & 1) ^ s)
    j2 = 1 ^ (((off >> 22) & 1) ^ s)

    first = 0xF000 | (s << 10) | ((off >> 12) & 0x3FF)
    second = 0xD000 | (j1 << 13) | (j2 << 11) | ((off >> 1) & 0x7FF)

    return struct.pack("<HH", first, second)


def bl_target(site: int, raw: bytes) -> int | None:
    h1, h2 = struct.unpack("<HH", raw)
    if (h1 & 0xF800) != 0xF000 or (h2 & 0xD000) != 0xD000:
        return None

    s = (h1 >> 10) & 1
    i1 = 1 ^ (((h2 >> 13) & 1) ^ s)
    i2 = 1 ^ (((h2 >> 11) & 1) ^ s)

    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if s:
        off -= 1 << 25

    return site + 4 + off


def points_into_code(site: int, raw: bytes) -> bool:
    """True for a Thumb pointer or a BL into the patch area, as any build of this tool writes."""
    if len(raw) != 4:
        return False

    value = struct.unpack("<I", raw)[0]
    if value & 1 and p.INJECTION <= value & ~1 < p.END:
        return True

    target = bl_target(site, raw)

    return target is not None and p.INJECTION <= target < p.END


def release_sites() -> list[Site]:
    sym = patch_blob.SYMBOLS

    return [
        Site(
            0x010320C0,
            bytes.fromhex("1f22"),
            bytes.fromhex("2622"),
            "enable notifications on CCCD 0x0026 (Nano) instead of 0x001F",
        ),
        Site(
            0x0104EFC4,
            bytes.fromhex("8c630000"),
            bytes.fromhex("8c6b0000"),
            "grow the zero-initialised RAM by 0x800 for the patch state",
        ),
        Site(
            0x01021290,
            bytes.fromhex("e54c0401"),
            struct.pack("<I", sym["hook_evt"] | 1),
            "route BTstack events through hook_evt",
        ),
        Site(
            0x01021280,
            bytes.fromhex("c5d70301"),
            struct.pack("<I", sym["hook_ntf"] | 1),
            "route GATT notifications through hook_ntf",
        ),
        Site(
            0x010211F4,
            bytes.fromhex("1e20"),
            bytes.fromhex("0020"),
            "register the notification listener for any handle; hook_ntf filters",
        ),
        Site(
            0x0104699E,
            bytes.fromhex("1e200ce0"),
            thumb_bl(0x0104699E, sym["xbox_handles"]),
            "register report handles 0x001E and 0x0025",
        ),
        Site(
            0x010335C0,
            bytes.fromhex("00221146"),
            thumb_bl(0x010335C0, sym["fix_pair"]),
            "pairing: use the advertised address type",
        ),
        Site(
            0x01033648,
            bytes.fromhex("01220021"),
            thumb_bl(0x01033648, sym["fix_sp"]),
            "connect: use the advertised address type",
        ),
        Site(
            0x01032490,
            bytes.fromhex("01220021"),
            thumb_bl(0x01032490, sym["fix_stored"]),
            "reconnect to the stored device: use its address type",
        ),
        Site(
            0x01031BF8,
            bytes.fromhex("01220021"),
            thumb_bl(0x01031BF8, sym["fix_r5"]),
            "connect: use the advertised address type",
        ),
    ]


# The development builds changed these too. The release leaves them stock, but an adapter
# still running a development build must be accepted so it can be updated or restored.
DEVELOPMENT_SITES = [
    Site(0x01032124, bytes.fromhex("79b70201"), b"", "diagnostic GATT callback hook"),
    Site(0x01027604, bytes.fromhex("fbf758f8"), b"", "diagnostic event log reader"),
    Site(0x01032A5C, bytes.fromhex("00f0f8fe"), b"", "diagnostic type logger"),
]
