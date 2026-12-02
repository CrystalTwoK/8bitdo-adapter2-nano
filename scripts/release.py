import argparse
import datetime
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INIT = ROOT / "src" / "adapter2_nano" / "__init__.py"
CHANGELOG = ROOT / "CHANGELOG.md"
BRANCH = "main"

VERSION_LINE = re.compile(r'^__version__ = "([^"]+)"$', re.M)
CALVER = re.compile(r"^(\d{4})\.(\d{1,2})\.(\d+)$")


def git(*args: str, check: bool = True) -> str:
    run = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if check and run.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed:\n{run.stderr.strip()}")

    return run.stdout.strip()


def tool(name: str) -> str:
    # The venv's Scripts folder is not on PATH when the venv python is called directly.
    found = shutil.which(name, path=str(Path(sys.executable).parent)) or shutil.which(name)
    if found is None:
        raise SystemExit(f"{name} is missing: install the dev extras")

    return found


def current_version() -> str:
    return VERSION_LINE.search(INIT.read_text(encoding="utf-8")).group(1)


def next_version(current: str) -> str:
    """The next year.month.release: a new month starts again from 1."""
    today = datetime.date.today()
    match = CALVER.match(current)

    if match and (int(match[1]), int(match[2])) == (today.year, today.month):
        return f"{today.year}.{today.month}.{int(match[3]) + 1}"

    return f"{today.year}.{today.month}.1"


def ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        answer = input(f"{prompt}{suffix}: ").strip()
    except EOFError:
        answer = ""

    return answer or default


def confirm(prompt: str) -> bool:
    return ask(f"{prompt} (y/N)").lower() in ("y", "yes", "s", "si", "sì")


def check_repository(version: str) -> None:
    if git("branch", "--show-current") != BRANCH:
        raise SystemExit(f"Releases are made from {BRANCH}")

    if git("status", "--porcelain"):
        raise SystemExit("The working tree has uncommitted changes; commit or stash them first")

    tag = f"v{version}"
    if git("tag", "--list", tag):
        raise SystemExit(f"Tag {tag} already exists")

    git("fetch", "--tags", "origin")
    behind = git("rev-list", "--count", f"HEAD..origin/{BRANCH}", check=False)
    if behind not in ("", "0"):
        raise SystemExit(f"{BRANCH} is behind origin/{BRANCH}; pull first")


def run_checks() -> None:
    python = sys.executable
    steps = [
        [tool("ruff"), "format", "--check", "src", "tests", "scripts"],
        [tool("ruff"), "check", "src", "tests", "scripts"],
        [python, "scripts/assemble_patch.py", "--check"],
        [python, "-m", "pytest", "-q"],
    ]

    for step in steps:
        print("+", " ".join([Path(step[0]).name, *step[1:]]))
        if subprocess.run(step, cwd=ROOT).returncode != 0:
            raise SystemExit("Checks failed; nothing was changed")


def set_version(version: str) -> None:
    text = INIT.read_text(encoding="utf-8")
    updated = VERSION_LINE.sub(f'__version__ = "{version}"', text)
    INIT.write_text(updated, encoding="utf-8", newline="\n")


def restore(changelog_tracked: bool) -> None:
    git("checkout", "--", str(INIT))

    if changelog_tracked:
        git("checkout", "--", str(CHANGELOG))
    else:
        CHANGELOG.unlink(missing_ok=True)


def write_changelog(tag: str) -> str:
    cliff = tool("git-cliff")
    subprocess.run([cliff, "--tag", tag, "-o", str(CHANGELOG)], cwd=ROOT, check=True)

    section = subprocess.run(
        [cliff, "--tag", tag, "--unreleased", "--strip", "header"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )

    return section.stdout.strip()


def main() -> int:
    ap = argparse.ArgumentParser(description="Bump the version, write the changelog, tag, push.")
    ap.add_argument("--version", help="year.month.release; asked interactively when omitted")
    ap.add_argument("--skip-checks", action="store_true", help="skip lint and tests")
    ap.add_argument("--no-push", action="store_true", help="commit and tag locally only")
    args = ap.parse_args()

    current = current_version()
    # A version that was set but never tagged is still the one to release.
    default = next_version(current) if git("tag", "--list", f"v{current}") else current
    version = args.version or ask(f"Version (current {current})", default)
    if not CALVER.match(version):
        raise SystemExit(f"{version} is not year.month.release, for example 2026.12.1")

    tag = f"v{version}"
    check_repository(version)
    if not args.skip_checks:
        run_checks()

    changelog_tracked = bool(git("ls-files", CHANGELOG.name))
    set_version(version)
    section = write_changelog(tag)

    print(f"\n{section or 'No user-facing changes since the last release.'}\n")
    if not confirm(f"Commit and tag {tag} with this changelog?"):
        restore(changelog_tracked)
        print("Cancelled; version and changelog restored")
        return 1

    git("add", str(INIT), str(CHANGELOG))
    git("commit", "-m", f"chore(release): {version}")
    git("tag", "-a", tag, "-m", tag)
    print(f"Committed and tagged {tag}")

    if args.no_push or not confirm(f"Push {BRANCH} and {tag} to origin? This starts the release"):
        print(f"Not pushed. When ready: git push origin {BRANCH} {tag}")
        return 0

    git("push", "origin", BRANCH)
    git("push", "origin", tag)
    print(f"Pushed. The release workflow is building {tag}.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
