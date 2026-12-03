// Dark for everyone by default. Loaded in <head> so a stored light choice applies before the
// first paint; ink.js wires the header's theme button and remembers the choice.
try {
  if (localStorage.theme === "light") document.documentElement.dataset.theme = "light";
} catch {
  // Storage blocked (private window, sandboxed frame): the page starts dark.
}
