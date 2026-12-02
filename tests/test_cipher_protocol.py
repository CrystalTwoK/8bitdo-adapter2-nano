import os
import struct

import pytest

from adapter2_nano.device import protocol as proto
from adapter2_nano.firmware import cipher, dat


def _reply(command, count, total, address, data=b""):
    header = struct.pack("<BBHHIII", 0, 5, 0, command, count, total, address)
    return (header + data).ljust(64, b"\0")


def test_cipher_round_trip():
    plain = os.urandom(2048)

    assert cipher.crypt(cipher.crypt(plain, encrypt=True)) == plain


def test_cipher_rejects_partial_blocks():
    with pytest.raises(ValueError):
        cipher.crypt(b"\0" * 100)


def test_official_image_decodes(official):
    assert official.used == 193216


def test_rejects_other_files(official_dat):
    with pytest.raises(dat.FirmwareError):
        dat.decode_official(official_dat[:-1] + b"\0")


def test_frame_layout():
    report = proto.frame(proto.READ, 32, 32, 0x01020000)

    assert len(report) == 65
    assert report[0] == 0
    assert struct.unpack_from("<BHHIII", report, 1) == (5, proto.READ, 0, 32, 32, 0x01020000)


def test_read_reply_must_echo_the_request():
    raw = _reply(proto.READ, 32, 32, 0x01020000, b"\xaa" * 32)

    assert proto.is_reply(raw, proto.READ)
    assert proto.reply_data(raw, proto.READ, 32, 32, 0x01020000) == b"\xaa" * 32

    with pytest.raises(proto.ProtocolError):
        proto.reply_data(raw, proto.READ, 32, 32, 0x01020020)


def test_info_reply_accepts_46_bytes():
    raw = _reply(proto.INFO, 46, 46, 0)

    assert len(proto.reply_data(raw, proto.INFO, 44, 44, 0)) == 46
