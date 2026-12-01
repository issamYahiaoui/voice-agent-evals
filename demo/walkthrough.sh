#!/usr/bin/env bash
# Regenerates docs/walkthrough.mp4 (about 90 s, captioned). Needs uv, node with playwright
# (chromium) and ffmpeg. CI runs this on release.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p out docs
uv run caller run scenarios --transport loopback --report out/report.html > out/run.txt
uv run caller run demo/failing_barge_in.call.yaml --transport loopback --report out/failing.html \
  > out/failing.txt || true
rm -rf out/video
node demo/walkthrough.mjs
ffmpeg -loglevel error -y -i out/video/*.webm -c:v libx264 -pix_fmt yuv420p -crf 30 -preset slow \
  -movflags +faststart -an docs/walkthrough.mp4
echo "wrote docs/walkthrough.mp4"
