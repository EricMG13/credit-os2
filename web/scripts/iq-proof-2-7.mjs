// Cloud Chrome proof for IQ Slice 2 (`2-7`: slash/at menus, P2 evidence, P5 chains, D1021, A5,
// private-figure warning).
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { startIqChat, stopIqChat } from "./iq-chat-proof.mjs";
import { createIqArtifacts, proofRevision } from "./iq-proof-harness.mjs";
import { button as btn, checkThemeContrast, park, runGuarded } from "./iq-proof-steps.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const project = fileURLToPath(new URL("../../", import.meta.url));
const FORBIDDEN_PLAIN = /stage|idea|issuer|publish|view[- ]first|plan|evidence|run draft/i;
const CHECK_ROLES = ["button", "link", "textbox", "checkbox", "radio", "combobox"];
const ALLOW_409 = (text, url) =>
  text.includes("409") &&
  (url.includes("/messages") || url.includes("/continue") || url.endsWith("/chains"));

const has = (scope, ...texts) =>
  Promise.all(texts.map((t) => scope.getByText(t, { exact: true }).first().waitFor()));
const twoFrames = (p) =>
  p.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
const apiGet = (p, u) => p.context().request.get(u);
const opt = (s, name) => s.getByRole("option", { name }).first();
const rmChip = (c) => c.getByRole("button", { name: /^Remove /u }).first();
const questionBox = (page) => page.getByRole("textbox", { name: "Question", exact: true });

async function goto(page, url) {
  await page.goto(url);
  await park(page);
}

async function openIq(page, endpoint) {
  await goto(page, new URL("/iq", endpoint).href);
  await page.getByRole("heading", { level: 1, name: "IQ", exact: true }).waitFor();
}

async function prepareOutDir() {
  const outEnv = process.env.CREDIT_OS_IQ_PROOF_OUT;
  if (!outEnv) return (await createIqArtifacts()).directory;
  const dir = path.resolve(project, outEnv);
  const rel = path.relative(project, dir);
  assert.ok(rel && !rel.startsWith("..") && !path.isAbsolute(rel), "out dir inside workspace");
  await mkdir(dir, { recursive: true });
  const revision = process.env.CREDIT_OS_PROOF_SHA ?? proofRevision(project);
  await writeFile(path.join(dir, "proof.json"), JSON.stringify({ revision }, null, 2) + "\n");
  return dir;
}

async function openPage(context, errors, allowConsole = () => false) {
  const page = await context.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  page.on("pageerror", (error) => errors.push(`pageerror: ${error.message}`));
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    const url = message.location().url ?? "";
    if (!allowConsole(message.text(), url)) {
      errors.push(`console.error (${url}): ${message.text()}`);
    }
  });
  return page;
}

async function checkNoSpendDollars(page, allowFigures = []) {
  let text = await page.locator("body").innerText();
  for (const fig of allowFigures) {
    assert.ok(text.includes(fig), `Expected issuer-source figure: ${fig}`);
    text = text.replaceAll(fig, "");
  }
  assert.equal(/[$£€]|\bUSD\b/i.test(text), false, "No IQ spending currency symbols or USD");
}

async function finishRoute(page, route, outDir, shot, allowFigures = []) {
  await checkNoSpendDollars(page, allowFigures);
  await checkThemeContrast(page, route);
  if (shot) await page.screenshot({ path: path.join(outDir, shot), animations: "disabled" });
}

async function assertNoForbiddenControls(page, pattern) {
  const scope = page.locator("main");
  for (const role of CHECK_ROLES) {
    const items = await scope.getByRole(role).all();
    for (const item of items) {
      const name = (await item.getAttribute("aria-label")) ?? (await item.innerText());
      assert.equal(pattern.test(name), false, `Forbidden control ${role}:${name}`);
    }
  }
}

async function pickMenu(page, trigger, listName, optionRegex) {
  await questionBox(page).fill(trigger);
  await opt(page.getByRole("listbox", { name: listName, exact: true }), optionRegex).click();
}

