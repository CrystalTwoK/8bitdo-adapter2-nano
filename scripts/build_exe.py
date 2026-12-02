import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from adapter2_nano import SLUG, __version__  # noqa: E402
from adapter2_nano.firmware import source  # noqa: E402

NAME = SLUG
SEP = ";" if sys.platform == "win32" else ":"


def run(*args: str) -> None:
    print("+", " ".join(args), flush=True)
    subprocess.run(args, cwd=ROOT, check=True)


def pyinstaller(out: Path, data: list[str]) -> None:
    # --specpath moves PyInstaller's base folder, so every source path must be absolute.
    work = ROOT / "build"
    add_data = [arg for item in data for arg in ("--add-data", item)]

    run(
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--console",
        "--name",
        NAME,
        "--paths",
        str(ROOT / "src"),
        "--distpath",
        str(out),
        "--workpath",
        str(work),
        "--specpath",
        str(work),
        *add_data,
        str(ROOT / "src" / "adapter2_nano" / "__main__.py"),
    )


def copy_docs(out: Path) -> None:
    (out / "firmware").mkdir(exist_ok=True)

    shutil.copy(ROOT / "firmware" / "README.md", out / "firmware" / "README.txt")
    shutil.copy(ROOT / "README.md", out / "README.md")
    shutil.copytree(ROOT / "docs", out / "docs", dirs_exist_ok=True)
    shutil.copy(ROOT / "LICENSE", out / "LICENSE.txt")
    shutil.copy(ROOT / "THIRD_PARTY_NOTICES.md", out / "THIRD_PARTY_NOTICES.md")


def main() -> int:
    ap = argparse.ArgumentParser(description=f"Build dist/{SLUG}/ and its zip.")
    ap.add_argument(
        "--no-bundle-firmware", action="store_true", help="leave the .dat out of the exe"
    )
    ap.add_argument("--skip-tests", action="store_true")
    args = ap.parse_args()

    run(sys.executable, "scripts/assemble_patch.py", "--check")
    if not args.skip_tests:
        run(sys.executable, "-m", "pytest", "-q")

    found = source.find([ROOT / "firmware"])
    bundle = found is not None and not args.no_bundle_firmware

    data = [f"{ROOT / 'src' / 'adapter2_nano' / 'locales'}{SEP}adapter2_nano/locales"]
    if bundle:
        data.append(f"{found.path.resolve()}{SEP}firmware")
        print(f"Bundling {found.path.name}")
    elif found is None:
        print("No official firmware in firmware/: the exe will offer to download it")

    out = ROOT / "dist" / NAME
    shutil.rmtree(out, ignore_errors=True)

    pyinstaller(out, data)
    copy_docs(out)

    exe = str(out / f"{NAME}.exe")
    if bundle:
        run(exe, "--self-check")
    elif found:
        run(exe, "--self-check", "--firmware-dir", str(ROOT / "firmware"))

    # The release workflow uploads dist/*.zip, so only this version's archive may be there.
    for old in (ROOT / "dist").glob(f"{NAME}-*-windows.zip"):
        old.unlink()

    base_name = str(ROOT / "dist" / f"{NAME}-{__version__}-windows")
    archive = shutil.make_archive(base_name, "zip", out.parent, NAME)
    print(f"Built {exe}\nArchive {archive}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
