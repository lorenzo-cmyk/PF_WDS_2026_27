// The design system's colours follow `data-theme`: set it from the system's light or dark preference, and follow
// it when it changes. Loaded in <head>, before the first paint, so the page never flashes the wrong theme.
(function () {
  try {
    var dark = window.matchMedia("(prefers-color-scheme: dark)");
    var apply = function () {
      document.documentElement.setAttribute("data-theme", dark.matches ? "dark" : "light");
    };
    apply();
    dark.addEventListener("change", apply);
  } catch (e) {
    // No matchMedia: the light theme stays.
  }
})();
