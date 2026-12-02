// Runs in <head>, before the page paints: the saved choice, else the computer's setting.
const THEME_KEY = "ic-theme";
(() => {
  let saved = null;
  try { saved = localStorage.getItem(THEME_KEY); } catch {}
  const system = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = saved === "dark" || saved === "light" ? saved : system;
})();
