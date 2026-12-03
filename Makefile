# Everything a contributor or CI runs. `make help` lists targets.
.PHONY: help dev install lint format typecheck test test-cov report stats stats-check bench demo walkthrough site playground-test fixtures clean

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  %-12s %s\n", $$1, $$2}'

install: ## install Python and tooling dependencies
	uv sync --all-extras --all-groups
	pnpm install --frozen-lockfile

dev: install ## install, then run the bundled scenarios on loopback with an HTML report
	uv run caller run scenarios --transport loopback --report out/report.html

lint: ## ruff lint and format check
	uv run ruff check .
	uv run ruff format --check .

format: ## apply ruff formatting
	uv run ruff format .
	uv run ruff check --fix .

typecheck: ## pyright strict
	uv run pyright

test: ## the test suite (no keys, no servers needed)
	uv run pytest

test-cov: ## tests with coverage, writes coverage.xml
	uv run coverage run -m pytest
	uv run coverage report
	uv run coverage xml

report: ## HTML report of the bundled scenarios on loopback
	uv run caller run scenarios --transport loopback --report out/report.html

stats: ## regenerate the "By the numbers" table in README.md
	uv run python scripts/stats.py --write

stats-check: ## fail if the README table is out of date
	uv run python scripts/stats.py --check

bench: ## latency-measurement benchmark, writes bench/results.json
	uv run python scripts/bench.py

demo: ## regenerate assets/demo.gif from demo/demo.tape (needs vhs, ttyd, ffmpeg)
	vhs demo/demo.tape
	ffmpeg -loglevel error -y -sseof -2 -i assets/demo.mp4 -frames:v 1 assets/demo-still.png

walkthrough: ## regenerate docs/walkthrough.mp4 (needs playwright chromium and ffmpeg)
	./demo/walkthrough.sh

site: report ## build the static site for Cloudflare into site/dist
	uv run python scripts/build_site.py

playground-test: site ## browser test of the playground in site/dist (needs playwright chromium)
	node --test tests/playground/playground.test.mjs

fixtures: ## regenerate caller audio fixtures (needs espeak-ng and ffmpeg)
	./scripts/make_fixtures.sh

clean:
	rm -rf out site/dist .pytest_cache .ruff_cache coverage.xml
