import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";

const FILING = new URL("../../proof/northbridge-filing.txt", import.meta.url);
const CASES = ["light", "dim", "dark"].flatMap((t) => [1440, 1280, 1024].map((w) => [t, w]));
const NO_PURPOSE_PRICE = /USD|Spending cap|Cap unavailable|Bar length/i;
const NO_OPS_PRICE = /USD|spend(?:s|ing)?|spent|\b(?:caps?|prices?)\b|cost-capped/i;
const NO_SETTINGS_PRICE =
  /USD|\p{Sc}\s*\d|\b(?:caps?|budgets?|pricing|prices?|spend\w*|spent|costs?|paid)\b/iu;

const FIT_BOXES = "section, nav, label:not(.sr-only), .overflow-x-auto";
const fits = (page) =>
  page
    .locator("main")
    .evaluate(
      (main, boxes) =>
        document.documentElement.scrollWidth <= window.innerWidth &&
        [main, ...main.querySelectorAll(boxes)].every((el) => el.scrollWidth <= el.clientWidth + 1),
      FIT_BOXES,
    );

async function shot(page, artifacts, channel, theme, width, name) {
  await page.locator(`html[data-theme=${theme}]`).waitFor();
  await page.evaluate(() => document.fonts.ready);
  assert.ok(await fits(page), `${name} overflows at ${theme}/${width}`);
  await page.screenshot({
    path: path.join(artifacts, `${channel}-dg-s3a2-${theme}-${width}-${name}.png`),
    animations: "disabled",
  });
}

async function assertCleanCards(page, group, expectedCount) {
  assert.equal(await group.getByRole("radio").count(), expectedCount);
  const forbidden = "[data-part='cap-track'], [data-part='cap-fill'], [data-part='depth']";
  assert.equal(await page.locator(forbidden).count(), 0);
  assert.doesNotMatch(await page.locator("main").innerText(), NO_PURPOSE_PRICE);
}

async function assertPresetMetadata(cards) {
  for (const card of await cards.all()) {
    const duration = card.getByText(/^(?:~(?:\d+ h )?\d+ min|Not yet timed)$/u);
    await duration.waitFor();
    assert.equal(await duration.locator("svg[aria-hidden='true']").count(), 1);
    assert.equal(await card.locator("svg:not([data-part='selected-mark'])").count(), 1);
    assert.match(await card.innerText(), /\d+ base modules/u);
  }
}

