import struct
from dataclasses import dataclass

from . import dat, patch_blob, sites
from . import profile as p
from .dat import FirmwareError


@dataclass(frozen=True)
class Identity:
    serial: str
    uid_words: tuple[int, int, int]


@dataclass(frozen=True)
class Package:
    kind: str
    dat: bytes
    used: int
    crc: int
    encoded_identity: bytes

    def expected_flash(self) -> bytes:
        """What a readback of [BASE, BASE + used) must return after the install."""
        image = bytearray(dat.decode(self.dat).plain[: self.used])
        image[p.IDENTITY_OFFSET : p.IDENTITY_OFFSET + 12] = self.encoded_identity
        struct.pack_into("<I", image, p.CRC_OFFSET, self.crc)

        return bytes(image)


def _check_header(backup: bytes, plain: bytes) -> None:
    if len(backup) != p.ERASE_SIZE:
        raise FirmwareError("The backup does not cover the application area")

    same_header = backup[:12] == p.APP_HEADER and all(
        backup[a:b] == plain[a:b] for a, b in ((0, 0x20), (0x2C, 0x38))
    )
    if not same_header:
        raise FirmwareError("The receiver does not run firmware v1.10")


def _check_program(backup: bytes, plain: bytes) -> None:
    known = {s.address - p.BASE: s for s in sites.release_sites() + sites.DEVELOPMENT_SITES}

    i = 64
    while i < p.ORIGINAL_USED:
        site = known.get(i)

        if site is None:
            if backup[i] != plain[i]:
                raise FirmwareError(
                    f"The receiver program differs from v1.10 at {p.BASE + i:#010x}"
                )
            i += 1
            continue

        found = backup[i : i + len(site.stock)]
        expected = found in (site.stock, site.patched)
        if not expected and not sites.points_into_code(site.address, found):
            raise FirmwareError(f"Unexpected bytes at {site.address:#010x}")

        i += len(site.stock)


def _check_tail(backup: bytes) -> None:
    used = struct.unpack_from("<I", backup, p.USED_OFFSET)[0]

    if used in (0xFFFFFFFF, p.ORIGINAL_USED):
        tail = p.INJECTION - p.BASE
    elif p.ORIGINAL_USED < used <= p.ERASE_SIZE - 4:
        tail = used + 4
        tail += -tail % 512
    else:
        raise FirmwareError("The receiver's application length field is not one this tool wrote")

    if any(b != 0xFF for b in backup[tail:]):
        raise FirmwareError("Unknown data above the program; refusing to erase it")


def check_receiver(backup: bytes, identity: Identity, official: dat.Image) -> bytes:
    """Accepts v1.10, stock or patched by any build of this tool; returns the encoded identity."""
    _check_header(backup, official.plain)
    _check_program(backup, official.plain)
    _check_tail(backup)

    encoded = dat.encoded_identity(list(identity.uid_words), official.plain)
    if backup[p.IDENTITY_OFFSET : p.IDENTITY_OFFSET + 12] != encoded:
        raise FirmwareError("The receiver UID does not match its stored identity")

    return encoded


def _apply_sites(image: bytearray) -> None:
    for site in sites.release_sites():
        off = site.address - p.BASE

        if image[off : off + len(site.stock)] != site.stock:
            raise FirmwareError(f"Stock bytes differ at {site.address:#010x}")

        image[off : off + len(site.patched)] = site.patched


def _program(official: dat.Image, backup: bytes, patched: bool) -> bytes:
    image = bytearray(official.plain[: p.ORIGINAL_USED])
    if patched:
        _apply_sites(image)

    # Bytes between the stock program and the patch area belong to the receiver; keep them.
    image += backup[p.ORIGINAL_USED : p.INJECTION - p.BASE]

    if patched:
        if patch_blob.CODE_BASE != p.INJECTION:
            raise FirmwareError("patch_blob.py was assembled for another address")
        image += patch_blob.CODE

    return bytes(image)


def build(official_dat: bytes, backup: bytes, identity: Identity, kind: str = "install") -> Package:
    """Kind "install" adds the Nano patch; "restore" writes stock v1.10 back."""
    if kind not in ("install", "restore"):
        raise ValueError(kind)

    official = dat.decode_official(official_dat)
    encoded = check_receiver(backup, identity, official)

    program = _program(official, backup, patched=kind == "install")
    sealed, image = dat.encode(official.header, program)

    return Package(kind, sealed, image.used, image.crc, encoded)
