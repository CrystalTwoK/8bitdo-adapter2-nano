import os
import sys
import threading
import time
import unicodedata

_color = False
_live = False

# Windows Terminal and other modern terminals render these; the legacy console gets ASCII.
_FANCY = {"spin": "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏", "ok": "✓", "fail": "✗", "warn": "!", "full": "█", "empty": "░"}
_PLAIN = {"spin": "|/-\\", "ok": "OK", "fail": "x", "warn": "!", "full": "#", "empty": "."}
_glyph = _PLAIN


def init() -> None:
    global _color, _live, _glyph

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    if os.name == "nt":
        os.system("")  # turns on ANSI escape handling in the Windows console

    _live = sys.stdout.isatty()
    _color = _live and "NO_COLOR" not in os.environ

    modern = os.name != "nt" or "WT_SESSION" in os.environ or "TERM_PROGRAM" in os.environ
    _glyph = _FANCY if modern else _PLAIN


def _paint(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _color else text


def green(text: str) -> str:
    return _paint("32", text)


def red(text: str) -> str:
    return _paint("31", text)


def yellow(text: str) -> str:
    return _paint("33", text)


def cyan(text: str) -> str:
    return _paint("36", text)


def faint(text: str) -> str:
    return _paint("90", text)


def bold(text: str) -> str:
    return _paint("1", text)


def elapsed(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f}s" if seconds >= 10 else f"{seconds:.1f}s"

    minutes, rest = divmod(int(seconds), 60)

    return f"{minutes}m {rest:02d}s"


def width(text: str) -> int:
    """Columns the text takes in a terminal: CJK characters take two."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def pad(text: str, columns: int) -> str:
    return text + " " * max(columns - width(text), 0)


def meter(done: int, total: int, width: int, paint=None) -> str:
    filled = width * done // max(total, 1)
    return (paint or cyan)(_glyph["full"] * filled) + faint(_glyph["empty"] * (width - filled))


def _write_line(text: str, end: str = "") -> None:
    sys.stdout.write("\r\033[2K" + text + end if _live else text + end)
    sys.stdout.flush()


def clear() -> None:
    if _live:
        sys.stdout.write("\033[2J\033[3J\033[H")
        sys.stdout.flush()


def title(text: str) -> None:
    print()
    print(bold(text))
    print(faint("─" * len(text) if _glyph is _FANCY else "-" * len(text)))


def screen(text: str, subtitle: str = "") -> None:
    """Starts a new screen: clears the console and draws its title."""
    clear()
    title(text)

    if subtitle:
        print(faint(subtitle))


class Flow:
    """A multi-step procedure where every step gets a clean screen with a step tracker."""

    PAUSE = 0.8

    def __init__(self, title: str, steps: list[str]):
        self.title = title
        self.steps = steps
        self.current = -1

    def enter(self, index: int, pause: bool = True) -> None:
        # Leave the previous step's last line on screen long enough to be read.
        if pause and self.current >= 0 and _live:
            time.sleep(self.PAUSE)

        self.current = index
        screen(self.title)
        print()

        for i, name in enumerate(self.steps):
            if i < index:
                print(f"  {green(_glyph['ok'])} {faint(name)}")
            elif i == index:
                print(cyan(f"  {'❯' if _glyph is _FANCY else '>'} ") + bold(name))
            else:
                print(faint(f"  · {name}"))

        print()


def say(text: str = "") -> None:
    print(text)


def ok(text: str) -> None:
    print(green(f"{_glyph['ok']} {text}"))


def warn(text: str) -> None:
    print(yellow(f"{_glyph['warn']} {text}"))


def error(text: str) -> None:
    print(red(f"{_glyph['fail']} {text}"))


def dim(text: str) -> None:
    print(faint(text))


def steps(lines: list[str]) -> None:
    for n, line in enumerate(lines, 1):
        print(f"  {cyan(str(n) + '.')} {line}")


def ask(prompt: str) -> str:
    try:
        return input(bold(prompt) + " ").strip()
    except EOFError:
        return ""


UP, DOWN, ENTER, ESCAPE = "up", "down", "enter", "escape"


def read_key() -> str:
    """One key press: UP, DOWN, ENTER, ESCAPE, or the character typed."""
    import msvcrt

    key = msvcrt.getwch()

    if key in ("\x00", "\xe0"):
        return {"H": UP, "P": DOWN, "K": UP, "M": DOWN}.get(msvcrt.getwch(), "")
    if key in ("\r", "\n"):
        return ENTER
    if key == "\x1b":
        return ESCAPE
    if key == "\x03":
        raise KeyboardInterrupt

    return key


def poll_key() -> str | None:
    """The next key press if one is waiting, without blocking."""
    if not _keys_available():
        return None

    import msvcrt

    return read_key() if msvcrt.kbhit() else None


def _keys_available() -> bool:
    if not _live:
        return False

    try:
        import msvcrt  # noqa: F401
    except ImportError:
        return False

    return True


def _select_typed(options: list[str], prompt: str) -> int | None:
    for n, option in enumerate(options, 1):
        print(f"  {cyan(str(n) + ')')} {option}")

    while True:
        answer = ask(prompt)
        if not answer:
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return int(answer) - 1


def select(options: list[str], hint: str, default: int = 0) -> int | None:
    """Arrow-key menu. Returns the chosen index, or None for Esc.

    Number keys pick an option directly. Without a keyboard console it falls back to typing.
    """
    if not _keys_available():
        return _select_typed(options, ">")

    panel = Panel()
    current = default
    sys.stdout.write("\033[?25l")

    try:
        while True:
            lines = []
            for i, option in enumerate(options):
                if i == current:
                    lines.append(cyan(f"  ❯ {option}" if _glyph is _FANCY else f"  > {option}"))
                else:
                    lines.append(f"    {option}")
            lines.append(faint("  " + hint))
            panel.draw(lines)

            key = read_key()
            if key == UP:
                current = (current - 1) % len(options)
            elif key == DOWN:
                current = (current + 1) % len(options)
            elif key == ENTER:
                break
            elif key == ESCAPE:
                current = None
                break
            elif key.isdigit() and 1 <= int(key) <= len(options):
                current = int(key) - 1
                break
    finally:
        sys.stdout.write("\033[?25h")

    panel.draw(
        [f"  {green(_glyph['ok'])} {options[current]}" if current is not None else ""]
        + [""] * (len(options))
    )
    sys.stdout.write(f"\033[{len(options)}F")
    sys.stdout.flush()

    return current


def confirm(prompt: str, yes: str, no: str, hint: str) -> bool:
    print(bold(prompt))
    return select([yes, no], hint, default=1) == 0


def wait_key(prompt: str) -> None:
    print(faint(prompt))

    if _keys_available():
        read_key()
    else:
        ask("")


class Status:
    """An animated spinner with elapsed time, for work that has no measurable progress.

    Use as a context manager. It ends with a check mark, or a cross if the block raised.
    """

    def __init__(self, text: str):
        self.text = text
        self.final: str | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._started = 0.0

    def __enter__(self) -> "Status":
        self._started = time.monotonic()

        if _live:
            self._thread = threading.Thread(target=self._spin, daemon=True)
            self._thread.start()
        else:
            print(f"  {self.text}")

        return self

    def __exit__(self, kind, exc, tb) -> None:
        self.stop(success=kind is None)

    def _spin(self) -> None:
        frames = _glyph["spin"]
        n = 0

        while not self._stop.wait(0.08):
            with self._lock:
                seconds = elapsed(time.monotonic() - self._started)
                _write_line(
                    f"  {cyan(frames[n % len(frames)])} {self.text} {faint(f'({seconds})')}"
                )
            n += 1

    def update(self, text: str) -> None:
        with self._lock:
            self.text = text

    def note(self, text: str) -> None:
        """Prints a warning above the spinner without stopping it."""
        with self._lock:
            _write_line(yellow(f"  {_glyph['warn']} {text}"), "\n")

    def stop(self, success: bool = True) -> None:
        if self._stop.is_set():
            return

        self._stop.set()
        if self._thread:
            self._thread.join()

        seconds = faint(f"({elapsed(time.monotonic() - self._started)})")
        text = self.final or self.text
        mark = green(_glyph["ok"]) if success else red(_glyph["fail"])
        _write_line(f"  {mark} {text} {seconds}", "\n")


class Progress:
    """Reports installer stages: a bar for measured work, a spinner when total is 0."""

    WIDTH = 28

    def __init__(self, labels: dict[str, str]):
        self.labels = labels
        self._stage: str | None = None
        self._started = 0.0
        self._drawn = 0.0
        self._status: Status | None = None

    def __call__(self, stage: str, done: int, total: int) -> None:
        if stage != self._stage:
            self.close()
            self._stage = stage
            self._started = time.monotonic()

            if total == 0:
                self._status = Status(self.labels.get(stage, stage)).__enter__()
                return

        if self._status:
            if done >= total > 0:
                self.close()
            return

        self._bar(done, total)

    def _bar(self, done: int, total: int) -> None:
        now = time.monotonic()
        finished = done >= total

        if not finished and now - self._drawn < 0.05:
            return
        self._drawn = now

        label = self.labels.get(self._stage, self._stage)
        seconds = faint(f"({elapsed(now - self._started)})")

        if finished:
            _write_line(f"  {green(_glyph['ok'])} {label} {seconds}", "\n")
            self._stage = None
            return

        bar = meter(done, total, self.WIDTH)
        percent = 100 * done // max(total, 1)
        frame = _glyph["spin"][int(now * 12) % len(_glyph["spin"])]

        if _live:
            _write_line(f"  {cyan(frame)} {pad(label, 26)} {bar} {percent:3d}% {seconds}")

    def close(self, success: bool = True) -> None:
        """Ends the current stage; call with success=False when the work failed midway."""
        if self._status:
            self._status.stop(success)
            self._status = None
        elif self._stage and not success:
            label = self.labels.get(self._stage, self._stage)
            _write_line(f"  {red(_glyph['fail'])} {label}", "\n")

        self._stage = None


class Panel:
    """A block of lines redrawn in place, for live views."""

    def __init__(self):
        self.height = 0

    def draw(self, lines: list[str]) -> None:
        if self.height and _live:
            sys.stdout.write(f"\033[{self.height}F")

        for line in lines:
            sys.stdout.write(("\033[2K" if _live else "") + line + "\n")

        self.height = len(lines)
        sys.stdout.flush()