async function checkPurposeCards(page, buffer, endpoint, theme, width, artifacts, channel) {
  await page.goto(new URL("/start", endpoint).href);
  await page.locator(`html[data-theme=${theme}]`).waitFor();
  await page.getByLabel("Issuer name", { exact: true }).fill("Northbridge Synthetic Group");
  await page.getByLabel("As-of date", { exact: true }).fill("2025-03-31");
  await page.getByLabel("Your name", { exact: true }).fill("Ana L");
  const file = { name: "northbridge-filing.txt", mimeType: "text/plain", buffer };
  await page.getByLabel("Documents", { exact: true }).setInputFiles([file]);
  await page.getByRole("button", { name: "Inspect documents", exact: true }).click();
  await page.getByText("1 document inspected, 0 ignored.", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Continue to purpose", exact: true }).click();
  await page.getByRole("heading", { name: "Purpose", exact: true }).waitFor();
  const group = page.getByRole("radiogroup", { name: "Pathway" });
  await group.waitFor();
  await assertCleanCards(page, group, 9);
  await assertPresetMetadata(group.locator("label"));
  assert.ok(await fits(page));
  await page
    .getByRole("group", { name: "Run form level" })
    .getByRole("button", { name: "Advanced", exact: true })
    .click();
  const customRadio = page.getByRole("radio", { name: "Custom selection" });
  await customRadio.waitFor();
  await assertCleanCards(page, group, 10);
  await assertPresetMetadata(group.locator("label").filter({ hasNot: customRadio }));
  const customCard = group.locator("label").filter({ has: customRadio });
  assert.equal(await customCard.locator("svg:not([data-part='selected-mark'])").count(), 1);
  await customCard.getByText("Time varies", { exact: true }).waitFor();
  await customCard.getByText("Your own modules", { exact: true }).waitFor();
  await shot(page, artifacts, channel, theme, width, "purpose");
}

async function checkOpsPages(page, endpoint, theme, width, artifacts, channel) {
  await page.goto(new URL("/admin", endpoint).href);
  const pathways = page.getByRole("region", { name: "Configured pathways" });
  await pathways.getByRole("columnheader", { name: "Pathway", exact: true }).waitFor();
  const headers = (await pathways.getByRole("columnheader").allInnerTexts()).map((t) => t.trim());
  assert.deepEqual(headers, ["Pathway", "Base modules"]);
  assert.doesNotMatch(await pathways.innerText(), /Unavailable/i);
  assert.doesNotMatch(await page.locator("main").innerText(), NO_OPS_PRICE);
  await shot(page, artifacts, channel, theme, width, "admin");
  await page.goto(new URL("/help", endpoint).href);
  await page.getByRole("heading", { level: 1, name: "Help", exact: true }).waitFor();
  const helpText = await page.locator("main").innerText();
  assert.match(helpText, /A live run calls the configured model provider\./u);
  assert.doesNotMatch(helpText, NO_OPS_PRICE);
  await shot(page, artifacts, channel, theme, width, "help");
  await page.goto(new URL("/landing", endpoint).href);
  await page.getByRole("heading", { level: 1, name: /Governed credit analysis/u }).waitFor();
  await page.locator("dd span").first().waitFor();
  const landingText = await page.locator("main").innerText();
  assert.match(landingText, /prepare governed runs with evidence/iu);
  assert.doesNotMatch(landingText, NO_OPS_PRICE);
  await shot(page, artifacts, channel, theme, width, "landing");

  const account = { id: 1, display_name: "Ada", role: "admin", profile_type: "admin" };
  for (const [url, json] of Object.entries({
    "/connected/context": { sign_in: true, signal: true, account },
    "/connected/notifications": { notifications: [], unread: 0 },
    "/auth/me": { account },
    "/signal/api/admin/sources/pending-count": { pending: 1 },
    "/connected/admin/market": { error: "Market file settings are unavailable here." },
  })) {
    await page.route(`**${url}`, (route) => route.fulfill({ json }));
  }
  // The bootstrap reads mode and feature switches from the HTML, before any context request.
  await page.route("**/settings", async (route) => {
    const response = await route.fetch();
    assert.ok(response.ok());
    const meta =
      '<meta name="credit-os-mode" content="live"><meta name="credit-os-signal" content="on">' +
      '<meta name="credit-os-sign-in" content="on">';
    const body = (await response.text()).replace("<head>", `<head>${meta}`);
    await route.fulfill({ contentType: "text/html", body });
  });
  await page.goto(new URL("/settings", endpoint).href);
  await page.getByRole("heading", { level: 1, name: "Account & settings", exact: true }).waitFor();
  const ai = page.getByRole("link", { name: "View AI settings", exact: true });
  await ai.waitFor();
  assert.equal(await ai.getAttribute("href"), "/signal#/signal/main/settings/ai");
  const description = "Review Signal’s AI status and feature switches.";
  await page.getByText(description, { exact: true }).waitFor();
  await page.getByText("1 awaiting review", { exact: true }).waitFor();
  await page.getByText("Market file settings are unavailable here.").waitFor();
  assert.doesNotMatch(await page.locator("main").innerText(), NO_SETTINGS_PRICE);
  await shot(page, artifacts, channel, theme, width, "settings");
}

/** Visual and DOM proof for Purpose cards (`AK-DG11`) and ops/help/landing copy (`AK-DG12`). */
export async function checkDesignGrillS3a2({ context, endpoint, artifacts, channel }) {
  const buffer = await readFile(FILING);
  const readings = [];
  for (const [theme, width] of CASES) {
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    const errors = [];
    page.on("pageerror", (error) => errors.push(`pageerror: ${error.message}`));
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(`console.error: ${message.text()}`);
    });
    try {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
      await checkPurposeCards(page, buffer, endpoint, theme, width, artifacts, channel);
      await checkOpsPages(page, endpoint, theme, width, artifacts, channel);
      assert.deepEqual(errors, []);
      readings.push({ theme, width, ok: true });
    } finally {
      await page.close();
    }
  }
  return readings;
}
