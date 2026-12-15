# 17. Report folders for large suites

Date: 2026-12-15 · Status: accepted

## Context

The single-file report embeds each call as a base64 WAV, about 1 MB per 20 s of call. Fifty
20-second scenarios make a 40 MB HTML file: slow to open, slow to upload as a CI artifact, and
the browser decodes every call before it can show the page.

## Decision

`--report-dir DIR` (and `--caller-report-dir` in the pytest plugin) renders the same template
with each `<audio>` element pointing at `audio/NN-<scenario>.wav` instead of a data URI, and
writes those files beside `index.html`. Only the audio source changes; the timeline, seeking,
transcripts and assertions are identical to the single-file report.

File names start with the scenario's position, so two scenarios with the same name never
collide, and the name is reduced to letters, digits, `-` and `_` so it is safe on every file
system and in a URL.

The audio stays 8 kHz stereo WAV rather than Opus. Opus would be about ten times smaller, but
encoding it needs `ffmpeg` or a native library on every machine that writes a report, and the
point of the folder is to keep audio out of the HTML, which WAV already does.

## Consequences

A 50-scenario folder report is about 320 KB of HTML, against 41 MB as one file. The folder
has to be kept together: opening `index.html` without `audio/` shows the page without sound.
The single-file report stays the default because one file is easier to share for small
suites. Opus remains a possible later option if folder sizes become a problem.
