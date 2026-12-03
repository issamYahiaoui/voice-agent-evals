// Theme: dark for everyone by default. The header button switches to light by setting
// data-theme="light" on <html>, and the choice is remembered in this browser only.
// Loaded in <head> so the stored theme applies before the first paint.
(() => {
  const KEY = "caller-theme";
  const root = document.documentElement;
  const stored = () => {
    try {
      return localStorage.getItem(KEY);
    } catch {
      return null;
    }
  };
  const label = () => {
    const light = root.dataset.theme === "light";
    for (const button of document.querySelectorAll("[data-theme-toggle]")) {
      button.textContent = light ? "Dark" : "Light";
      button.setAttribute("aria-label", light ? "Switch to the dark theme" : "Switch to the light theme");
    }
  };
  const apply = (light) => {
    if (light) root.dataset.theme = "light";
    else delete root.dataset.theme;
    label();
    document.dispatchEvent(new CustomEvent("themechange", { detail: { light } }));
  };
  if (stored() === "light") root.dataset.theme = "light";
  document.addEventListener("DOMContentLoaded", label);
  document.addEventListener("click", (event) => {
    if (!event.target.closest("[data-theme-toggle]")) return;
    const light = root.dataset.theme !== "light";
    try {
      localStorage.setItem(KEY, light ? "light" : "dark");
    } catch {
      // Storage blocked (private window, sandbox): the switch still works for this page.
    }
    apply(light);
  });
})();
