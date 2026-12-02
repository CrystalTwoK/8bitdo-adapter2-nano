import time

from ..device import xinput
from . import console as ui
from .i18n import t

# XInput hides the Guide button from games, so it cannot be tested here.
COLUMNS = [
    ["A", "B", "X", "Y", "View"],
    ["LB", "RB", "LS", "RS", "Menu"],
    ["Up", "Down", "Left", "Right"],
]
ALL_BUTTONS = [name for column in COLUMNS for name in column]

NAME_WIDTH = 6
STATE_WIDTH = 8
BAR_WIDTH = 20
STICK_DEADZONE = 8000


def _button(name: str, pressed: bool, tested: bool) -> str:
    label = name.ljust(NAME_WIDTH)
    label = ui.bold(label) if tested else ui.faint(label)

    if pressed:
        state = ui.green(ui.pad(t("test.active"), STATE_WIDTH))
    else:
        state = ui.faint("-".ljust(STATE_WIDTH))

    return label + state


def _trigger(name: str, value: int) -> str:
    bar = ui.meter(value, 255, BAR_WIDTH, ui.green)

    return f"  {ui.pad(name, 16)} [{bar}] {value:3d}"


def _stick(name: str, x: int, y: int) -> str:
    values = f"x {x:6d}   y {y:6d}"
    moved = abs(x) > STICK_DEADZONE or abs(y) > STICK_DEADZONE

    return f"  {ui.pad(name, 16)} " + (ui.cyan(values) if moved else ui.faint(values))


def render(pad: xinput.Pad, tested: set[str]) -> list[str]:
    """The panel for one XInput state: every button with its state, triggers and sticks."""
    pressed = set(pad.buttons)
    rows = max(len(column) for column in COLUMNS)

    lines = [ui.bold(t("test.slot", slot=pad.slot + 1)) + "   " + ui.faint(t("test.finish")), ""]

    for row in range(rows):
        cells = []
        for column in COLUMNS:
            if row < len(column):
                name = column[row]
                cells.append(_button(name, name in pressed, name in tested))
        lines.append("  " + "    ".join(cells))

    lines += [
        "",
        _trigger("LT", pad.lt),
        _trigger("RT", pad.rt),
        _stick(t("test.left_stick"), *pad.left),
        _stick(t("test.right_stick"), *pad.right),
        "",
        "  " + t("test.count", tested=len(tested & set(ALL_BUTTONS)), total=len(ALL_BUTTONS)),
    ]

    return lines


def run(slot: int) -> None:
    """Shows the controller live until Enter or Esc is pressed, or the controller disconnects."""
    panel = ui.Panel()
    tested: set[str] = set()
    last: list[str] = []

    try:
        while ui.poll_key() not in (ui.ENTER, ui.ESCAPE):
            pad = xinput.read(slot)
            if pad is None:
                ui.warn(t("test.lost"))
                return

            tested.update(pad.buttons)
            lines = render(pad, tested)
            if lines != last:
                panel.draw(lines)
                last = lines

            time.sleep(0.02)
    except KeyboardInterrupt:
        pass

    missing = [name for name in ALL_BUTTONS if name not in tested]
    ui.say()

    if missing:
        ui.warn(t("test.missing", names=", ".join(missing)))
    else:
        ui.ok(t("test.ok"))