async function verifyPlainAndMenus(page, endpoint, outDir, getCreates) {
  await openIq(page, endpoint);
  const box = questionBox(page);
  for (const plain of ["What is leverage?", "Contact email@example.com on 2026/09/30"]) {
    await box.fill(plain);
    assert.equal(await page.getByRole("listbox").count(), 0);
  }
  await box.fill("What is a covenant?");
  await assertNoForbiddenControls(page, FORBIDDEN_PLAIN);
  await finishRoute(page, "/iq#2-7-plain", outDir, "2-7-plain-chat.png");
  await btn(page, "Skills").click();
  const sList = page.getByRole("listbox", { name: "Stage skills", exact: true });
  await has(sList, "/0 Setup", "/1 Triage", "/2 Frame", "/3 Analysis", "/4 Challenge");
  await has(sList, "/5 Output", "/6 Monitor", "Sub-agent skills arrive in Slice 3.");
  await has(sList, "Sign-off is switched off.");
  assert.equal(await opt(sList, /Bull And Bear/u).getAttribute("aria-disabled"), "true");
  await box.press("ArrowDown");
  await box.press("Tab");
  const chips = page.getByRole("list", { name: "Selected topics", exact: true });
  await chips.waitFor();
  await rmChip(chips).click();
  await box.fill("@ExP");
  const tList = page.getByRole("listbox", { name: "Matching topics", exact: true });
  await opt(tList, /Example P.*2025-09-30/u).waitFor();
  await box.fill("Compare @");
  await has(tList, "Issuers", "Watchlists", "Sectors", "Industries", "Markets");
  await has(tList, "Core Credit", "Technology", "Software");
  const sectors = tList.getByRole("group", { name: "Sectors", exact: true });
  const industries = tList.getByRole("group", { name: "Industries", exact: true });
  await has(sectors, "Communications", "Technology");
  await has(industries, "Software", "Telecoms");
  await opt(tList, /Example Z.*No run/u).waitFor();
  const opts = await tList.getByRole("option").allInnerTexts();
  const at = (n) => opts.findIndex((t) => t.includes(`Example ${n}`));
  assert.ok(at("P") >= 0 && at("Q") >= 0 && at("Z") > at("P") && at("Z") > at("Q"));
  const mkt = opt(tList, /Market topics are switched off/u);
  assert.equal(await mkt.getAttribute("aria-disabled"), "true");
  assert.equal(await box.getAttribute("aria-expanded"), "true");
  assert.equal(await box.getAttribute("aria-autocomplete"), "list");
  assert.ok(await box.getAttribute("aria-controls"));
  const initialActive = await box.getAttribute("aria-activedescendant");
  assert.ok(initialActive);
  await box.evaluate((el) => {
    for (const key of ["Enter", "Escape"]) {
      el.dispatchEvent(new KeyboardEvent("keydown", { key, isComposing: true, bubbles: true }));
    }
    el.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", keyCode: 229, bubbles: true }));
  });
  await twoFrames(page);
  assert.equal(await tList.isVisible(), true);
  assert.equal(await chips.count(), 0);
  assert.equal(getCreates(), 0);
  await box.press("ArrowDown");
  assert.notEqual(await box.getAttribute("aria-activedescendant"), initialActive);
  await box.press("ArrowUp");
  assert.equal(await box.getAttribute("aria-activedescendant"), initialActive);
  await finishRoute(page, "/iq#2-7-menus", outDir, "2-7-slash-at-menus.png");
  await box.press("Escape");
  await tList.waitFor({ state: "detached" });
  assert.equal(await box.inputValue(), "Compare @");
  await box.fill("/");
  await sList.waitFor();
  await twoFrames(page);
  await box.press("Enter");
  await chips.waitFor();
  await twoFrames(page);
  assert.equal(getCreates(), 0);
  await rmChip(chips).click();
  await box.fill("Plain IME guard");
  await box.evaluate((el) => {
    for (const o of [{ isComposing: true }, { keyCode: 229 }]) {
      el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", ...o, bubbles: true }));
    }
  });
  await twoFrames(page);
  assert.equal(getCreates(), 0);
  assert.equal(new URL(page.url()).pathname, "/iq");
}

async function verifyEvidenceAndDraft(page, endpoint, outDir) {
  await openIq(page, endpoint);
  await pickMenu(page, "/3 earn", "Stage skills", /Earnings Refresh/u);
  await pickMenu(page, "@ExZ", "Matching topics", /Example Z/u);
  await btn(page, "Check evidence").click();
  const evCard = page.getByRole("region", { name: "Evidence check", exact: true });
  await has(evCard, "Run needed", "No retained run. Draft a run.");
  assert.equal(
    await evCard.getByRole("button", { name: "Work from files (no run)", exact: true }).count(),
    0,
  );
  await btn(evCard, "Draft a new run").click();
  const rdCard = page.getByRole("region", { name: "Run drafts", exact: true });
  await has(rdCard, "Example Z", "Earnings update", "Draft");
  const startLink = rdCard.getByRole("link", { name: "Open Start run", exact: true });
  const href = await startLink.getAttribute("href");
  assert.match(href ?? "", /^\/start\?issuer=name%3AExample%20Z&draft=/u);
  assert.equal(await startLink.getAttribute("target"), "_blank");
  assert.equal(await page.getByRole("button", { name: /submit/i }).count(), 0);
  await finishRoute(page, "/iq#2-7-evidence", outDir, "2-7-evidence-draft.png");
}

