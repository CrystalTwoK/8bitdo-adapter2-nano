import struct

import pytest

from adapter2_nano.firmware import builder, dat, patch_blob, sites
from adapter2_nano.firmware import profile as p
from adapter2_nano.firmware.dat import FirmwareError

CODE_AT = p.INJECTION - p.BASE


def _build(official_dat, flash, identity, kind="install"):
    package = builder.build(official_dat, bytes(flash), identity, kind)
    return package, dat.decode(package.dat).plain


def test_install_changes_only_the_listed_sites(official_dat, official, factory_flash, identity):
    package, plain = _build(official_dat, factory_flash, identity)

    allowed = set()
    for site in sites.release_sites():
        off = site.address - p.BASE
        assert plain[off : off + len(site.patched)] == site.patched
        allowed.update(range(off, off + len(site.patched)))

    changed = {i for i in range(64, p.ORIGINAL_USED) if plain[i] != official.plain[i]}
    assert changed <= allowed
    assert plain[CODE_AT : CODE_AT + len(patch_blob.CODE)] == patch_blob.CODE
    assert package.used == CODE_AT + len(patch_blob.CODE)


def test_gap_bytes_survive(official_dat, factory_flash, identity):
    _, plain = _build(official_dat, factory_flash, identity)

    assert plain[p.ORIGINAL_USED : p.ORIGINAL_USED + 32] == bytes(range(32))


def test_restore_is_stock(official_dat, official, factory_flash, identity):
    _, plain = _build(official_dat, factory_flash, identity, "restore")

    assert plain[64 : p.ORIGINAL_USED] == official.plain[64 : p.ORIGINAL_USED]
    assert all(b == 0xFF for b in plain[CODE_AT + 4 :])


def test_accepts_an_older_build_of_this_project(official_dat, factory_flash, identity):
    flash = factory_flash
    flash[0x120C0:0x120C2] = bytes.fromhex("2622")
    flash[0x2EFC4:0x2EFC8] = bytes.fromhex("8c6b0000")
    flash[0x01290:0x01294] = struct.pack("<I", 0x01050001)
    flash[0x12124:0x12128] = struct.pack("<I", 0x01050061)
    flash[0x07604:0x07608] = sites.thumb_bl(0x01027604, 0x010500B4)
    struct.pack_into("<I", flash, 0x38, 0x30198)
    flash[0x30000:0x3019C] = b"\x5a" * 0x19C

    builder.build(official_dat, bytes(flash), identity, "install")


@pytest.mark.parametrize("change", ["program", "tail", "uid", "used"])
def test_refuses_unknown_receivers(official_dat, factory_flash, identity, change):
    flash = factory_flash
    if change == "program":
        flash[0x1000] ^= 1
    elif change == "tail":
        flash[0x31000] = 0
    elif change == "uid":
        flash[0x20] ^= 1
    else:
        struct.pack_into("<I", flash, 0x38, 0x100)

    with pytest.raises(FirmwareError):
        builder.build(official_dat, bytes(flash), identity, "install")


@pytest.mark.parametrize(
    "site, target",
    [
        (0x010335C0, 0x010500BE),
        (0x0104699E, 0x01050074),
        (0x01050000, 0x01020100),
    ],
)
def test_bl_encoding_round_trips(site, target):
    assert sites.bl_target(site, sites.thumb_bl(site, target)) == target
