import argparse
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "CrystalTwoK/8bitdo-adapter2-nano"


def changelog(unreleased_tag: str | None) -> str:
    # The venv's Scripts folder is not on PATH when the venv python is called directly.
    scripts = str(Path(sys.executable).parent)
    cliff = shutil.which("git-cliff", path=scripts) or shutil.which("git-cliff")
    if cliff is None:
        raise SystemExit("git-cliff is missing: install the dev extras")

    # In CI the tag already exists; locally, --tag previews notes for a version not tagged yet.
    args = ["--unreleased", "--tag", unreleased_tag] if unreleased_tag else ["--latest"]
    run = subprocess.run(
        [cliff, *args, "--strip", "header"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if run.returncode != 0:
        raise SystemExit(f"git-cliff failed:\n{run.stderr.strip()}")

    return run.stdout.strip()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)

    return digest.hexdigest()


def checksums(assets: list[Path]) -> list[tuple[str, str]]:
    return [(path.name, sha256(path)) for path in assets]


def notes(changes: str, sums: list[tuple[str, str]]) -> str:
    rows = "\n".join(f"| `{name}` | `{digest}` |" for name, digest in sums)
    exe = sums[0][0]

    return f"""{changes or "No user-facing changes."}

## Downloads

| File | SHA-256 |
| --- | --- |
{rows}

The same hashes are in `SHA256SUMS.txt`. To check a download in PowerShell:

```powershell
Get-FileHash .\\{exe} -Algorithm SHA256
```

Each file also has a build provenance attestation from GitHub Actions, which proves it was built
from this repository by the release workflow:

```powershell
gh attestation verify .\\{exe} --repo {REPO}
```
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="Write release notes and SHA256SUMS.txt.")
    ap.add_argument("assets", nargs="+", type=Path, help="files attached to the release")
    ap.add_argument("--out", type=Path, default=ROOT / "dist" / "release")
    ap.add_argument("--tag", help="preview the notes for a version that is not tagged yet")
    args = ap.parse_args()

    sums = checksums(args.assets)
    args.out.mkdir(parents=True, exist_ok=True)

    sums_text = "".join(f"{digest}  {name}\n" for name, digest in sums)
    (args.out / "SHA256SUMS.txt").write_text(sums_text, encoding="utf-8", newline="\n")
    (args.out / "notes.md").write_text(
        notes(changelog(args.tag), sums), encoding="utf-8", newline="\n"
    )

    print(sums_text, end="")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
