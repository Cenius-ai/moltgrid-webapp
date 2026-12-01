"""Guards the committed design direction: palette tokens and the font pair.

`theme.css` is the written source of truth; `moltdgrid.py` mirrors it in the
DESIGN mapping and reads those tokens for its ANSI verdict colours. These tests
fail if either copy drifts or the tokens stop being consumed.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import moltdgrid  # noqa: E402

THEME_CSS = ROOT / "theme.css"

COMMITTED_PALETTE = {
    "card": "#1c1514",
    "ring": "#f16935",
    "muted": "#27201e",
    "accent": "#f16935",
    "border": "#342c2a",
    "primary": "#f16935",
    "on-accent": "#111111",
    "secondary": "#27201e",
    "background": "#110a09",
    "foreground": "#f5eeed",
    "on-primary": "#111111",
    "destructive": "#c9302d",
    "on-secondary": "#f5eeed",
    "on-destructive": "#ffffff",
    "card-foreground": "#f5eeed",
    "muted-foreground": "#a69c9a",
}

FONT_IMPORT = (
    "@import url('https://fonts.googleapis.com/css2?family=Rajdhani:wght@400;600;700"
    "&family=Chakra+Petch:wght@400;500;700&display=swap');"
)


def test_palette_tokens_are_committed_verbatim() -> None:
    assert moltdgrid.DESIGN["palette"] == COMMITTED_PALETTE
    assert moltdgrid.DESIGN["accent_oklch"] == "oklch(0.68 0.18 40)"


def test_committed_font_pair_is_declared() -> None:
    fonts = moltdgrid.DESIGN["fonts"]
    assert fonts["heading"] == "'Rajdhani', sans-serif"
    assert fonts["body"] == "'Chakra Petch', sans-serif"
    assert fonts["import"] == FONT_IMPORT


def test_theme_css_declares_every_token() -> None:
    css = THEME_CSS.read_text(encoding="utf-8")
    assert ":root {" in css
    for name, value in COMMITTED_PALETTE.items():
        assert f"--{name}: {value};" in css, name
    assert "--accent-oklch: oklch(0.68 0.18 40);" in css


def test_theme_css_binds_the_committed_fonts() -> None:
    css = THEME_CSS.read_text(encoding="utf-8")
    assert FONT_IMPORT in css
    assert "--font-heading: 'Rajdhani', sans-serif;" in css
    assert "--font-body: 'Chakra Petch', sans-serif;" in css
    assert "font-family: var(--font-heading);" in css
    assert "font-family: var(--font-body);" in css
    heading = re.search(r"--font-heading: ([^;]+);", css)
    body = re.search(r"--font-body: ([^;]+);", css)
    assert heading is not None and body is not None
    for banned in ("Inter", "Roboto", "Arial", "system-ui"):
        assert banned not in heading.group(1), banned
        assert banned not in body.group(1), banned


def test_theme_css_braces_are_balanced() -> None:
    css = THEME_CSS.read_text(encoding="utf-8")
    assert css.count("{") == css.count("}")
    assert css.count("{") >= 1


def test_ansi_fragments_are_derived_from_the_tokens() -> None:
    assert moltdgrid.ansi_from_hex("#f16935") == "38;2;241;105;53"
    assert moltdgrid.ansi_from_hex("#c9302d") == "38;2;201;48;45"
    assert moltdgrid.PALETTE["accent"] == moltdgrid.ansi_from_hex(
        moltdgrid.DESIGN["palette"]["accent"]
    )
    assert moltdgrid.PALETTE["destructive"] == moltdgrid.ansi_from_hex(
        moltdgrid.DESIGN["palette"]["destructive"]
    )


def test_verdict_markers_consume_the_accent_token(monkeypatch, capsys) -> None:
    monkeypatch.setattr(moltdgrid, "use_colour", lambda stream: True)
    sys.stdout.write(moltdgrid.paint("DUE today", "accent"))
    sys.stdout.write(moltdgrid.paint("DRY", "destructive"))
    out = capsys.readouterr().out
    assert f"\x1b[{moltdgrid.PALETTE['accent']}mDUE today\x1b[0m" in out
    assert f"\x1b[{moltdgrid.PALETTE['destructive']}mDRY\x1b[0m" in out
