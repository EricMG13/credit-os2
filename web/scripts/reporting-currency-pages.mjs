import { readFileSync } from "node:fs";
import { chromium } from "playwright";

function isOptionalMissingResource(url) {
  return (
    url.endsWith("/favicon.ico") || (url.startsWith("file://") && url.endsWith("/activity.js"))
  );
}

const { chrome, routes, ready, opens = {} } = JSON.parse(readFileSync(0, "utf8"));
const browser = await chromium.launch({ executablePath: chrome, headless: true });
try {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const pages = {};
  for (const [name, address] of Object.entries(routes)) {
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("response", (response) => {
      if (response.status() >= 400 && !isOptionalMissingResource(response.url())) {
        errors.push(`HTTP ${response.status()} ${response.url()}`);
      }
    });
    page.on("console", (message) => {
      const location = message.location()?.url ?? "";
      if (message.type() === "error" && !isOptionalMissingResource(location)) {
        errors.push(`${message.text()} (${location})`);
      }
    });
    await page.goto(address);
    await page.locator(ready).waitFor({ timeout: 10_000 });
    // A section is loaded on demand; its title is up before its content is.
    await page.locator('[role="status"][aria-label="Loading this page"]').waitFor({
      state: "detached",
      timeout: 10_000,
    });
    pages[name] = await page.content();
    // A trace control opened by its label: the drawer it shows is read as `<name> drawer`.
    if (opens[name]) {
      const control = page.locator(`button[aria-label*="${opens[name]}"]`).first();
      await control.click();
      await page.locator('[role="dialog"]').waitFor({ timeout: 10_000 });
      pages[`${name} drawer`] = await page.locator('[role="dialog"]').first().innerHTML();
    }
    if (errors.length) throw new Error(`${name}: ${errors.join("\n")}`);
    await page.close();
  }
  process.stdout.write(JSON.stringify(pages));
} finally {
  await browser.close();
}