async function planWithEvidence(page) {
  await btn(page, "Check evidence").click();
  await page.getByRole("region", { name: "Evidence check", exact: true }).waitFor();
  await btn(page, "Plan workflow").click();
}

async function verifyChainsAndViewFirst(page, endpoint, outDir, seededId) {
  const pView = { name: /^(?:View-first notes|Your view first — Example P)$/u };
  await openIq(page, endpoint);
  await pickMenu(page, "/5 tear", "Stage skills", /Tear Sheet/u);
  await pickMenu(page, "@ExP", "Matching topics", /Example P/u);
  const modeSelect = page.getByRole("combobox", { name: "Chain mode", exact: true });
  assert.equal(await modeSelect.inputValue(), "auto");
  await planWithEvidence(page);
  const planCard = page.getByRole("region", { name: "Workflow plan", exact: true });
  await has(planCard, "Auto", "Hold: 16.0%");
  await checkNoSpendDollars(page);
  await btn(planCard, "Start").click();
  const chCard = page.getByRole("region", { name: "Chain", exact: true });
  await has(chCard, "Auto", "Queued");
  await btn(chCard, "Continue").click();
  const vfCard = page.getByRole("region", pView);
  await vfCard.waitFor();

  await goto(page, new URL(`/iq/s/${seededId}`, endpoint).href);
  const seededCh = page.getByRole("region", { name: "Chain", exact: true });
  await has(seededCh, "Auto", "Queued", "written against version 1");
  await btn(seededCh, "Re-run").waitFor();
  await btn(seededCh, "Continue").click();

  const seededVf = page.getByRole("region", pView);
  await seededVf.getByLabel("Direction", { exact: true }).fill("Constructive");
  await seededVf.getByLabel("The call", { exact: true }).fill("Hold 1L");
  await seededVf.getByLabel("Order of names", { exact: true }).fill("Example P over Example Q");
  await seededVf.getByLabel("What would change the view", { exact: true }).fill("Leverage > 5.0x");
  await btn(seededVf, "Save view-first").click();
  await has(page, "Credit view: $1,250m term loan due 2030.");
  await has(seededCh, "Ready", "written against version 1");
  await pickMenu(page, "/1 whats", "Stage skills", /Whats Changed/u);
  await pickMenu(page, "@ExP", "Matching topics", /Example P/u);
  await planWithEvidence(page);
  await has(page.getByRole("region", { name: "Workflow plan", exact: true }), "Hold: 19.1%");
  await finishRoute(page, "/iq#2-7-plan-vf", outDir, "2-7-plan-view-first.png", [
    "$1,250m term loan",
  ]);

  await openIq(page, endpoint);
  await pickMenu(page, "/1 whats", "Stage skills", /Whats Changed/u);
  await pickMenu(page, "@ExP", "Matching topics", /Example P/u);
  await page.getByRole("combobox", { name: "Chain mode", exact: true }).selectOption("grill");
  await planWithEvidence(page);
  await btn(page, "Start").click();
  const grillChain = page.getByRole("region", { name: "Chain", exact: true });
  await btn(grillChain, "Continue").click();
  await btn(grillChain, "Confirm step").click();
  await has(page, "Example P prior-period changes reviewed.");

  await openIq(page, endpoint);
  await pickMenu(page, "/3 earn", "Stage skills", /Earnings Refresh/u);
  await pickMenu(page, "/4 doubt", "Stage skills", /Doubt Check/u);
  await pickMenu(page, "@ExP", "Matching topics", /Example P/u);
  await page.getByRole("combobox", { name: "Chain mode", exact: true }).selectOption("guided");
  await planWithEvidence(page);
  await btn(page, "Start").click();
  await btn(page.getByRole("region", { name: "Chain", exact: true }), "Continue").click();
  const gVf = page.getByRole("region", pView);
  await gVf.getByLabel("Direction", { exact: true }).fill("Stable");
  await gVf.getByLabel("What would change the view", { exact: true }).fill("Margin drop");
  await btn(gVf, "Save view-first").click();
  await has(page, "Example P earnings refreshed.");
  await has(page.getByRole("region", { name: "Chain", exact: true }), "Needs you");

  await openIq(page, endpoint);
  // Example Q's retained run is private, so the receipt must be issued in a private chat.
  await pickMenu(page, "@xq", "Matching topics", /Example Q/u);
  await questionBox(page).fill("Summarize Example Q");
  await btn(page, "Send").click();
  await btn(page, "Turn this chat private").click();
  await has(page.locator("main header"), "Private");
  await has(page, "Example Q findings reviewed.");
  await page
    .getByText("An answer is running. Stop it to send another.", { exact: true })
    .waitFor({ state: "detached" });
  await pickMenu(page, "/3 liq", "Stage skills", /Liquidity/u);
  await pickMenu(page, "@ExP", "Matching topics", /Example P/u);
  await pickMenu(page, "@xq", "Matching topics", /Example Q/u);
  await planWithEvidence(page);
  await btn(page, "Start").click();
  const fCh = page.getByRole("region", { name: "Chain", exact: true });
  await btn(fCh, "Continue").click();
  const fVf = page.getByRole("region", { name: "Your view first — Example P", exact: true });
  await fVf.getByLabel("Direction", { exact: true }).fill("Adequate");
  await btn(fVf, "Save view-first").click();
  await has(fCh, "Failed", "Queued");
  await btn(fCh, "Continue").click();
  const qVf = page.getByRole("region", { name: "Your view first — Example Q", exact: true });
  const qDirection = qVf.getByLabel("Direction", { exact: true });
  assert.equal(await qDirection.inputValue(), "");
  await qDirection.fill("Adequate");
  await btn(qVf, "Save view-first").click();
  await has(page, "Example Q liquidity reviewed.");
  await has(fCh, "Ready", "Failed");
}

