# 16. Comparing a run with a baseline

Date: 2026-12-14 · Status: accepted

## Context

A reviewer looking at a change to a voice agent wants to know what moved: "turn 2 got 300 ms
slower", "the goodbye is worded differently". Assertions only answer whether a limit was
crossed. Before this, the only way to see a drift inside the limits was to open two HTML
reports side by side and compare numbers by eye.

## Decision

- `caller run --results PATH` writes a results file: schema version, commit, and per scenario
  its name, pass or fail, and per turn the index, reply latency and transcript. No audio and no
  assertions, so it stays small and readable in a diff. It is read back through a strict
  Pydantic model; an unknown field or another schema version is an error, not a guess.
- `caller run --baseline PATH` reads such a file before placing any call, so a bad path fails
  in milliseconds, then compares. The comparison is pure domain code: turns are matched by
  scenario name and turn index; latency counts as changed at or beyond
  `--latency-threshold` (100 ms by default) or when a reply appears or disappears; transcripts
  are compared after the same normalisation as `said` checks.
- Both reports show the comparison in place. The terminal report adds a `~` line under a
  changed turn with the latency delta or the earlier transcript, and a summary line at the
  end. The HTML report marks the turn with a `changed` state, shows the delta under the
  latency and the earlier transcript under the reply, and states the baseline commit and
  threshold under the summary.
- A change does not change the exit code. Limits belong in the scenario (`respond_within_ms`,
  `said`); the baseline shows movement inside them.

## Consequences

- One threshold for every turn. A threshold relative to the latency, or per scenario, can be
  added later without changing the file format.
- Inserting a turn in the middle of a scenario shifts the indexes after it, so those turns
  compare with the wrong earlier turn until the baseline is refreshed. Scenarios change rarely
  compared with agents, and the report shows the earlier transcript, which makes this visible.
- Loopback latencies are exact, so a baseline there is a strict regression check of the fake
  agent's script. With a real transport, latencies vary by tens of milliseconds between runs;
  keep the threshold above that noise.
