#!/usr/bin/env bash
# Make sure the newest tag has a GitHub Release, and say whether this run released.
#
# semantic-release pushes the release commit and tag before it pushes its git note and
# creates the GitHub Release. If one of those last two steps fails (v0.1.0 lost its note
# push), the tag exists but has no Release, and a rerun sees nothing new to release. This
# script creates the missing Release from the tag's CHANGELOG.md section, so the release and
# deploy can still finish. It fails when semantic-release failed before it tagged anything.
#
# usage: ensure_release.sh <semantic-release outcome: success|failure>
set -euo pipefail
outcome="${1:?usage: ensure_release.sh <success|failure>}"

tag="$(git tag -l 'v*' --sort=-v:refname | head -1)"
[ -n "$tag" ] || { echo "no release tag yet"; exit 0; }

if [ "$outcome" != "success" ] && [ "$(git rev-list -n1 "$tag")" != "$(git rev-parse HEAD)" ]; then
  echo "::error title=Release failed::semantic-release failed before tagging HEAD; nothing was released."
  exit 1
fi

if gh release view "$tag" >/dev/null 2>&1; then
  echo "GitHub Release $tag exists"
  exit 0
fi

version="${tag#v}"
# The section for this version: from its "## [x.y.z]" heading up to the next "## " heading.
awk -v v="$version" '
  /^## / { if (found) exit; if (index($0, "[" v "]")) found = 1 }
  found { print }
' CHANGELOG.md > release-notes.md
[ -s release-notes.md ] || echo "Release $tag." > release-notes.md
gh release create "$tag" --verify-tag --title "$tag" --notes-file release-notes.md
echo "::warning title=Release backfilled::created the missing GitHub Release for $tag"
