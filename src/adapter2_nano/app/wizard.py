import struct
import tempfile
import time
from pathlib import Path

from .. import APP_NAME, __version__
from ..device import boot as bootmod
from ..device import installer, usb, xinput
from ..device.memory import MemoryBoot
from ..firmware import builder, dat, patch_blob, sites, source
from ..firmware import profile as p
from ..firmware.dat import FirmwareError
from . import console as ui
from . import paths, tester
from .i18n import lines, t

BOOT_TIMEOUT = 180
RESTART_TIMEOUT = 20
PAIR_TIMEOUT = 120

STAGES = ("backup1", "backup2", "build", "erase", "write", "verify", "restart")

MODE_STYLE = {
    "boot": ui.yellow,
    "normal": ui.green,
    "connected": ui.green,
    "absent": ui.faint,
}


class _Abort(Exception):
    """Stops a flow. pause=False goes straight back to the menu (the user chose Back)."""

    def __init__(self, pause: bool = True):
        super().__init__()
        self.pause = pause


class Wizard:
    def __init__(self, firmware_dir: Path | None):
        self.firmware_dir = firmware_dir
        self.firmware: source.Found | None = None
        self.flow: ui.Flow | None = None

    def main_menu(self) -> None:
        actions = [
            (t("menu.install"), lambda: self.flash("install")),
            (t("menu.restore"), lambda: self.flash("restore")),
            (t("menu.test"), self.test_controller),
            (t("menu.exit"), None),
        ]

        while True:
            ui.screen(f"{APP_NAME} {__version__}", t("app.tagline"))
            ui.say()
            self._show_status()
            ui.say()

            choice = ui.select([label for label, _ in actions], t("menu.hint"))
            action = None if choice is None else actions[choice][1]
            if action is None:
                ui.clear()
                return

            # Keep the outcome on screen until the user has read it.
            if action():
                ui.say()
                ui.wait_key(t("back_to_menu"))

    def _show_status(self) -> None:
        self.firmware = source.find(paths.firmware_dirs(self.firmware_dir))
        bundled = paths.bundled_firmware_dir()

        if self.firmware and bundled and self.firmware.path.parent == bundled:
            firmware = ui.green(t("firmware.bundled"))
        elif self.firmware:
            firmware = ui.green(t("firmware.found", path=self.firmware.path))
        else:
            firmware = ui.yellow(t("firmware.missing"))

        mode = usb.adapter_mode()
        adapter = MODE_STYLE[mode](t(f"adapter.{mode}"))

        ui.say("  " + ui.faint(ui.pad(t("status.firmware"), 12)) + firmware)
        ui.say("  " + ui.faint(ui.pad(t("status.adapter"), 12)) + adapter)

    def flash(self, kind: str) -> bool:
        """Runs install or restore; returns whether the screen holds a result to read."""
        steps = [t("step.firmware"), t("step.boot"), t(f"step.{kind}"), t("step.restart")]
        if kind == "install":
            steps.append(t("step.pair"))
        self.flow = ui.Flow(t(f"{kind}.title"), steps)

        try:
            self._ensure_firmware()
            self._confirm(kind)
            receiver, identity = self._wait_for_boot()
            result = self._install(kind, receiver, identity)
            self._wait_for_restart()

            if kind == "install":
                self._pair()
                ui.say()
                ui.ok(t("install.done"))
            else:
                ui.say()
                ui.ok(t("restore.done"))
        except _Abort as stop:
            return stop.pause

        if result.recovered_from:
            ui.dim(t("flash.recovered", folder=result.recovered_from))
        ui.dim(t("flash.backup_saved", folder=result.folder))

        return True

    def _ensure_firmware(self) -> None:
        self.flow.enter(0)

        if self.firmware:
            ui.ok(t("firmware.ready"))
            return

        folder = paths.app_dir() / "firmware"
        ui.say(t("firmware.explain", folder=folder))
        ui.say()

        accepted = ui.confirm(
            t("firmware.download_ask"),
            t("firmware.download_yes"),
            t("back"),
            t("confirm.hint"),
        )
        if not accepted:
            raise _Abort(pause=False)

        try:
            with ui.Status(t("firmware.downloading")) as status:
                self.firmware = source.download(folder)
                status.final = t("firmware.downloaded", path=self.firmware.path)
        except (OSError, FirmwareError) as exc:
            ui.error(t("firmware.download_failed", reason=exc))
            raise _Abort() from exc

    def _confirm(self, kind: str) -> None:
        ui.say()
        ui.say(t(f"{kind}.intro"))
        ui.say()

        if kind == "restore":
            ui.warn(t("restore.warning"))
            ui.say()

        if not ui.confirm(t("continue"), t(f"{kind}.start"), t("back"), t("confirm.hint")):
            raise _Abort(pause=False)

    def _wait_for_boot(self) -> tuple[bootmod.Boot, builder.Identity]:
        self.flow.enter(1, pause=False)

        if usb.adapter_mode() == "boot":
            ui.say(t("boot.already"))
        else:
            ui.say(t("boot.how"))
            ui.steps(lines("boot.steps"))
        ui.say()

        try:
            with ui.Status(t("boot.waiting")) as status:
                opened = bootmod.wait_for_boot(
                    BOOT_TIMEOUT,
                    on_retry=lambda exc: status.note(t("boot.retry", reason=exc)),
                )
                status.final = t("boot.found", serial=opened[1].serial)
        except TimeoutError as exc:
            ui.error(t("boot.timeout"))
            raise _Abort() from exc

        return opened

    def _install(self, kind: str, receiver: bootmod.Boot, identity: builder.Identity):
        self.flow.enter(2)
        ui.warn(t("flash.dont_unplug"))
        ui.say()

        progress = ui.Progress({stage: t(f"stage.{stage}") for stage in STAGES})

        try:
            result = installer.run(
                receiver,
                identity,
                self.firmware.data,
                kind,
                paths.data_dir() / "backups",
                progress,
            )
        except FirmwareError as exc:
            progress.close(success=False)
            ui.say()
            ui.error(t("flash.unsupported", reason=exc))
            ui.say(t("flash.unsupported_help"))
            self._leave_boot(receiver)
            raise _Abort() from exc
        except installer.InstallError as exc:
            progress.close(success=False)
            ui.say()
            ui.error(t("flash.failed", reason=exc))

            if exc.erased:
                ui.say(t("flash.failed_erased"))
                receiver.close()
            else:
                ui.say(t("flash.failed_untouched"))
                self._leave_boot(receiver)

            raise _Abort() from exc

        progress.close()
        receiver.close()

        return result

    def _wait_for_restart(self) -> None:
        self.flow.enter(3)
        deadline = time.monotonic() + RESTART_TIMEOUT

        with ui.Status(t("restart.waiting")) as status:
            while time.monotonic() < deadline:
                if usb.adapter_mode() in ("normal", "connected"):
                    status.final = t("restart.done")
                    return
                time.sleep(0.25)

            status.final = t("restart.slow")

        ui.warn(t("restart.replug"))

    @staticmethod
    def _leave_boot(receiver: bootmod.Boot) -> None:
        try:
            receiver.exit()
        except Exception:
            pass
        finally:
            receiver.close()

    def _wait_for_controller(self) -> int | None:
        before = set(xinput.connected_slots())
        deadline = time.monotonic() + PAIR_TIMEOUT

        with ui.Status(t("pair.waiting")) as status:
            while time.monotonic() < deadline:
                if ui.poll_key() == ui.ESCAPE:
                    status.final = t("pair.skipped")
                    return None

                new = [s for s in xinput.connected_slots() if s not in before]
                if new:
                    status.final = t("pair.connected")
                    return new[0]

                left = ui.elapsed(deadline - time.monotonic())
                status.update(t("pair.waiting_left", left=left))
                time.sleep(0.1)

            status.final = t("pair.timeout")

        return None

    def _pair(self) -> None:
        self.flow.enter(4)
        ui.steps(lines("pair.steps"))
        ui.say()

        slot = self._wait_for_controller()
        if slot is None:
            ui.say(t("pair.later"))
            return

        # Same step, fresh screen: the pairing instructions are no longer needed.
        self.flow.enter(4)
        self._live(slot)

    def test_controller(self) -> bool:
        ui.screen(t("test.title"))

        slots = xinput.connected_slots()
        if not slots:
            ui.say()
            ui.warn(t("test.none"))
            return True

        self._live(slots[0])

        return True

    def _live(self, slot: int) -> None:
        ui.say()
        ui.dim(t("test.howto"))
        ui.say()
        tester.run(slot)


