# 5. One self-contained HTML report, plus a terminal report

Date: 2026-12-01 · Status: accepted

## Context

A failed voice test is hard to understand from text alone; you need to hear the call.

## Decision

The HTML report is one file with no network access: a Jinja2 template with autoescaping,
inline CSS and a few lines of JavaScript. Each scenario embeds the call as an 8 kHz stereo WAV
(caller left, agent right) as a data URI, a timeline of speech segments with latency labels
and tool-call markers, a per-turn table, and every assertion with failures highlighted.
Clicking the timeline or a turn seeks the audio. Transcripts use `dir="auto"` for Arabic.

The terminal report prints one block per scenario and one line per turn.

## Consequences

Reports can be uploaded as CI artifacts and opened anywhere. Audio makes them large (about
1 MB per 20 s of call), which is acceptable for tens of scenarios; for larger suites see
[ADR 17](0017-report-folders.md), which writes the audio as separate files.
