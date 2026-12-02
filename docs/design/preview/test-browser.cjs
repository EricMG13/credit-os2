// Shared browser launch for the preview answer keys. Mirrors web/scripts/open-from-disk.mjs:
// installed Google Chrome first (CI runners have it before any Playwright install), then
// Playwright's bundled Chromium, then the executable named by CHROMIUM_PATH or CHROME_PATH.
// No browser found is a failure with the reasons listed, never a skip.
const { chromium } = require("playwright");

async function launchBrowser() {
  const attempts = [
    ["Google Chrome (channel chrome)", () => chromium.launch({ channel: "chrome" })],
    ["Playwright bundled Chromium", () => chromium.launch()],
  ];
  const custom = process.env.CHROMIUM_PATH || process.env.CHROME_PATH;
  if (custom) {
    attempts.push([`executable ${custom}`, () => chromium.launch({ executablePath: custom })]);
  }
  const reasons = [];
  for (const [label, launch] of attempts) {
    try {
      return await launch();
    } catch (error) {
      reasons.push(`- ${label}: ${String(error.message).split("\n")[0]}`);
    }
  }
  throw new Error(
    `no browser could be launched; install Google Chrome, run "npx playwright install chromium", or set CHROMIUM_PATH.\n${reasons.join("\n")}`,
  );
}

module.exports = { launchBrowser };
