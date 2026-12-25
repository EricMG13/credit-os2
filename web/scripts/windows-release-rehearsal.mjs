import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { chromium } from "playwright";

const input = JSON.parse(readFileSync(0, "utf8"));
const [phase, origin, revision, proof, evidence, emails, codes, passcodes] = input;
const role = (scope, kind, name, exact = true) => scope.getByRole(kind, { name, exact });
const button = (scope, name) => role(scope, "button", name);
const field = (scope, name) => scope.getByLabel(name, { exact: true });
const shot = (name) => path.join(evidence, `${name}.png`);
const observe = (page, match, action) => Promise.all([page.waitForResponse(match), action()]);
async function auth(page, index, redeem = false) {
  await page.goto(`${origin}/sign-in`);
  if (redeem) {
    await button(page, "I have an invite").click();
    await field(page, "Invite code").fill(codes[index]);
  }
  await field(page, "Work email").fill(emails[index]);
  await field(page, redeem ? "New passcode" : "Passcode").fill(passcodes[index]);
  const endpoint = redeem ? "/auth/invite" : "/auth/sign-in";
  const matches = (response) => new URL(response.url()).pathname === endpoint;
  const [reply] = await observe(page, matches, () => page.locator("#front-submit").click());
  assert.equal(reply.status(), 200, `Authentication failed at ${endpoint}`);
  await page.waitForURL(`${origin}/workspace`);
}

async function review(page) {
  const names = [
    "northbridge-filing.txt",
    "northbridge-portfolio.xlsx",
    "northbridge-credit-agreement.txt",
  ];
  const click = (name) => button(page, name).click();
  const select = (name, option) => role(page, "combobox", name).selectOption(option);
  const issuer = "Northbridge Synthetic Group";
  await field(page, "Issuer name").fill(issuer);
  await field(page, "As-of date").fill("2025-03-31");
  await field(page, "Documents").setInputFiles(names.map((name) => path.join(proof, name)));
  await click("Inspect documents");
  await click("Continue to purpose");
  await role(page, "radio", "Full credit assessment").check();
  await click("Continue to context");
  await click(/^For the research/u);
  const context = page.getByLabel(/Anything the analysis should know/u);
  await context.fill("Check the 2028 maturities.\nInclude refinancing risk.");
  await click(/^Files with a role/u);
  await select("Portfolio workbook", { label: names[1] });
  await click(/^Legal documents/u);
  await select("Legal documents", "executed");
  await select("The agreement", { label: names[2] });
  await click(/^Ratings, quotes and facilities/u);
  const ratings = role(page, "region", "Ratings");
  await button(ratings, "Add rating").click();
  await field(ratings, "Agency").selectOption("Moody's");
  await field(ratings, "Scope").selectOption("issuer");
  await field(ratings, "Rating").fill("B1");
  await field(ratings, "Outlook").selectOption("Negative");
  await field(ratings, "As-of").fill("2025-02-28");
  const isSummary = (reply) =>
    reply.url().startsWith(`${origin}/api/submissions/`) && reply.url().endsWith("/summary");
  const [summary] = await observe(page, isSummary, () => click("Review run"));
  assert.equal(summary.status(), 200);
  const { digest } = await summary.json();
  assert.match(digest, /^[0-9a-f]{64}$/u);
  await role(page, "heading", "Review and start").waitFor();
  const documents = page.locator("dt", { hasText: /^Documents read$/u });
  assert.equal(await documents.locator("xpath=following-sibling::dd").innerText(), "3");
  const limits = role(page, "region", "Limits to decide", false);
  for (const checkbox of await limits.getByRole("checkbox").all()) {
    await checkbox.check();
  }
  await role(page, "checkbox", /^Approve: I have read/u).check();
  assert.ok(await button(page, "Submit run").isDisabled());
  await page.getByText("Everything Submit sends", { exact: true }).click();
  for (const name of names) {
    await page.getByText(name, { exact: false }).first().waitFor();
  }
  const screen = await page.locator("main").innerText();
  for (const text of [issuer, "2025-03-31", "Full credit assessment", "B1"]) {
    assert.ok(screen.includes(text), `Missing Review value: ${text}`);
  }
  const refused = await page.request.post(summary.url().replace(/\/summary$/u, "/submit"), {
    headers: { Origin: origin },
    maxRedirects: 0,
    data: { answers: summary.request().postDataJSON(), digest },
  });
  assert.equal(refused.status(), 400);
  assert.match((await refused.json()).error, /unavailable on the Copilot seat/u);
  await page.screenshot({ path: shot(`review-${phase}`), fullPage: true });
  return digest;
}

