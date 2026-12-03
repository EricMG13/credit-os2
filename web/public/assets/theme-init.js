// Sets <html data-theme> before the page draws. Same read and resolve as src/shell/theme.ts.
(function () {
  var choice = "system";
  try {
    var stored = window.localStorage.getItem("credit-os:theme");
    if (stored === "light" || stored === "dark" || stored === "dim") choice = stored;
  } catch (error) {
    // Storage is blocked: fall back to the system choice, logged like readPreference does.
    console.warn("Could not read display preference credit-os:theme", error);
    choice = "system";
  }
  var resolved = choice;
  if (choice === "system") {
    var dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    resolved = dark ? "dark" : "light";
  }
  document.documentElement.setAttribute("data-theme", resolved);
})();
