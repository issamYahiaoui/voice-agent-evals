"""The site, the playground and the HTML report share one black and white stylesheet."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
TEMPLATES = ROOT / "src" / "voice_agent_evals" / "adapters" / "templates"
THEME_BUTTON = '<button class="theme" type="button" aria-label="Light theme"></button>'
HEX = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
FUNCTIONAL = re.compile(r"\b(?:rgba?|hsla?)\(([^)]*)\)")
PAGES = [SITE / "index.html", SITE / "404.html", SITE / "playground" / "index.html"]


def _styles() -> list[Path]:
    return [
        *sorted(SITE.rglob("*.css")),
        *PAGES,
        TEMPLATES / "report.html.j2",
    ]


# The one accent the shared design system allows; every other colour stays grey.
ACCENT = {"a78bfa", "c4b5fd", "6d28d9", "5b21b6"}


def _is_grey(hex_value: str) -> bool:
    if len(hex_value) == 3:
        hex_value = "".join(c * 2 for c in hex_value)
    r, g, b = (hex_value[i : i + 2].lower() for i in (0, 2, 4))
    return r == g == b


def test_the_report_ships_the_same_stylesheet_and_script_as_the_site() -> None:
    for name in ("ink.css", "ink.js"):
        assert (TEMPLATES / name).read_bytes() == (SITE / name).read_bytes(), name


def test_the_fonts_and_their_licence_are_served_by_the_site() -> None:
    fonts = SITE / "fonts"
    assert (fonts / "OFL.txt").is_file()
    assert len(list(fonts.glob("*.woff2"))) == 5


def test_no_colour_with_a_hue_is_left_in_any_stylesheet() -> None:
    for path in _styles():
        text = path.read_text(encoding="utf-8")
        hued = [
            m.group(0)
            for m in HEX.finditer(text)
            if not _is_grey(m.group(1)) and m.group(1).lower() not in ACCENT
        ]
        assert not hued, f"{path.relative_to(ROOT)} has colours with a hue: {hued}"
        assert not FUNCTIONAL.search(text), f"{path.relative_to(ROOT)} uses rgb()/hsl() colours"


def test_every_page_loads_the_design_and_the_header_in_order() -> None:
    for page in [*PAGES, TEMPLATES / "report.html.j2"]:
        html = page.read_text(encoding="utf-8")
        assert "ink.css" in html or "ink_css" in html, page
        assert "ink.js" in html or "ink_js" in html, page
        assert 'data-theme="dark"' not in html, page
        header = html[html.index('<header class="top">') : html.index("</header>")]
        brand = header.index('class="brand"')
        projects = header.index("https://agent-stack.mr-issam-yahiaoui.workers.dev")
        github = header.index("https://github.com/issamYahiaoui/voice-agent-evals")
        theme = header.index(THEME_BUTTON)
        assert brand < projects < github < theme, page


def test_no_bare_pre_outside_a_block() -> None:
    for page in PAGES:
        html = page.read_text(encoding="utf-8")
        for match in re.finditer(r"<pre\b", html):
            opened = html.rfind('<figure class="block', 0, match.start())
            assert opened != -1, page
            assert html.rfind("</figure>", opened, match.start()) == -1, page
