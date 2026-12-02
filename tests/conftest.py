import struct
from pathlib import Path

import pytest

from adapter2_nano.firmware import dat, source
from adapter2_nano.firmware import profile as p
from adapter2_nano.firmware.builder import Identity

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def official_dat() -> bytes:
    found = source.find([ROOT / "firmware"])
    if found is None:
        pytest.skip("put the official v1.10 .dat in firmware/ to run this test")

    return found.data


@pytest.fixture(scope="session")
def official(official_dat):
    return dat.decode_official(official_dat)


@pytest.fixture
def identity() -> Identity:
    return Identity("TEST", (0x11223344, 0x55667788, 0x99AABBCC))


@pytest.fixture
def factory_flash(official, identity) -> bytearray:
    """A receiver as shipped: stock v1.10, unknown bytes in the gap, erased above 0x01050000."""
    flash = bytearray(b"\xff" * p.ERASE_SIZE)
    flash[: p.ORIGINAL_USED] = official.plain[: p.ORIGINAL_USED]
    flash[0x20:0x2C] = dat.encoded_identity(list(identity.uid_words), official.plain)
    struct.pack_into("<2I", flash, 0x38, 0xFFFFFFFF, 0xFFFFFFFF)
    flash[p.ORIGINAL_USED : p.ORIGINAL_USED + 32] = bytes(range(32))

    return flash
