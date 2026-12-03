"""The site, the playground and the HTML report share one black and white stylesheet."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
PACKAGED_CSS = ROOT / "src" / "voice_agent_evals" / "adapters" / "templates" / "ink.css"
HEX = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
FUNCTIONAL = re.compile(r"\b(?:rgba?|hsla?)\(([^)]*)\)")
PAGES = [SITE / "index.html", SITE / "404.html", SITE / "playground" / "index.html"]


def _styles() -> list[Path]:
    return [
        *sorted(SITE.rglob("*.css")),
        *PAGES,
        ROOT / "src" / "voice_agent_evals" / "adapters" / "templates" / "report.html.j2",
    ]


def _is_grey(hex_value: str) -> bool:
    if len(hex_value) == 3:
        hex_value = "".join(c * 2 for c in hex_value)
    r, g, b = (hex_value[i : i + 2].lower() for i in (0, 2, 4))
    return r == g == b


def test_the_report_ships_the_same_stylesheet_as_the_site() -> None:
    assert PACKAGED_CSS.read_bytes() == (SITE / "ink.css").read_bytes()


def test_the_fonts_and_their_licence_are_served_by_the_site() -> None:
    fonts = SITE / "fonts"
    assert (fonts / "OFL.txt").is_file()
    assert len(list(fonts.glob("*.woff2"))) == 5


def test_no_colour_with_a_hue_is_left_in_any_stylesheet() -> None:
    for path in _styles():
        text = path.read_text(encoding="utf-8")
        hued = [m.group(0) for m in HEX.finditer(text) if not _is_grey(m.group(1))]
        assert not hued, f"{path.relative_to(ROOT)} has colours with a hue: {hued}"
        assert not FUNCTIONAL.search(text), f"{path.relative_to(ROOT)} uses rgb()/hsl() colours"


def test_every_page_loads_the_stylesheet_the_theme_switch_and_the_header() -> None:
    for page in PAGES:
        html = page.read_text(encoding="utf-8")
        assert "ink.css" in html, page
        assert "theme.js" in html, page
        assert "data-theme-toggle" in html, page
        assert "https://github.com/issamYahiaoui/voice-agent-evals" in html, page
        assert "https://agent-stack.mr-issam-yahiaoui.workers.dev" in html, page
        assert 'data-theme="dark"' not in html, page
