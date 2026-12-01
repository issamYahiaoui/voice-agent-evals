"""Assemble the static site in site/dist: page, demo, walkthrough, latest report, assets."""

from __future__ import annotations

import datetime as dt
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
}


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
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    commit = subprocess.check_output(
        ["git", "rev-parse", "--short=12", "HEAD"], cwd=ROOT, text=True
    ).strip()
    page = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    page = page.replace("{{VERSION}}", version).replace("{{COMMIT}}", commit)
    page = page.replace("{{DATE}}", dt.datetime.now(dt.UTC).strftime("%Y-%m-%d"))
    (DIST / "index.html").write_text(page, encoding="utf-8")
    print(f"site built in {DIST.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
