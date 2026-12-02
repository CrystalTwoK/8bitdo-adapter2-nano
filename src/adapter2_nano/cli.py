import argparse
import sys
from pathlib import Path

from . import APP_NAME, SLUG, __version__
from .app import console as ui
from .app import i18n
from .app.wizard import Wizard, self_check


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog=SLUG,
        description=f"{APP_NAME}: Xbox Nano support for the 8BitDo USB Wireless Adapter 2.",
    )
    ap.add_argument("--lang", choices=i18n.SUPPORTED, help="interface language (default: system)")
    ap.add_argument("--firmware-dir", type=Path, help="folder that holds the official v1.10 .dat")
    ap.add_argument("--self-check", action="store_true", help="run the offline checks and exit")
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")

    return ap


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    ui.init()
    i18n.use(args.lang)

    if args.self_check:
        return 0 if self_check(args.firmware_dir) else 1

    try:
        Wizard(args.firmware_dir).main_menu()
    except KeyboardInterrupt:
        print()
        return 130
    except Exception as exc:
        ui.say()
        ui.error(str(exc))

        # A double-clicked .exe closes its window on exit; keep the error readable.
        if getattr(sys, "frozen", False):
            ui.say()
            ui.wait_key(i18n.t("press_key"))

        raise

    return 0