async function diagnostics(page) {
  const endpoint = `${origin}/connected/admin/runtime-diagnostics`;
  const [reply] = await observe(page, endpoint, () => page.goto(`${origin}/settings`));
  assert.equal(reply.status(), 200);
  const section = role(page, "region", "Runtime diagnostics");
  await section.getByText(revision.slice(0, 12), { exact: true }).waitFor();
  const { packages } = await reply.json();
  const states = { loaded: "Loaded", installed_only: "Installed, not loaded" };
  const reported = new Set(packages.map((entry) => entry.load_state));
  assert.deepEqual(reported, new Set(Object.keys(states)));
  const table = role(section, "region", "Packages at startup");
  for (const entry of packages) {
    const name = entry.required ? entry.name : `${entry.name} (optional)`;
    const row = table.getByRole("row").filter({ has: page.getByText(name, { exact: true }) });
    await row.getByText(states[entry.load_state], { exact: true }).waitFor();
  }
  const material = `${await section.innerText()}\n${await reply.text()}`;
  const absolutePath = /(?<![\w/:])(?:[a-z]:[\\/]|\\\\|\/(?:Users|home)\/)/iu;
  assert.ok(!absolutePath.test(material), "Diagnostics show a path");
  const secrets = ["Ana Lane", ...emails, ...codes, ...passcodes, process.env.USERNAME];
  const visible = (value) => value && material.toLowerCase().includes(value.toLowerCase());
  assert.ok(!secrets.some(visible), "Private diagnostics");
  for (const width of [1440, 1920]) {
    const height = width === 1440 ? 900 : 1080;
    await page.setViewportSize({ width, height });
    await section.getByRole("heading").scrollIntoViewIfNeeded();
    await page.screenshot({ path: shot(`diagnostics-${width}x${height}`) });
  }
  const reader = await openPage();
  await auth(reader, 1, true);
  const denied = await reader.request.get(endpoint, { maxRedirects: 0 });
  assert.equal(denied.status(), 403);
  assert.deepEqual(await denied.json(), { error: "forbidden" });
  await reader.goto(`${origin}/settings`);
  await reader.getByText("Rae Reader · Reader", { exact: true }).waitFor();
  assert.equal(await role(reader, "heading", "Runtime diagnostics", false).count(), 0);
}

const browser = await chromium.launch({ channel: "msedge", headless: true });
const external = [];
async function openPage() {
  const viewport = { width: 1440, height: 900 };
  const page = await browser.newPage({ viewport, serviceWorkers: "block" });
  page.context().on("request", (request) => {
    const url = new URL(request.url());
    if (url.origin !== origin && !["data:", "blob:"].includes(url.protocol)) {
      external.push(url.href);
    }
  });
  page.on("websocket", (socket) => {
    const url = new URL(socket.url());
    if (url.origin.replace(/^ws/u, "http") !== origin) external.push(url.href);
  });
  page.setDefaultTimeout(15000);
  return page;
}

try {
  assert.ok(["previous", "new", "rollback"].includes(phase));
  const { version } = createRequire(import.meta.url)("playwright/package.json");
  console.log(JSON.stringify({ Edge: browser.version(), Playwright: version }));
  const page = await openPage();
  await auth(page, 0, phase === "previous");
  await page.goto(`${origin}/start`);
  await role(page, "heading", "Start a run").waitFor();
  await role(page, "list", "Steps in this run", false).waitFor();
  const digest = await review(page);
  if (phase === "new") await diagnostics(page);
  if (phase === "rollback") await auth(await openPage(), 1);
  console.log(JSON.stringify({ digest }));
} finally {
  await browser.close();
  assert.deepEqual(external, [], "Browser requested resources outside the application origin.");
}
