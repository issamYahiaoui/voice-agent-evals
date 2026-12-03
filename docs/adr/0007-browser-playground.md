# 7. A browser playground that runs the package under Pyodide

Date: 2026-12-03 · Status: accepted

## Context

People should be able to try Caller without cloning it, installing uv or running a server, and
what they try must be the library itself, not a JavaScript imitation of it. The site is static
files on Cloudflare; there is no backend to run Python, and adding one for a demo would mean a
public endpoint to rate-limit and keep alive.

## Decision

The playground (`site/playground/`) loads the project's own wheel into
[Pyodide](https://pyodide.org) 314.0.8 in a Web Worker and calls
`voice_agent_evals.playground.run_yaml`, a thin entry point like the CLI: it saves the
visitor's YAML next to the bundled fixtures, loads it with the normal loader, runs it with the
normal runner on the loopback transport, and returns the assertions, turns, terminal report and
HTML report as JSON.

- Pyodide and the compiled dependencies it ships (pydantic-core, PyYAML, MarkupSafe) come from
  the Pyodide CDN at a pinned version. `make site` builds our wheel and bundles the two
  pure-Python dependencies Pyodide does not ship (pydantic-settings, python-dotenv), at the
  versions in `uv.lock`, into the site.
- The worker keeps the page responsive and is terminated if a run takes longer than 30 s.
- Only loopback runs: a browser cannot join a LiveKit room or a Pipecat websocket on the
  visitor's behalf without credentials, so the page says plainly that the agent is the scripted
  fake and that no real agent, speech model or LLM is called.
- Nothing typed leaves the page: no endpoint, no storage, no analytics.

## Consequences

The first visit downloads about 13 MB (most of it the Python runtime, cached afterwards) and a
scenario then runs in under a second. The playground uses whatever pydantic Pyodide ships
(2.12 at 314.0.8), older than the lock file's; the Python tests run the same entry point on
CPython and a Playwright test drives the built page in CI and after each deploy, so a break
on either side shows up. Upgrading Pyodide is a one-line change in `scripts/build_site.py`.
