// Cloud Chrome proof for IQ Slice 1a (`1a-1`, `1a-2`, `1a-5`, `1a-7`, `1a-8`, `1a-9`, `1a-10`,
// `1a-16`, `continue`, `continue-empty`).
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { startIqChat, stopIqChat } from "./iq-chat-proof.mjs";
import { createIqArtifacts, proofRevision } from "./iq-proof-harness.mjs";
import { park, runGuarded } from "./iq-proof-steps.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const project = fileURLToPath(new URL("../../", import.meta.url));
const FORBIDDEN_1A1 = /stage|idea|issuer|publish|view first/i;
const FORBIDDEN_READ_CTRL = /\b(?:send|attach|stop|continue|copy|use)\b/i;
const CHECK_ROLES = ["button", "link", "textbox", "checkbox", "radio", "combobox"];
const RELOAD_NOTICE = "This chat changed in another tab and has been reloaded";
const OPENING_SUMMARY = "This chat starts from a summary of the earlier one";
const OPENING_EMPTY = "The earlier chat could not be summarised. This chat starts empty";
const PRIVATE_SENTENCE =
  "Reading this will turn the chat private, and it cannot be made public again. " +
  "You can start a separate chat instead.";
const COVENANT_ANSWER = "A covenant is a promise in a credit agreement that sets borrower terms.";

const has = (scope, text) => scope.getByText(text, { exact: true }).first().waitFor();
const btn = (scope, name) => scope.getByRole("button", { name, exact: true });
const questionBox = (page) => page.getByRole("textbox", { name: "Question", exact: true });
const isMovedSession = (sourceUrl) => (u) =>
  /\/iq\/s\/[0-9a-f]{32}$/u.test(u.pathname) && u.href !== sourceUrl;

async function latestSessionId(context, endpoint) {
  const reply = await context.request.get(new URL("/connected/iq/sessions", endpoint).href);
  assert.equal(reply.status(), 200);
  return (await reply.json()).sessions[0].id;
}

