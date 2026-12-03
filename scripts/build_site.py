"""Assemble the static site in site/dist: page, stylesheet and fonts, demo, walkthrough, latest
report, playground."""

from __future__ import annotations

import datetime as dt
import html
import json
import shutil
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "site" / "dist"
COPY = {
    "assets/demo.gif": "demo.gif",
    "assets/demo-still.png": "demo-still.png",
    "assets/logo-light.svg": "logo-light.svg",
    "assets/social.png": "social.png",
    "docs/walkthrough.mp4": "walkthrough.mp4",
    "out/report.html": "report.html",
    "site/404.html": "404.html",
    "site/ink.css": "ink.css",
    "site/ink.js": "ink.js",
    "site/site.css": "site.css",
    "site/theme.js": "theme.js",
}

PYODIDE_VERSION = "314.0.8"
PYODIDE_URL = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/"
PYODIDE_PACKAGES = ["pydantic", "pyyaml", "jinja2", "httpx"]
"""Runtime dependencies Pyodide ships prebuilt (pydantic-core, PyYAML and MarkupSafe are
compiled extensions). The pure-Python ones it does not ship are bundled as wheels."""
BUNDLED_WHEELS = ["pydantic-settings", "python-dotenv"]
PRESETS = [
    (
        "order-status",
        "Order status",
        "Tool call, said, latency",
        "scenarios/order_status.call.yaml",
    ),
    ("barge-in", "Barge-in", "Caller cuts the agent off", "scenarios/barge_in.call.yaml"),
    ("arabic", "Arabic caller", "Same call in Arabic", "scenarios/arabic_order_status.call.yaml"),
    (
        "talks-over",
        "Agent talks over",
        "A failing barge-in",
        "demo/failing_barge_in.call.yaml",
    ),
]


def _locked_version(package: str) -> str:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    for entry in lock["package"]:
        if entry["name"] == package:
            return str(entry["version"])
    raise SystemExit(f"{package} is not in uv.lock")


def _wheels(target: Path) -> list[str]:
    """The project's own wheel plus the pure-Python dependencies Pyodide lacks, at the
    versions pinned in uv.lock."""
    target.mkdir(parents=True)
    subprocess.run(["uv", "build", "--wheel", "--out-dir", str(target), "-q"], cwd=ROOT, check=True)
    pins = [f"{name}=={_locked_version(name)}" for name in BUNDLED_WHEELS]
    subprocess.run(
        [
            *("uvx", "--from", "pip", "pip", "download", "-q", "--no-deps"),
            *("--only-binary=:all:", "--dest", str(target), *pins),
        ],
        cwd=ROOT,
        check=True,
    )
    (target / ".gitignore").unlink(missing_ok=True)  # written by `uv build`
    return sorted(p.name for p in target.glob("*.whl"))


def build_playground(version: str, commit: str) -> None:
    out = DIST / "playground"
    shutil.copytree(ROOT / "site" / "playground", out)
    fixtures = out / "fixtures" / "audio"
    shutil.copytree(ROOT / "fixtures" / "audio", fixtures)
    (out / "presets").mkdir()
    presets: list[dict[str, str]] = []
    for preset_id, title, summary, source in PRESETS:
        file = f"{preset_id}.call.yaml"
        shutil.copy(ROOT / source, out / "presets" / file)
        presets.append({"id": preset_id, "title": title, "summary": summary, "file": file})
    manifest = {
        "version": version,
        "commit": commit,
        "pyodide_url": PYODIDE_URL,
        "packages": PYODIDE_PACKAGES,
        "wheels": _wheels(out / "wheels"),
        "fixtures": sorted(p.name for p in fixtures.glob("*.wav")),
        "presets": presets,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def _example_scenario() -> str:
    """The order-status scenario as shown on the home page: the file up to its fake agent."""
    text = (ROOT / "scenarios" / "order_status.call.yaml").read_text(encoding="utf-8")
    return text.split("# The scripted fake agent", 1)[0].rstrip()


def main() -> None:
    shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir(parents=True)
    for source, target in COPY.items():
        path = ROOT / source
        if not path.exists():
            raise SystemExit(
                f"missing {source}: run `make report` (and `make demo walkthrough`) first"
            )
        shutil.copy(path, DIST / target)
    shutil.copytree(ROOT / "site" / "fonts", DIST / "fonts")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    commit = subprocess.check_output(
        ["git", "rev-parse", "--short=12", "HEAD"], cwd=ROOT, text=True
    ).strip()
    page = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    page = page.replace("{{VERSION}}", version).replace("{{COMMIT}}", commit)
    page = page.replace("{{DATE}}", dt.datetime.now(dt.UTC).strftime("%Y-%m-%d"))
    page = page.replace("{{SCENARIO}}", html.escape(_example_scenario(), quote=False))
    (DIST / "index.html").write_text(page, encoding="utf-8")
    build_playground(version, commit)
    print(f"site built in {DIST.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
