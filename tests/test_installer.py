import json

import pytest

from adapter2_nano.device import installer
from adapter2_nano.device.memory import MemoryBoot
from adapter2_nano.firmware import patch_blob
from adapter2_nano.firmware import profile as p
from adapter2_nano.firmware.dat import FirmwareError


class _FlakyReads(MemoryBoot):
    """Returns one corrupted chunk during the first backup read."""

    def __init__(self, *args):
        super().__init__(*args)
        self.reads = 0

    def read(self, address, count):
        self.reads += 1
        data = super().read(address, count)

        return bytes([data[0] ^ 1]) + data[1:] if self.reads == 10 else data


def test_install_then_restore(tmp_path, official_dat, official, factory_flash, identity):
    receiver = MemoryBoot(identity, factory_flash)

    result = installer.run(receiver, identity, official_dat, "install", tmp_path)

    assert result.log["readback_verified"]
    assert receiver.commands == ["erase", "exit"]
    assert receiver.flash[0x30000 : 0x30000 + len(patch_blob.CODE)] == patch_blob.CODE
    assert (result.folder / "application.bin").read_bytes() == bytes(factory_flash)

    installer.run(receiver, identity, official_dat, "restore", tmp_path)

    assert receiver.flash[64 : p.ORIGINAL_USED] == official.plain[64 : p.ORIGINAL_USED]


def test_differing_reads_stop_before_erase(tmp_path, official_dat, factory_flash, identity):
    receiver = _FlakyReads(identity, factory_flash)

    with pytest.raises(installer.InstallError) as info:
        installer.run(receiver, identity, official_dat, "install", tmp_path)

    assert not info.value.erased
    assert receiver.commands == []


def test_interrupted_write_recovers_from_the_saved_backup(
    tmp_path, official_dat, factory_flash, identity
):
    receiver = MemoryBoot(identity, factory_flash, fail_after_writes=46 * 100)

    with pytest.raises(installer.InstallError) as info:
        installer.run(receiver, identity, official_dat, "install", tmp_path)

    assert info.value.erased
    journal = next(tmp_path.glob("TEST/*/install.json"))
    assert json.loads(journal.read_text())["erase_started"] is True

    retry = MemoryBoot(identity, receiver.flash)
    result = installer.run(retry, identity, official_dat, "install", tmp_path)

    assert result.recovered_from == journal.parent
    assert retry.flash[p.ORIGINAL_USED : p.ORIGINAL_USED + 32] == bytes(range(32))


def test_unknown_receiver_is_refused_without_erasing(
    tmp_path, official_dat, factory_flash, identity
):
    factory_flash[0x31000] = 0
    receiver = MemoryBoot(identity, factory_flash)

    with pytest.raises(FirmwareError):
        installer.run(receiver, identity, official_dat, "install", tmp_path)

    assert receiver.commands == []