async function goto(page, url) {
  await page.goto(url);
  await park(page);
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

async function checkThemeContrast(page, route) {
  for (const theme of ["dark", "dim", "light"]) {
    const problems = await page.evaluate(async (active) => {
      localStorage.setItem("credit-os:theme", active);
      document.documentElement.setAttribute("data-theme", active);
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      for (const a of document.getAnimations()) {
        if (a.effect?.getComputedTiming().iterations !== Infinity) a.finish();
      }
      await new Promise((r) => requestAnimationFrame(r));
      const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
      const rgba = (v) => {
        ctx.clearRect(0, 0, 1, 1);
        ctx.fillStyle = v;
        ctx.fillRect(0, 0, 1, 1);
        return ctx.getImageData(0, 0, 1, 1).data;
      };
      const over = (t, b) => b.map((c, i) => (t[i] * t[3] + c * (255 - t[3])) / 255);
      const bg = (n) =>
        n
          ? over(rgba(getComputedStyle(n).backgroundColor), bg(n.parentElement))
          : [...rgba("Canvas").slice(0, 3)];
      const ch = (v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
      const lum = (rgb) =>
        0.2126 * ch(rgb[0] / 255) + 0.7152 * ch(rgb[1] / 255) + 0.0722 * ch(rgb[2] / 255);
      const fails = [];
      for (const el of (document.querySelector("main") ?? document.body).querySelectorAll("*")) {
        if (el.closest('[aria-hidden="true"], [aria-disabled="true"], :disabled')) continue;
        const txt = [...el.childNodes]
          .map((n) => (n.nodeType === 3 ? n.textContent.trim() : ""))
          .join("");
        const [rect, css] = [el.getBoundingClientRect(), getComputedStyle(el)];
        if (!txt || rect.width <= 1 || rect.height <= 1 || css.visibility === "hidden") continue;
        if (css.display === "none" || parseFloat(css.opacity) === 0) continue;
        const fill = bg(el);
        const [x, y] = [lum(over(rgba(css.color), fill)), lum(fill)];
        const cr = (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
        const sz = parseFloat(css.fontSize);
        const big = sz >= 24 || (sz >= 18.66 && (parseInt(css.fontWeight, 10) || 400) >= 700);
        if (cr < (big ? 3 : 4.5)) fails.push({ theme: active, text: txt.slice(0, 50), ratio: cr });
      }
      return fails;
    }, theme);
    assert.deepEqual(problems, [], `WCAG AA contrast failed on ${route} (${theme})`);
  }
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

function allowStatus(status, pathFragment) {
  return (text, url) => text.includes(String(status)) && url.includes(pathFragment);
}

async function checkNoSpendDollars(page) {
  const text = await page.locator("body").innerText();
  assert.equal(/[$£€]|\bUSD\b/i.test(text), false, "No currency symbols or USD on IQ pages");
}

async function finishRoute(page, route, outDir, shot) {
  await checkNoSpendDollars(page);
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

async function send(page, text) {
  await questionBox(page).fill(text);
  await btn(page, "Send").click();
}

async function waitTurnDone(page, answerText) {
  await has(page, answerText);
  await page
    .getByText("An answer is running. Stop it to send another.", { exact: true })
    .waitFor({ state: "detached" });
}

async function openIq(page, endpoint) {
  await goto(page, new URL("/iq", endpoint).href);
  await page.getByRole("heading", { level: 1, name: "IQ", exact: true }).waitFor();
}

async function attachDoc(page, name, body, markLabel) {
  await page.getByLabel("Attach file", { exact: true }).setInputFiles({
    name,
    mimeType: "text/plain",
    buffer: Buffer.from(body),
  });
  await page.getByRole("radio", { name: markLabel, exact: true }).check();
  assert.equal(await btn(page, "Attach").isDisabled(), false);
  await btn(page, "Attach").click();
}

async function withJourney(browser, journey, roles, errors, fn) {
  const server = await startIqChat(journey);
  const contexts = {};
  const guards = [];
  const pages = [];
  const pageFor = async (role, allow) => {
    const page = await openPage(contexts[role], errors, allow);
    pages.push(page);
    return page;
  };
  try {
    for (const role of roles) {
      const ctx = await server.context(browser, role);
      contexts[role] = ctx;
      guards.push(await installOfflineGuard(ctx));
    }
    await runGuarded(() => fn(server, { pageFor, contexts }), guards);
  } finally {
    await Promise.allSettled(pages.map((p) => p.close()));
    await stopIqChat(server);
  }
}

async function verify1a1(browser, outDir, errors) {
  await withJourney(browser, "1a-1", ["admin"], errors, async (server, { pageFor }) => {
    const page = await pageFor("admin");
    await openIq(page, server.endpoint);
    await questionBox(page).waitFor();
    await assertNoForbiddenControls(page, FORBIDDEN_1A1);
    await send(page, "What is a covenant?");
    await page.waitForURL(/\/iq\/s\/[0-9a-f]{32}$/u);
    await Promise.all([
      has(page.locator("header"), "Public"),
      has(page.locator("header"), "OK"),
      has(page.locator("header"), "0%"),
      waitTurnDone(page, COVENANT_ANSWER),
    ]);
    await questionBox(page).fill("@Ex");
    const box = page.getByRole("listbox", { name: "Matching companies", exact: true });
    await box.getByRole("option", { name: /Example P/u }).first().click();
    await has(page.getByRole("list", { name: "Selected topics", exact: true }), "Example P");
    await send(page, "Summarize Example P");
    const cites = page.getByRole("list", { name: "Sources cited", exact: true });
    await Promise.all([
      waitTurnDone(page, "Example P findings reviewed."),
      has(cites, "P2"),
      has(cites, "2025-09-30"),
    ]);
    await finishRoute(page, "/iq/s/1a-1", outDir, "1a-1-chat.png");
  });
}

async function verify1a2(browser, outDir, errors) {
  await withJourney(browser, "1a-2", ["admin"], errors, async (server, { pageFor }) => {
    const page = await pageFor("admin", allowStatus(402, "/messages"));
    await openIq(page, server.endpoint);
    await send(page, "What is a covenant?");
    await Promise.all([
      has(page, "Stopped"),
      has(page, "90%"),
      has(page, "monthly budget"),
      has(page, "An Admin can raise the budget"),
    ]);
    await finishRoute(page, "/iq/s/1a-2", outDir, "1a-2-stopped.png");
  });
}

async function verify1a10(browser, outDir, errors) {
  await withJourney(browser, "1a-10", ["admin"], errors, async (server, { pageFor }) => {
    const page1 = await pageFor("admin");
    const page2 = await pageFor("admin", allowStatus(409, "/messages"));
    const eventsGlob = "**/connected/iq/sessions/*/events*";
    await openIq(page1, server.endpoint);
    await send(page1, "What is a covenant?");
    await page1.waitForURL(/\/iq\/s\/[0-9a-f]{32}$/u);
    await waitTurnDone(page1, COVENANT_ANSWER);

    await goto(page2, page1.url());
    await has(page2, COVENANT_ANSWER);
    await page2.route(eventsGlob, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ events: [], lastSeq: 0, more: false }),
      }),
    );

    await send(page1, "Second tab turn");
    await waitTurnDone(page1, "Scripted answer.");

    const draft = "Draft preserved across conflict";
    await send(page2, draft);
    await Promise.all([
      has(page2, RELOAD_NOTICE),
      has(page2, "Second tab turn"),
      has(page2, "Scripted answer."),
    ]);
    assert.equal(await questionBox(page2).inputValue(), draft);
    await page2.unroute(eventsGlob);
    await finishRoute(page2, "/iq/s/1a-10", outDir, "1a-10-conflict.png");
  });
}

async function verify1a5(browser, outDir, errors) {
  await withJourney(browser, "1a-5", ["admin"], errors, async (server, { pageFor }) => {
    const chatPage = await pageFor("admin");
    const adminPage = await pageFor("admin");
    await openIq(chatPage, server.endpoint);
    await send(chatPage, "over the hold");
    await Promise.all([
      waitTurnDone(chatPage, "This answer exceeded the hold."),
      has(chatPage, "Stopped"),
      has(chatPage, "charge above its hold"),
      has(chatPage, "An Admin can clear this"),
    ]);
    const sessionUrl = chatPage.url();

    await goto(adminPage, new URL("/iq/admin", server.endpoint).href);
    await adminPage
      .getByRole("heading", { level: 1, name: "IQ administration", exact: true })
      .waitFor();
    await Promise.all([has(adminPage, "Example Admin"), has(adminPage, "charge above its hold")]);
    assert.equal(await btn(adminPage, "Clear").isDisabled(), true);
    await finishRoute(adminPage, "/iq/admin#1a-5", outDir, "1a-5-admin-stops.png");

    await adminPage.getByPlaceholder("Reason to clear").fill("Reviewed over-hold turn");
    assert.equal(await btn(adminPage, "Clear").isDisabled(), false);
    await btn(adminPage, "Clear").click();
    await has(adminPage, "No active stops.");

    await goto(chatPage, sessionUrl);
    await has(chatPage, "OK");
    await send(chatPage, "What is a covenant?");
    await waitTurnDone(chatPage, COVENANT_ANSWER);
  });
}

async function verify1a16(browser, outDir, errors) {
  await withJourney(browser, "1a-16", ["admin"], errors, async (server, { pageFor }) => {
    const page = await pageFor("admin");
    await goto(page, new URL("/iq/admin", server.endpoint).href);
    await page
      .getByRole("heading", { level: 1, name: "IQ administration", exact: true })
      .waitFor();
    await Promise.all([
      has(page, "Unknown holds"),
      has(page, "Analysts"),
      has(page, "Settings"),
      has(page, "charges seen: 6.25% of the hold"),
    ]);
    assert.equal(await btn(page, "Settle").isDisabled(), true);
    await finishRoute(page, "/iq/admin#1a-16", outDir, "1a-16-admin-settle.png");

    await page.getByPlaceholder("Percent").fill("10");
    await page.getByPlaceholder("Reason to settle").fill("Estimated usage");
    assert.equal(await btn(page, "Settle").isDisabled(), false);
    await btn(page, "Settle").click();
    await has(page, "No unknown holds.");
  });
}

async function verifyContinue(browser, outDir, errors) {
  await withJourney(browser, "continue", ["admin"], errors, async (server, { pageFor }) => {
    const page = await pageFor("admin", allowStatus(413, "/messages"));
    await openIq(page, server.endpoint);
    await send(page, "First");
    await page.waitForURL(/\/iq\/s\/[0-9a-f]{32}$/u);
    const sourceUrl = page.url();
    await waitTurnDone(page, "First answer.");

    await send(page, "x".repeat(250));
    await Promise.all([
      has(page, "This chat is too long for its model."),
      btn(page, "Continue in a new chat").waitFor(),
    ]);
    await btn(page, "Continue in a new chat").click();
    await page.waitForURL(isMovedSession(sourceUrl));
    await Promise.all([has(page, OPENING_SUMMARY), has(page, "Key findings: covenants hold.")]);
    await send(page, "Follow up");
    await waitTurnDone(page, "Scripted answer.");
    await finishRoute(page, "/iq/s/continue", outDir, "1a-continue.png");
  });

  await withJourney(browser, "continue-empty", ["admin"], errors, async (server, { pageFor }) => {
    const page = await pageFor("admin");
    const sid = await latestSessionId(page.context(), server.endpoint);
    const sourceUrl = new URL(`/iq/s/${sid}`, server.endpoint).href;
    await goto(page, sourceUrl);
    await btn(page, "Continue in a new chat").waitFor();
    await btn(page, "Continue in a new chat").click();
    await page.waitForURL(isMovedSession(sourceUrl));
    await has(page, OPENING_EMPTY);
    await finishRoute(page, "/iq/s/continue-empty", outDir, null);
  });
}

async function verifyAttachAndAdminRead(browser, outDir, errors) {
  await withJourney(
    browser,
    "attach",
    ["admin", "admin2"],
    errors,
    async (server, { pageFor, contexts }) => {
      const sid = await latestSessionId(contexts.admin, server.endpoint);
      const sessionUrl = new URL(`/iq/s/${sid}`, server.endpoint).href;
      const ownerPage = await pageFor("admin", allowStatus(409, "/files"));
      const readPage = await pageFor("admin2", allowStatus(403, `/sessions/${sid}`));

      await goto(ownerPage, sessionUrl);
      await Promise.all([
        has(ownerPage.locator("header"), "Public"),
        has(ownerPage, "A covenant sets borrower terms."),
      ]);
      assert.equal(await btn(ownerPage, "Attach").isDisabled(), true);

      await attachDoc(ownerPage, "public-note.txt", "Public covenant note.\n", "Public file");
      const attached = ownerPage.getByRole("list", { name: "Attached files", exact: true });
      await has(attached, "public-note.txt");

      await attachDoc(ownerPage, "private-note.txt", "Private desk note.\n", "Private file");
      const modal = ownerPage.getByRole("dialog");
      await Promise.all([
        has(modal, "Make this chat private?"),
        has(modal, PRIVATE_SENTENCE),
        btn(modal, "Start a separate chat").waitFor(),
        btn(modal, "Turn this chat private").waitFor(),
      ]);
      await btn(modal, "Turn this chat private").click();
      await modal.waitFor({ state: "detached" });
      await Promise.all([
        has(ownerPage.locator("header"), "Private"),
        has(attached, "private-note.txt"),
      ]);
      await finishRoute(ownerPage, "/iq/s/attach", outDir, "1a-8-attach.png");

      await goto(readPage, sessionUrl);
      await readPage.getByLabel("Reason to read this chat", { exact: true }).waitFor();
      assert.equal(await btn(readPage, "Read").isDisabled(), true);
      await readPage.getByLabel("Reason to read this chat", { exact: true }).fill("Audit review");
      await btn(readPage, "Read").click();
      await Promise.all([
        has(readPage.locator("header"), "Read only"),
        has(readPage.locator("header"), "Private"),
        has(readPage, "A covenant sets borrower terms."),
        has(readPage, "Attached files"),
        has(readPage, "public-note.txt"),
        has(readPage, "private-note.txt"),
      ]);
      await assertNoForbiddenControls(readPage, FORBIDDEN_READ_CTRL);
      await finishRoute(readPage, "/iq/s/admin-read", outDir, "1a-9-admin-read.png");

      await goto(ownerPage, sessionUrl);
      await Promise.all([
        has(ownerPage, "Admin reads"),
        has(ownerPage, "Second Admin"),
        has(ownerPage, "Audit review"),
      ]);
    },
  );
}

async function verify1a7(browser, outDir, errors) {
  await withJourney(browser, "1a-7", ["admin"], errors, async (server, { pageFor }) => {
    const page = await pageFor("admin", allowStatus(409, "/messages"));
    await openIq(page, server.endpoint);
    assert.equal(
      await page.getByRole("listbox", { name: "Matching companies", exact: true }).count(),
      0,
    );
    await questionBox(page).fill("@Ex");
    const box = page.getByRole("listbox", { name: "Matching companies", exact: true });
    await Promise.all([
      box.getByRole("option", { name: /Example P/u }).first().waitFor(),
      box.getByRole("option", { name: /Example Q/u }).first().waitFor(),
    ]);
    await box.getByRole("option", { name: /Example Q/u }).first().click();
    await has(page.getByRole("list", { name: "Selected topics", exact: true }), "Example Q");

    await send(page, "Summarize Example Q");
    await Promise.all([
      has(page, "Make this chat private?"),
      has(page, PRIVATE_SENTENCE),
      btn(page, "Turn this chat private").waitFor(),
      btn(page, "Start a separate chat").waitFor(),
    ]);
    await finishRoute(page, "/iq/s/1a-7-card", outDir, "1a-7-picker-private.png");

    await btn(page, "Turn this chat private").click();
    await page.waitForURL(/\/iq\/s\/[0-9a-f]{32}$/u);
    const cites = page.getByRole("list", { name: "Sources cited", exact: true });
    await Promise.all([
      has(page.locator("header"), "Private"),
      waitTurnDone(page, "Example Q findings reviewed."),
      has(cites, "Q1"),
      has(cites, "2025-09-30"),
    ]);
    await finishRoute(page, "/iq/s/1a-7-private", outDir, null);
  });
}

await using resources = new AsyncDisposableStack();
const outDir = await prepareOutDir();
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const ch = process.env.CREDIT_OS_PROOF_BROWSER;
const browser = await chromium.launch({ ...(ch ? { channel: ch } : {}), proxy: proxy.settings });
resources.defer(() => browser.close());

const errors = [];
await verify1a1(browser, outDir, errors);
await verify1a2(browser, outDir, errors);
await verify1a10(browser, outDir, errors);
await verify1a5(browser, outDir, errors);
await verify1a16(browser, outDir, errors);
await verifyContinue(browser, outDir, errors);
await verifyAttachAndAdminRead(browser, outDir, errors);
await verify1a7(browser, outDir, errors);

assert.deepEqual(proxy.attempts, [], "Offline proxy intercepted non-loopback traffic");
assert.deepEqual(errors, [], "Expected zero browser console or page errors");
console.log(`PASS iq-proof-1a (${outDir})`);
