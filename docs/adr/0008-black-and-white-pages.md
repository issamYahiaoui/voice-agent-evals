# 8. Black and white pages from one stylesheet

Date: 2026-12-03 · Status: accepted, amended 2026-12-06; the theme switch and storage key are updated by ADR 9

## Context

Caller has four kinds of web page: the site home, the playground, the 404 page and the HTML
report (written by every run, and served on the site as the latest report). Each had its own
colour palette, and pass and fail were told apart by green and red alone, which fails for
colour-blind readers and in greyscale prints and screenshots.

## Decision

- Every page uses one black and white stylesheet, `site/ink.css`, with its fonts (Outfit,
  DM Sans, JetBrains Mono, under the SIL Open Font License) in `site/fonts/`, served from the
  site itself, never from a CDN. The file is treated as vendored and not edited; Caller's own
  rules live in `site/site.css`, `site/playground/playground.css` and the report template, and
  use only its variables.
- Only black, white and neutral greys. A state is a shape plus a word (a filled dot and "pass",
  a diamond and "fail"); a failing turn or assertion also gets a dashed border. In the report
  timeline the caller is a solid bar and the agent a dashed outline, with a legend, and a
  latency over its limit is underlined and marked "fail".
- Dark for everyone by default. The header button switches to light by setting
  `data-theme="light"` on `<html>`, remembered in `localStorage` (`caller-theme`).
- The report must stay one file that opens anywhere, so it inlines the same stylesheet (the
  package ships a byte-identical copy, checked by a test) and has its own few lines of theme
  script. Served from the site, it picks up the fonts next to it; opened from a CI artifact, it
  falls back to the system fonts. The playground hands its theme to the sandboxed report frame,
  which cannot read the page's storage.
- A test fails if any stylesheet or page gains a colour with a hue.

## Consequences

The report grows by about 10 kB of CSS. The terminal demo and walkthrough video are recorded
with the same greyscale palette so the site reads as one piece.

## Amended 2026-12-06

The shared stylesheet now has one violet accent (`--accent`, `--accent-hover`, `--on-accent`), used
only on the primary button, the current nav item and the focus ring. Pass and fail stay a shape plus a word
in greys, and the colour test allows the accent's four values and nothing else with a hue.
