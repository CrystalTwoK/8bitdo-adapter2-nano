import struct
import subprocess
import sys
from pathlib import Path

import pytest

from adapter2_nano.firmware import patch_blob

unicorn = pytest.importorskip("unicorn")
from unicorn import arm_const as A  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

ORIG_EVT = 0x01044CE4
ORIG_NTF = 0x0103D7C4
SET_REPORT_HANDLE = 0x0103B2D0
STORED_DEVICE = 0x00020AE6
SEEN = 0x00026D28

RET = 0x01040000
SP = 0x0002F000
PKT = 0x00028000
SYM = patch_blob.SYMBOLS

NANO_LE = bytes.fromhex("fa26894296f2")
NANO_BE = NANO_LE[::-1]
PUBLIC_LE = bytes.fromhex("112233445566")


class Cpu:
    def __init__(self):
        self.mu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB | unicorn.UC_MODE_MCLASS)
        self.mu.mem_map(0x01020000, 0x40000)
        self.mu.mem_map(0x00020000, 0x10000)

        self.mu.mem_write(patch_blob.CODE_BASE, patch_blob.CODE)
        self.mu.mem_write(RET, b"\x00\xbf\x00\xbf")

        self.calls: list[tuple[int, int, int]] = []
        self.mu.hook_add(unicorn.UC_HOOK_CODE, self._hook)

    def _hook(self, uc, address, size, _):
        if address in (ORIG_EVT, ORIG_NTF, SET_REPORT_HANDLE):
            r0 = uc.reg_read(A.UC_ARM_REG_R0)
            r3 = uc.reg_read(A.UC_ARM_REG_R3)
            self.calls.append((address, r0, r3))
            uc.reg_write(A.UC_ARM_REG_PC, uc.reg_read(A.UC_ARM_REG_LR))
        elif address == RET:
            uc.emu_stop()

    def call(self, name, **regs):
        self.mu.reg_write(A.UC_ARM_REG_SP, SP)
        self.mu.reg_write(A.UC_ARM_REG_LR, RET | 1)
        for reg, value in regs.items():
            self.mu.reg_write(getattr(A, f"UC_ARM_REG_{reg.upper()}"), value)

        self.mu.emu_start(SYM[name] | 1, RET, count=5000)

        names = ("r0", "r1", "r2", "r3", "r5", "sp")
        return {r: self.mu.reg_read(getattr(A, f"UC_ARM_REG_{r.upper()}")) for r in names}

    def write(self, address, data):
        self.mu.mem_write(address, data)

    def read(self, address, n):
        return bytes(self.mu.mem_read(address, n))


def _advertise(cpu, address_le, address_type):
    report = bytes([0xE2, 0x27, 0x00, address_type]) + address_le + b"\x02\x01\x06"
    cpu.write(PKT, report.ljust(40, b"\0"))
    cpu.call("hook_evt", r0=4, r2=PKT, r3=40)


def _notify(cpu, handle, value):
    header = bytes([0xA7, 8 + len(value), 0x10, 0x00]) + struct.pack("<HH", handle, len(value))
    packet = header + value
    cpu.write(PKT, packet.ljust(40, b"\xaa"))

    before = len(cpu.calls)
    cpu.call("hook_ntf", r0=4, r2=PKT, r3=len(packet))

    return cpu.calls[before:]


def test_advertising_report_is_recorded_and_forwarded():
    cpu = Cpu()

    _advertise(cpu, NANO_LE, 1)

    assert cpu.read(SEEN, 7) == bytes([1]) + NANO_BE
    assert cpu.calls == [(ORIG_EVT, 4, 40)]


def test_pairing_uses_random_type_and_remembers_the_device():
    cpu = Cpu()
    _advertise(cpu, NANO_LE, 1)
    cpu.write(SP, NANO_BE)

    regs = cpu.call("fix_pair", r0=0xAAAA, r3=0xBBBB, r5=0xCCCC)

    assert (regs["r1"], regs["r2"]) == (1, 0)
    assert (regs["r0"], regs["r3"], regs["r5"], regs["sp"]) == (0xAAAA, 0xBBBB, 0xCCCC, SP)
    assert cpu.read(SEEN + 8, 7) == bytes([1]) + NANO_BE


def test_reconnect_uses_the_remembered_type():
    cpu = Cpu()
    _advertise(cpu, NANO_LE, 1)
    cpu.write(SP, NANO_BE)
    cpu.call("fix_pair")
    _advertise(cpu, PUBLIC_LE, 0)
    cpu.write(STORED_DEVICE, NANO_BE)

    regs = cpu.call("fix_stored", r0=0x1111, r3=0x2222, r5=0x3333)

    assert (regs["r1"], regs["r2"]) == (1, 1)
    assert (regs["r0"], regs["r3"], regs["r5"]) == (0x1111, 0x2222, 0x3333)


def test_unknown_and_public_devices_stay_public():
    cpu = Cpu()
    _advertise(cpu, PUBLIC_LE, 0)
    cpu.write(0x00028800, bytes.fromhex("010203040506"))
    cpu.write(SP, PUBLIC_LE[::-1])

    unknown = cpu.call("fix_r5", r5=0x00028800)
    public = cpu.call("fix_sp", r0=0x4444)

    assert unknown["r1"] == 0
    assert (public["r1"], public["r2"], public["r0"]) == (0, 1, 0x4444)


def test_nano_report_is_padded_to_16_bytes():
    cpu = Cpu()

    calls = _notify(cpu, 0x25, bytes(15))

    assert calls == [(ORIG_NTF, 4, 8 + 16)]
    assert cpu.read(PKT + 6, 2) == b"\x10\x00"
    assert cpu.read(PKT + 8 + 15, 1) == b"\x00"


def test_series_reports_pass_and_other_handles_are_dropped():
    cpu = Cpu()

    assert _notify(cpu, 0x1E, bytes(16)) == [(ORIG_NTF, 4, 8 + 16)]
    assert _notify(cpu, 0x1B, b"\x32") == []


def test_both_report_handles_are_registered():
    cpu = Cpu()
    frame = SP - 16
    cpu.write(frame, struct.pack("<4I", 0x44, 0x55, 0x66, RET | 1))
    cpu.mu.reg_write(A.UC_ARM_REG_SP, frame)

    cpu.mu.emu_start(SYM["xbox_handles"] | 1, RET, count=200)

    assert [c[1] for c in cpu.calls] == [0x1E, 0x25]
    assert cpu.mu.reg_read(A.UC_ARM_REG_SP) == SP


def test_blob_matches_the_assembly_source():
    pytest.importorskip("keystone")
    pytest.importorskip("capstone")

    run = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "assemble_patch.py"), "--check"],
        capture_output=True,
        text=True,
    )

    assert run.returncode == 0, run.stderr