async function verifyPrivateWarning(page, endpoint, outDir, getCreates) {
  const before = getCreates();
  await openIq(page, endpoint);
  await questionBox(page).fill("Check 42.75");
  await btn(page, "Send").click();
  await page.waitForURL(/\/iq\/s\/[0-9a-f]{32}$/u);
  const createdUrl = page.url();
  const alert = page.getByRole("alert");
  await has(alert, "Warning: Private figure warning");
  const alertText = await alert.innerText();
  assert.ok(
    alertText.includes("This message contains 1 figure that also appears in your private files."),
  );
  assert.equal(/42\.75|secret-m/i.test(alertText), false, "No snippet or filename leak");
  await has(page.locator("main header"), "Public");
  await finishRoute(page, "/iq#2-7-private-warning", outDir, "2-7-private-warning.png", [
    "$1,250m",
  ]);

  await btn(alert, "Send anyway").click();
  await has(page, "Checked 42.75 leverage reference.");
  assert.equal(getCreates() - before, 1);
  assert.equal(page.url(), createdUrl, "Send anyway reuses auto-created session");
  const sid = createdUrl.split("/").pop();
  const reply = await apiGet(page, new URL(`/connected/iq/sessions/${sid}`, endpoint).href);
  assert.equal(reply.status(), 200);
  const analystMsg = (await reply.json()).messages.find((m) => m.body === "Check 42.75");
  assert.ok(analystMsg?.flags.includes("private_figure_warning"));
}

await using resources = new AsyncDisposableStack();
const outDir = await prepareOutDir();
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const ch = process.env.CREDIT_OS_PROOF_BROWSER;
const browser = await chromium.launch({ ...(ch ? { channel: ch } : {}), proxy: proxy.settings });
resources.defer(() => browser.close());

const server = await startIqChat("2-7");
resources.defer(() => stopIqChat(server));
const context = await server.context(browser, "admin");
const guard = await installOfflineGuard(context);
const errors = [];
const page = await openPage(context, errors, ALLOW_409);
let sessionCreates = 0;
page.on("request", (req) => {
  if (req.method() === "POST" && new URL(req.url()).pathname === "/connected/iq/sessions") {
    sessionCreates += 1;
  }
});
const getCreates = () => sessionCreates;

try {
  await runGuarded(async () => {
    const initReply = await apiGet(page, new URL("/connected/iq/sessions", server.endpoint).href);
    assert.equal(initReply.status(), 200);
    const seededSess = (await initReply.json()).sessions.find((s) => s.state === "open");
    assert.ok(seededSess, "Seeded drift chain session exists");
    await verifyPlainAndMenus(page, server.endpoint, outDir, getCreates);
    await verifyEvidenceAndDraft(page, server.endpoint, outDir);
    await verifyChainsAndViewFirst(page, server.endpoint, outDir, seededSess.id);
    await verifyPrivateWarning(page, server.endpoint, outDir, getCreates);
  }, [guard]);
} finally {
  await page.close();
}

assert.deepEqual(errors, [], "Expected zero browser console or page errors");
console.log(`PASS iq-proof-2-7 (${outDir})`);
