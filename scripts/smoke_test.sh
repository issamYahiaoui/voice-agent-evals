#!/usr/bin/env bash
# Smoke-test the deployed site. Fails loudly if any page is missing or wrong.
# The deploy job then drives the live playground in a browser (tests/playground/).
set -euo pipefail
url="${1:?usage: smoke_test.sh <base-url>}"
check() { # path expected-text
  local body
  body="$(curl -fsSL --retry 5 --retry-delay 5 --retry-all-errors "$url$1")" || { echo "FAIL: $url$1 did not return 200"; exit 1; }
  grep -q "$2" <<<"$body" || { echo "FAIL: $url$1 does not contain '$2'"; exit 1; }
  echo "ok: $url$1"
}
check / "Caller"
check /report.html "scenarios passed"
check /playground/ "Caller playground"
check /playground/manifest.json "voice_agent_evals-"
curl -fsSI "$url/walkthrough.mp4" | grep -qi "content-type: video/mp4" || { echo "FAIL: walkthrough.mp4"; exit 1; }
echo "ok: $url/walkthrough.mp4"
