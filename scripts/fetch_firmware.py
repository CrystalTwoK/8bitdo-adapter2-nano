import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from adapter2_nano.firmware import source  # noqa: E402


def main() -> int:
    folder = ROOT / "firmware"

    found = source.find([folder])
    if found is None:
        found = source.download(folder)
        print(f"Downloaded {found.path.relative_to(ROOT)}")
    else:
        print(f"Using {found.path.relative_to(ROOT)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
