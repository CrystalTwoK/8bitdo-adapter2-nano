# AGENTS.md

Guide for coding agents working on 8bitdo-adapter2-nano (shown to users as "8BitDo Adapter 2 x XBOX Nano"). Read it before editing, and update it in the same change when a rule, a path or a step below changes.

## What this repo is

A Windows console app that patches the official 8BitDo USB Wireless Adapter 2 firmware v1.10 (product `0x3105`) so the Xbox Nano controller works with it, flashes the result through the adapter's BOOT bootloader, then guides pairing and a controller test. Python 3.11+, hidapi at runtime; Keystone, Capstone, Unicorn, pytest and PyInstaller for development.

The reverse-engineering notes behind the patch are not in this repository; the comments in `patch/nano.s` and `firmware/sites.py` record what each change does.

## Commands

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"   # once
.venv\Scripts\python scripts\fetch_firmware.py    # once: the official .dat into firmware\
.venv\Scripts\python scripts\assemble_patch.py    # after any change to patch\nano.s
.venv\Scripts\ruff format src tests scripts       # formatting
.venv\Scripts\ruff check src tests scripts        # lint
.venv\Scripts\python -m pytest                     # needs the official .dat in firmware\ for most tests
.venv\Scripts\python -m adapter2_nano              # the app, from source
.venv\Scripts\python -m adapter2_nano --self-check
.venv\Scripts\python scripts\build_exe.py          # check, test, exe, self-check, zip
```

Before reporting work done: `ruff format`, `ruff check`, `assemble_patch.py --check`, `pytest`, and `--self-check`.

## Where things are

| Path | What |
| --- | --- |
| `patch/nano.s` | Injected Thumb-1 code. Cortex-M0: no Thumb-2 except `bl`. The assembler script rejects anything wider |
| `scripts/assemble_patch.py` | Writes `firmware/patch_blob.py`. Never edit the blob by hand |
| `src/adapter2_nano/firmware/` | Pure, no I/O except `source.py` (file lookup, download). `profile.py` holds every layout constant, `sites.py` every change to the stock image |
| `src/adapter2_nano/device/` | Hardware. `boot.py` transport, `protocol.py` framing, `installer.py` the flash sequence, `memory.py` the simulated bootloader used by tests and `--self-check` |
| `src/adapter2_nano/app/` | Screens and wording only. No firmware or protocol logic here. `console.py` holds the building blocks (`select` arrow menus, `confirm`, `Status` spinner, `Progress` bars, `Panel` live redraw, colours); reuse them instead of printing by hand. `tester.py` is the live controller panel |
| `src/adapter2_nano/locales/` | `en.json` is the reference; every key must exist there. `it.json` and `zh.json` (Simplified Chinese) follow it with the same keys and placeholders; pad columns with `console.pad`, which counts CJK characters as two |

## Rules

- Every absolute address belongs to the v1.10 image. A new patch site goes in `sites.py` with its stock bytes, and `check_receiver` must keep accepting adapters flashed by earlier builds: add retired sites to `DEVELOPMENT_SITES`, never delete them.
- Nothing is erased before two identical full reads are saved and the package has been built and checked against them. Keep that order in `installer.run`.
- No prompt may run while a BOOT receiver is open: Windows suspends it within seconds of silence and the next write fails. Ask everything before `wait_for_boot`.
- Do not claim hardware results the code has not had. The README states only what was tested on a real adapter.
- Copy and comments follow antislop: no em dashes, no filler, comments only for the why, one line each.

## Code style

- Ruff formats the code (line length 100); `patch_blob.py` is generated and excluded.
- Separate the logical steps of a function with one blank line: checks, the work, the result. Put a blank line before the final `return` when the function has more than a couple of lines.
- When a call, signature or literal does not fit on one line, put one item per line with a trailing comma.
- Split a long function into named helpers rather than packing conditions into one line.
- No module docstrings. A function docstring only when it says something the name and signature do not.
- Tests read as arrange, act, assert, separated by blank lines.

## Commits

- [Conventional Commits](https://www.conventionalcommits.org/): `feat`, `fix`, `perf`, `refactor`, `docs`, `build`, `ci`, `test`, `style`, `chore`, with a scope when it helps, for example `feat(i18n): add Simplified Chinese`.
- One line, lowercase after the colon, no trailing period, no body.
- No `Co-Authored-By` or other trailers. Commits are made with the owner's own git identity.
- Each commit covers one concern; `cliff.toml` turns `feat`, `fix`, `perf`, `refactor`, `docs`, `build` and `ci` into changelog entries and skips the rest.

## Releasing

Versions are `year.month.release` (for example `2026.12.1`) and live only in `src/adapter2_nano/__init__.py`.

```powershell
.venv\Scripts\python scripts\release.py
```

It asks for the version (suggesting the next one), refuses to run off `main`, with uncommitted changes, behind `origin/main` or for an existing tag, then runs lint and tests, sets `__version__`, regenerates `CHANGELOG.md` with git-cliff and shows the new section. After confirmation it commits `chore(release): <version>`, tags `v<version>` and, after a second confirmation, pushes both. Options: `--version`, `--skip-checks`, `--no-push`.

The pushed tag starts `.github/workflows/release.yml`, which checks that the tag matches `__version__`, builds and self-checks the exe, writes `SHA256SUMS.txt`, attests build provenance, and publishes the GitHub release with the changelog section and the hashes as notes.
