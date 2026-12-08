#!/usr/bin/env bash
# Regenerate the caller audio fixtures. Run once when adding a fixture, then commit the WAVs.
# Fixtures are never synthesised at test time. Needs espeak-ng and ffmpeg.
set -euo pipefail
out="$(dirname "$0")/../fixtures/audio"
mkdir -p "$out"

say() { # voice file text
  local tmp
  tmp="$(mktemp --suffix=.wav)"
  espeak-ng -v "$1" -s 150 -w "$tmp" "$3"
  ffmpeg -loglevel error -y -i "$tmp" -ac 1 -ar 16000 -sample_fmt s16 -bitexact "$out/$2"
  rm -f "$tmp"
}

say en-us en_order_status.wav "Hi, I am calling about order forty two. Where is it?"
say en-us en_change_address.wav "Sorry, wait. Can I change the delivery address?"
say en-us en_thanks.wav "Great, thank you. Bye."
say en-us en_mm_hm.wav "Mm hm."
say ar ar_order_status.wav "مرحبا، أين طلبي رقم اثنين وأربعين؟"
say ar ar_thanks.wav "شكرا جزيلا، مع السلامة."
