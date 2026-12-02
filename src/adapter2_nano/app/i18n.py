import ctypes
import json
import locale
import os
from importlib import resources

SUPPORTED = ("en", "it", "zh")

# Primary language IDs from Windows LANGIDs (the low 10 bits).
WINDOWS_LANGUAGES = {0x10: "it", 0x04: "zh"}

_strings: dict[str, str] = {}
_fallback: dict[str, str] = {}


def _load(lang: str) -> dict[str, str]:
    path = resources.files("adapter2_nano").joinpath("locales", f"{lang}.json")
    return json.loads(path.read_text(encoding="utf-8"))


def system_language() -> str:
    if os.name == "nt":
        primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
        return WINDOWS_LANGUAGES.get(primary, "en")

    code = (locale.getlocale()[0] or "en")[:2].lower()

    return code if code in SUPPORTED else "en"


def use(lang: str | None) -> str:
    global _strings, _fallback

    lang = lang if lang in SUPPORTED else system_language()
    _fallback = _load("en")
    _strings = _load(lang)

    return lang


def t(key: str, **values) -> str:
    """The string for key in the active language, falling back to English, then to the key."""
    text = _strings.get(key) or _fallback.get(key) or key
    return text.format(**values) if values else text


def lines(key: str) -> list[str]:
    return t(key).split("\n")
