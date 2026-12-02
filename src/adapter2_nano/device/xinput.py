import ctypes
from dataclasses import dataclass

BUTTONS = {
    0x0001: "Up",
    0x0002: "Down",
    0x0004: "Left",
    0x0008: "Right",
    0x0010: "Menu",
    0x0020: "View",
    0x0040: "LS",
    0x0080: "RS",
    0x0100: "LB",
    0x0200: "RB",
    0x0400: "Guide",
    0x1000: "A",
    0x2000: "B",
    0x4000: "X",
    0x8000: "Y",
}


class _Gamepad(ctypes.Structure):
    _fields_ = [
        ("buttons", ctypes.c_ushort),
        ("lt", ctypes.c_ubyte),
        ("rt", ctypes.c_ubyte),
        ("lx", ctypes.c_short),
        ("ly", ctypes.c_short),
        ("rx", ctypes.c_short),
        ("ry", ctypes.c_short),
    ]


class _State(ctypes.Structure):
    _fields_ = [("packet", ctypes.c_uint), ("pad", _Gamepad)]


@dataclass(frozen=True)
class Pad:
    slot: int
    buttons: tuple[str, ...]
    lt: int
    rt: int
    left: tuple[int, int]
    right: tuple[int, int]


_dll = None


def _load():
    global _dll
    if _dll is not None:
        return _dll

    for name in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
        try:
            _dll = ctypes.WinDLL(name)
            return _dll
        except OSError:
            continue

    raise OSError("XInput is not available on this system")


def read(slot: int) -> Pad | None:
    state = _State()
    if _load().XInputGetState(slot, ctypes.byref(state)) != 0:
        return None

    g = state.pad
    pressed = tuple(name for bit, name in BUTTONS.items() if g.buttons & bit)

    return Pad(slot, pressed, g.lt, g.rt, (g.lx, g.ly), (g.rx, g.ry))


def connected_slots() -> list[int]:
    try:
        return [i for i in range(4) if read(i) is not None]
    except OSError:
        return []