def _factory_flash(official: dat.Image, identity: builder.Identity) -> bytearray:
    flash = bytearray(b"\xff" * p.ERASE_SIZE)
    flash[: p.ORIGINAL_USED] = official.plain[: p.ORIGINAL_USED]
    flash[0x20:0x2C] = dat.encoded_identity(list(identity.uid_words), official.plain)
    struct.pack_into("<2I", flash, 0x38, 0xFFFFFFFF, 0xFFFFFFFF)

    return flash


def _stock_sites_match(official: dat.Image) -> bool:
    for site in sites.release_sites() + sites.DEVELOPMENT_SITES:
        off = site.address - p.BASE
        if official.plain[off : off + len(site.stock)] != site.stock:
            return False

    return True


def _simulated_runs(found: source.Found, official: dat.Image) -> list[tuple[str, bool]]:
    identity = builder.Identity("SELFCHECK", (0x11223344, 0x55667788, 0x99AABBCC))
    receiver = MemoryBoot(identity, _factory_flash(official, identity))
    results = []

    with tempfile.TemporaryDirectory() as tmp:
        for kind in ("install", "restore"):
            try:
                result = installer.run(receiver, identity, found.data, kind, Path(tmp))
                passed = result.log["readback_verified"]
            except (FirmwareError, installer.InstallError):
                passed = False

            results.append((t(f"check.{kind}"), passed))

    restored = receiver.flash[64 : p.ORIGINAL_USED] == official.plain[64 : p.ORIGINAL_USED]
    results.append((t("check.restored"), restored))

    return results


def self_check(firmware_dir: Path | None) -> bool:
    """Offline: finds the firmware, then installs and restores it on a simulated adapter."""
    found = source.find(paths.firmware_dirs(firmware_dir))
    results = [(t("check.firmware"), found is not None)]

    if found:
        official = dat.decode_official(found.data)
        code_fits = len(patch_blob.CODE) <= p.END - p.INJECTION - 0x200

        results.append((t("check.sites"), _stock_sites_match(official)))
        results.append((t("check.code"), code_fits))
        results += _simulated_runs(found, official)

    for label, passed in results:
        (ui.ok if passed else ui.error)(label)

    return all(passed for _, passed in results)
