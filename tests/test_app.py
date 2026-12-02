import json
import re
from pathlib import Path

import pytest

from adapter2_nano.app import console as ui
from adapter2_nano.app import i18n, tester
from adapter2_nano.device.xinput import Pad

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "adapter2_nano"

# Keys the code builds at runtime, which a plain search for t("...") cannot see.
DYNAMIC_KEYS = {
    *(f"{kind}.{part}" for kind in ("install", "restore") for part in ("title", "intro", "start")),
    *(f"step.{kind}" for kind in ("install", "restore")),
    *(f"adapter.{mode}" for mode in ("boot", "normal", "connected", "absent")),
    *(f"stage.{stage}" for stage in ("backup1", "backup2", "build", "erase", "write", "verify")),
    "stage.restart",
    "check.install",
    "check.restore",
}


def _locale(lang):
    return json.loads((PACKAGE / "locales" / f"{lang}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("lang", [lang for lang in i18n.SUPPORTED if lang != "en"])
def test_locales_have_the_same_keys(lang):
    assert set(_locale(lang)) == set(_locale("en"))


@pytest.mark.parametrize("lang", i18n.SUPPORTED)
def test_placeholders_match_english(lang):
    english = _locale("en")

    for key, text in _locale(lang).items():
        assert re.findall(r"\{\w+\}", text) == re.findall(r"\{\w+\}", english[key]), key


def test_padding_counts_wide_characters():
    assert ui.width("左摇杆") == 6
    assert ui.pad("左摇杆", 10) == "左摇杆    "
    assert ui.pad("Left", 6) == "Left  "


def test_every_key_the_code_uses_exists():
    source = "".join(path.read_text(encoding="utf-8") for path in PACKAGE.rglob("*.py"))
    used = set(re.findall(r'\b(?:t|lines)\("([a-z0-9_.]+)"', source)) | DYNAMIC_KEYS

    assert used - set(_locale("en")) == set()


@pytest.fixture
def english():
    i18n.use("en")


def test_panel_shows_pressed_buttons_triggers_and_count(english):
    pad = Pad(0, ("A",), 0, 255, (0, 0), (20000, 0))

    lines = tester.render(pad, {"A", "B"})
    text = "\n".join(lines)

    first_row = next(line for line in lines if line.strip().startswith("A"))
    assert first_row.split()[1] == "active"
    assert "RT               [####################] 255" in text
    assert f"Buttons registered: 2 of {len(tester.ALL_BUTTONS)}" in text
