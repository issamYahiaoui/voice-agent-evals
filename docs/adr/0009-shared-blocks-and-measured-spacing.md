# 9. Shared blocks, an icon theme switch and measured spacing

Date: 2026-12-03 · Status: accepted

## Context

After the move to one black and white stylesheet (ADR 8), each page still drew its own code
listings, tables and result dumps, the theme switch was a text button, and gaps between
sections were picked by eye per page. The pages looked related but not finished: edges did not
line up and the same kind of content looked different on each page.

## Decision

- Vendor `ink.js` next to `ink.css`, unedited. It wires the theme switch, and turns markup into
  blocks: `<figure class="block">` with a caption and a copy button around highlighted code,
  `<pre class="json">` into a folding tree, and `<table class="data">` into a sortable table.
  The report inlines the same script (a byte-identical copy ships in the package) so it stays
  one file.
- The theme switch is an icon button with an `aria-label` and no text: a sun in the dark theme,
  a moon in the light one. The choice is stored as `localStorage.theme`; a few lines in `<head>`
  apply it before the first paint.
- The header is the same on every page: name, "All projects", GitHub, then the theme icon.
- One rhythm on every page: a section starts 88px after the previous one, its heading sits 12px
  above a one-paragraph intro, and the content starts 24px below that. The playground's editor
  and result columns share grid rows, so both start at the same height.
- The rhythm, edges and in-block insets are measured in a browser with
  `getBoundingClientRect` at 375, 768 and 1440 px in both themes; a test checks that every page
  has the header in order and no bare `<pre>` outside a block.

## Consequences

The home page now shows a real scenario file (read from `scenarios/` at build time) and a table
of the assertions. The report grows by about 8 kB of inlined script.
