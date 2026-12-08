// Sets <html data-theme> before the page draws. Same read and resolve as src/shell/theme.ts.
// Nothing stored, an unknown value or blocked storage paints light; a stored "system" follows the OS.
(function () {
  var choice = "light";
  try {
    var stored = window.localStorage.getItem("credit-os:theme");
    if (stored === "light" || stored === "dark" || stored === "dim" || stored === "system")
      choice = stored;
  } catch (error) {
    // Storage is blocked: fall back to light, logged like readPreference does.
    console.warn("Could not read display preference credit-os:theme", error);
    choice = "light";
  }
  var resolved = choice;
  if (choice === "system") {
    var dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    resolved = dark ? "dark" : "light";
  }
  document.documentElement.setAttribute("data-theme", resolved);
})();
