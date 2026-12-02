<p align="center">
  <img src="docs/banner.png" alt="8BitDo Wireless Adapter 2 with an Xbox Nano controller" width="100%">
</p>

# 8BitDo Adapter 2 x XBOX Nano

Xbox Nano controller support for the 8BitDo USB Wireless Adapter 2.

The adapter's official firmware v1.10 does not connect to the Xbox Nano. This Windows console app patches that firmware, flashes it to the adapter, and guides you through pairing and testing the controller. Xbox Series controllers keep working.

## What the patch fixes

The stock firmware assumes the Xbox Series Bluetooth layout. The Nano differs in four places:

| Stock firmware | Xbox Nano | Fix |
|---|---|---|
| Enables input on handle `0x001F` | Uses `0x0026` | Write `0x0026` |
| Connects with a public address | Uses a random address | Use the address type the controller advertises |
| Reads input only from handle `0x001E` | Sends from `0x0025` | Accept both |
| Expects a 16-byte report | Sends 15 bytes (no Share button) | Pad the report with a zero byte |

The patch code is in [patch/nano.s](patch/nano.s). Before erasing, the app saves a backup of the adapter to `backups/`, and it verifies the written firmware by reading it back.

## Use

> [!WARNING]
> This app installs a custom firmware made by the community, not by 8BitDo. It was tested on a real adapter, it backs up the adapter before writing, and you can go back to the stock firmware at any time. Still, 8BitDo did not make or review it, so if something goes wrong their support may not be able to help. Restore the stock firmware before contacting them.

1. Download the latest release from [Releases](https://github.com/CrystalTwoK/8bitdo-adapter2-nano/releases) and extract it to a folder you can write to.
2. Run `8bitdo-adapter2-nano.exe`, choose **Install Nano support** and follow the prompts.

Every release lists the SHA-256 of each file and carries a GitHub build attestation. To check a download:

```powershell
Get-FileHash .\8bitdo-adapter2-nano.exe -Algorithm SHA256
gh attestation verify .\8bitdo-adapter2-nano.exe --repo CrystalTwoK/8bitdo-adapter2-nano
```

The app uses the official v1.10 `.dat` included in the exe, or one placed in `firmware/`, or offers to download it from 8BitDo. Options: `--lang en|it|zh`, `--firmware-dir PATH`, `--self-check`.

To undo, choose **Restore the stock firmware v1.10**, or use the official 8BitDo Firmware Updater. An official update also removes the patch.

https://github.com/user-attachments/assets/013ea860-816b-4020-a0aa-33bfed62ed1c

## Build

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python scripts\fetch_firmware.py
.venv\Scripts\python scripts\build_exe.py
```

`fetch_firmware.py` downloads the official v1.10 `.dat` from 8BitDo and checks its SHA-256. The build runs the tests and writes `dist/8bitdo-adapter2-nano/8bitdo-adapter2-nano.exe` and a zip. Add `--no-bundle-firmware` to leave the firmware out of the exe. After editing `patch/nano.s`, run `python scripts/assemble_patch.py`.

## Roadmap

- **Linux support.** The firmware build and the flashing logic are already portable. Still needed: keyboard input for the menus without `msvcrt`, reading the controller from `/dev/input` instead of XInput, a udev rule so the adapter can be opened without `sudo`, and a Linux build of the executable. It also needs a test on real hardware.

## Credits

- [zxgzzxg-tech/8bitdo-adapter2-joycon2](https://github.com/zxgzzxg-tech/8bitdo-adapter2-joycon2): firmware cipher, BOOT protocol and the safe flashing sequence. The cipher is included ([notices](THIRD_PARTY_NOTICES.md)).
- [aeromodes/8cryptdo](https://github.com/aeromodes/8cryptdo): analysis of 8BitDo's firmware encryption.
- [fwupd/8bitdo-firmware](https://github.com/fwupd/8bitdo-firmware): finding and downloading the official firmware.
- [joypad-ai/joypad-os](https://github.com/joypad-ai/joypad-os): reference for Xbox BLE controllers.

## Legal

Not affiliated with 8BitDo or Microsoft. The firmware belongs to 8BitDo and is not covered by this project's [MIT license](LICENSE). Flashing modified firmware is at your own risk.
