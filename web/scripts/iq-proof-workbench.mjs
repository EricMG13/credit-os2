// Cloud Chrome proof for WB-1 through WB-10 against the offline IQ service.
import assert from "node:assert/strict";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { startIqChat, stopIqChat } from "./iq-chat-proof.mjs";
import { createIqArtifacts } from "./iq-proof-harness.mjs";
import { button as btn, checkThemeContrast, filing, park, runGuarded } from "./iq-proof-steps.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const wide = { width: 1440, height: 900 };
const sessionPath = /\/iq\/s\/([0-9a-f]{32})$/u;
const running = "An answer is running. Stop it to send another.";
const figure = "$1,250m";
const publicMemory = "Prefer net leverage ex-leases";
const privateMemory = "Internal desk note";
const privateNotice = "Private memory exists and is not loaded in a public chat";
const has = (scope, text) => scope.getByText(text, { exact: true }).first().waitFor();
const question = (page) => page.getByRole("textbox", { name: "Question", exact: true });
const region = (page, name) => page.getByRole("region", { name, exact: true });
const sidebar = (page) => page.getByRole("navigation", { name: "Chat sessions" });
const inspector = (page) => page.getByRole("complementary", { name: "Chat inspector" });
const heading = (page) => page.getByRole("heading", { name: "IQ", level: 1, exact: true });
const sessionId = (page) => sessionPath.exec(new URL(page.url()).pathname)?.[1];
const iqApi = (suffix) => new URL("/connected/iq/" + suffix, server.endpoint).href;
const sessionApi = (id, leaf = "") => iqApi("sessions/" + id + leaf);
function matchResponse(end, method = "POST") {
  return (res) => new URL(res.url()).pathname.endsWith(end) && res.request().method() === method;
}
const post = (page, url, data) =>
  page.request.post(url, { data, headers: { Origin: new URL(url).origin } });
function allowHttp(status, path) {
  const prefix = `Failed to load resource: the server responded with a status of ${status} (`;
  return (url, text) => text.startsWith(prefix) && path.test(url);
}
let allowedConsole = () => false;
async function withAllowedConsole(predicate, fn) {
  allowedConsole = predicate;
  try {
    return await fn();
  } finally {
    allowedConsole = () => false;
  }
}
async function checkNoSpendDollars(page, allowFigures = []) {
  let text = await page.locator("body").innerText();
  for (const value of allowFigures) {
    assert.ok(text.includes(value), "Expected issuer-source figure: " + value);
    text = text.replaceAll(value, "");
  }
  assert.doesNotMatch(text, /[$£€]|\bUSD\b/iu);
}
async function shot(page, name, allowFigures = []) {
  if (new URL(page.url()).pathname.startsWith("/iq")) await checkNoSpendDollars(page, allowFigures);
  await park(page);
  await artifacts.capture(page, name);
}
async function openIq(page, url = new URL("/iq", server.endpoint).href) {
  await page.goto(url);
  await park(page);
  await heading(page).waitFor();
}
async function noOverflow(page) {
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
}
async function selectTab(page, name) {
  await inspector(page).getByRole("tab", { name, exact: true }).click();
}
async function checkInspectorTabs(page) {
  const toggle = btn(page, "Inspector");
  await toggle.press("Enter");
  const list = inspector(page).getByRole("tablist", { name: "Inspector views" });
  await list.waitFor();
  const tabs = list.getByRole("tab");
  assert.equal(await tabs.count(), 3);
  assert.equal(await tabs.evaluateAll((els) => new Set(els.map((el) => el.offsetTop)).size), 1);
  assert.ok(await list.evaluate((el) => el.scrollWidth <= el.clientWidth));
  await btn(inspector(page), "Close inspector").press("Enter");
  await inspector(page).waitFor({ state: "hidden" });
  assert.equal(await toggle.evaluate((el) => el === document.activeElement), true);
}
async function checkComposerOutline(page) {
  await question(page).focus();
  const [width, color, expected] = await question(page).evaluate(({ form }) => {
    const { outlineWidth, outlineColor } = getComputedStyle(form);
    const forced = matchMedia("(forced-colors: active)").matches;
    form.style.outlineColor = forced ? "Highlight" : "var(--cs-accent)";
    const resolved = getComputedStyle(form).outlineColor;
    form.style.removeProperty("outline-color");
    return [outlineWidth, outlineColor, resolved];
  });
  assert.equal(width, "2px");
  assert.notEqual(color, "rgba(0, 0, 0, 0)");
  assert.equal(color, expected);
}
async function noRawWorkflowLabels(page) {
  const pane = inspector(page);
  const rawLabel = /\bid:|earnings_update/u;
  assert.doesNotMatch(await pane.innerText(), rawLabel);
  const accessible = (await pane.ariaSnapshot()).replaceAll(/^\s*-?\s*\/url:.*$/gmu, "");
  assert.doesNotMatch(accessible, rawLabel);
}
async function fresh(page) {
  await openIq(page);
  const chats = btn(page, "Chats");
  const side = sidebar(page);
  for (const name of ["+ New chat", "Memory", "IQ Admin"]) {
    await side.getByRole("link", { name, exact: true }).waitFor();
  }
  await side.getByRole("searchbox", { name: "Search chats" }).waitFor();
  const welcome = page.locator("section").filter({ hasText: "What are you researching?" });
  await btn(welcome, "Example P").waitFor();
  const chips = welcome.getByRole("button");
  assert.equal(await chips.first().innerText(), "Example P");
  assert.equal(await chips.evaluateAll((els) => new Set(els.map((el) => el.offsetTop)).size), 1);
  const composer = region(page, "Composer");
  for (const name of ["Skills", "Topics", "Attach file", "Send"]) {
    await btn(composer, name).waitFor();
  }
  const forbidden = /\b(?:stage|idea|issuer|publish|plan|evidence|draft|view.first)\b/iu;
  assert.doesNotMatch(await page.locator("main").ariaSnapshot(), forbidden);
  assert.equal(await inspector(page).isVisible(), false);
  await chats.press("Enter");
  await side.waitFor({ state: "hidden" });
  await chats.press("Enter");
  await side.waitFor();
  assert.equal(await chats.evaluate((el) => el === document.activeElement), true);
  await checkInspectorTabs(page);
  await checkThemeContrast(page, "/iq#wb-1");
  const root = page.locator("html");
  for (const theme of ["dark", "dim", "light"]) {
    await root.evaluate((el, value) => el.setAttribute("data-theme", value), theme);
    await checkComposerOutline(page);
    await shot(page, "wb-1-" + (theme === "light" ? "fresh-1440" : theme));
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await openIq(page);
  await side.waitFor();
  await checkInspectorTabs(page);
  await checkThemeContrast(page, "/iq#wb-1-narrow");
  await noOverflow(page);
  await shot(page, "wb-1-narrow-1280");
  await page.emulateMedia({ reducedMotion: "reduce", forcedColors: "active" });
  await checkComposerOutline(page);
  await page.evaluate(() => (document.documentElement.style.zoom = "1.25"));
  await noOverflow(page);
  await page.evaluate(() => (document.documentElement.style.zoom = ""));
  await page.emulateMedia({ reducedMotion: "no-preference", forcedColors: "none" });
  await page.setViewportSize(wide);
  await side.waitFor();
}
function menu(page, kind) {
  return page.getByRole("listbox", { name: kind === "@" ? "Matching topics" : "Stage skills" });
}
async function pick(page, token, name) {
  await question(page).fill(token);
  await menu(page, token[0]).getByRole("option", { name }).first().click();
}
async function send(page, text) {
  await question(page).fill(text);
  await btn(page, "Send").click();
}
async function done(page, text) {
  await has(page, text);
  await page.getByText(running, { exact: true }).waitFor({ state: "hidden" });
}
async function detail(page) {
  const res = await page.request.get(sessionApi(sessionId(page)));
  assert.equal(res.status(), 200);
  return res.json();
}
function accounting(db, id) {
  const select = `SELECT s.context_bytes AS total, c.recorded_base_bytes AS base,
    (SELECT count(*) FROM turn_inputs t JOIN messages m ON m.id = t.message_id
      WHERE m.session_id = s.id) AS turns,
    (SELECT count(*) FROM signal_carry WHERE holder_kind = 'session' AND holder_id = s.id) carried
    FROM sessions s JOIN session_context_state c ON c.session_id = s.id WHERE s.id = ?`;
  return db.prepare(select).get(id);
}
function prepared(db, messageId) {
  return db.prepare("SELECT * FROM turn_inputs WHERE message_id = ?").get(messageId);
}
async function beginStructured(page) {
  const box = question(page);
  const topic = menu(page, "@");
  await box.fill("Compare @ExP on leverage");
  await box.evaluate((el) => {
    el.setSelectionRange(12, 12);
    el.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  });
  const example = topic.getByRole("option", { name: /Example P/u }).first();
  await example.waitFor();
  const [popup, input] = await Promise.all([topic.boundingBox(), box.boundingBox()]);
  assert.ok(popup && input && popup.y + popup.height <= input.y, "Lookup opens above composer");
  await box.evaluate((el) => {
    el.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Enter", isComposing: true, bubbles: true }),
    );
  });
  assert.equal(await topic.isVisible(), true);
  assert.equal(await page.getByRole("list", { name: "Selected topics" }).count(), 0);
  assert.equal(new URL(page.url()).pathname, "/iq");
  await example.click();
  assert.equal(await box.inputValue(), "Compare  on leverage");
  await pick(page, "/0 set", /Set Up Issuer/iu);
  const posted = page.waitForResponse(matchResponse("/messages"));
  await box.fill("Compare on leverage");
  await box.press("Enter");
  const response = await posted;
  assert.ok(response.ok());
  const { skillIds, topicIds, text } = response.request().postDataJSON();
  assert.deepEqual(
    { skillIds, topicIds, text },
    { skillIds: ["set-up-issuer"], topicIds: ["id:xp"], text: "Compare on leverage" },
  );
  await page.waitForURL(sessionPath);
  await has(page, running);
  await btn(page, "Used 1 tool").waitFor();
  server.release("wb-between-tools");
  await done(page, "<b>x</b>");
  return text;
}
async function structured(page, db) {
  const text = await beginStructured(page);
  const snap = await detail(page);
  const [analyst, answer] = snap.messages;
  assert.equal(analyst.body, text);
  const row = prepared(db, answer.id);
  assert.match(row.model_prompt, /^SKILL: \/set-up-issuer id:xp\n/u);
  assert.ok(row.model_prompt.endsWith(text));
  assert.equal(row.input_bytes, Buffer.byteLength(row.model_prompt));
  const { base, total } = accounting(db, sessionId(page));
  assert.ok(total > base + row.input_bytes + Buffer.byteLength(answer.body));
  const today = sidebar(page).locator("section").filter({ hasText: "Today" });
  await today.getByRole("link", { name: text, exact: true }).waitFor();
  const title = "Leverage and refinancing assumptions across the next two reporting periods";
  const header = page.locator("main header");
  await btn(header, text).click();
  await header.getByRole("textbox", { name: "Chat title" }).fill(title);
  await btn(header, "Save").click();
  await today.getByRole("link", { name: title, exact: true }).waitFor();

  const timeline = btn(page, "Used 2 tools");
  assert.equal(await timeline.getAttribute("aria-expanded"), "false");
  await timeline.click();
  const tools = timeline.locator("..").locator("ol");
  for (const tool of ["Read findings", "Check figures"]) {
    const item = tools.getByRole("listitem").filter({ hasText: tool });
    await has(item, "Complete");
  }
  assert.deepEqual(
    snap.toolEvents.map(({ toolName, phase, outcome }) => [toolName, phase, outcome]),
    [
      ["run_findings", "start", null],
      ["run_findings", "end", "ok"],
      ["run_figures", "start", null],
      ["run_figures", "end", "ok"],
    ],
  );
  for (const i of [0, 2]) assert.equal(snap.toolEvents[i].seqKey, snap.toolEvents[i + 1].seqKey);
  const turn = page.getByRole("heading", { level: 2, name: "Bottom line" }).locator("xpath=../..");
  await turn.locator("ul").getByText("Net leverage stands at 4.2x").waitFor();
  const table = region(turn, "Answer table");
  assert.equal(await table.getByRole("columnheader").count(), 5);
  assert.ok(
    await table.evaluate(
      (el) => getComputedStyle(el).overflowX === "auto" && el.scrollWidth > el.clientWidth,
    ),
    "The wide table scrolls inside the transcript",
  );
  assert.equal(await turn.locator("pre code").innerText(), "net_leverage = 4.2x");
  assert.equal(await turn.locator("b").count(), 0);
  assert.equal((await turn.getByText("<b>x</b>", { exact: true }).textContent()).length, 8);
  const cites = turn.getByRole("list", { name: "Sources cited" });
  assert.equal(await cites.getByRole("link").first().getAttribute("href"), "/report/P2");
  assert.ok(
    await turn.evaluate((el) => {
      const cite = el.querySelector('[aria-label="Sources cited"] a');
      const order = el.querySelector("pre").compareDocumentPosition(cite);
      return Boolean(order & Node.DOCUMENT_POSITION_FOLLOWING);
    }),
  );
  await btn(turn, "Copy").first().click();
  await btn(turn, "Copied").waitFor();
  await noOverflow(page);
  await shot(page, "wb-3-structured-tools", [figure]);
  return page.url();
}
async function chooseAttachment(page, name) {
  await btn(region(page, "Composer"), "Attach file").click();
  const dialog = page.getByRole("dialog", { name: "Add a file" });
  await dialog.getByLabel("Attach file", { exact: true }).setInputFiles({
    name,
    mimeType: "text/plain",
    buffer: Buffer.from("Covenant notes for " + name + "\n"),
  });
  return dialog;
}
async function attachment(page) {
  await openIq(page);
  const dialog = await chooseAttachment(page, "workbench.txt");
  assert.equal(await btn(dialog, "Attach").isDisabled(), true);
  await dialog.getByRole("radio", { name: "Public file", exact: true }).check();
  const uploaded = page.waitForResponse(matchResponse("/files"));
  await btn(dialog, "Attach").click();
  const res = await uploaded;
  assert.ok(res.ok());
  assert.equal(res.request().headers()["x-iq-file-mark"], "public");
  await page.waitForURL(sessionPath);
  await inspector(page).getByRole("tab", { name: "Context & Files", selected: true }).waitFor();
  await has(inspector(page), "workbench.txt");
  const { id, rev } = await detail(page);
  const origin = new URL(page.url()).origin;
  const unmarked = await page.request.post(sessionApi(id, "/files"), {
    data: Buffer.from("Unmarked covenant notes."),
    headers: { Origin: origin, "X-IQ-File-Name": "unmarked.txt", "X-IQ-Rev": `${rev}` },
  });
  assert.equal(unmarked.status(), 400);
  assert.equal((await unmarked.json()).error, "unmarked");
  await shot(page, "wb-4-attach-inspector");
}
async function privateAttachment(page) {
  const dialog = await chooseAttachment(page, "private-notes.txt");
  await dialog.getByRole("radio", { name: "Private file", exact: true }).check();
  const elevation = page.getByRole("dialog", { name: "Make this chat private?" });
  const allow = allowHttp(409, /\/sessions\/[0-9a-f]{32}\/files$/u);
  await withAllowedConsole(allow, async () => {
    const [reply] = await Promise.all([
      page.waitForResponse(matchResponse("/files")),
      page.waitForEvent("console", (m) => allow(m.location().url, m.text())),
      btn(dialog, "Attach").click(),
    ]);
    assert.equal(reply.status(), 409);
    await elevation.waitFor();
  });
  await btn(elevation, "Turn this chat private").click();
  await has(page.locator("main header"), "Private");
  await has(inspector(page), "private-notes.txt");
}
async function queue(page) {
  const tray = region(page, "Queued follow-ups");
  await send(page, "Slow workbench turn");
  await has(page, "Working on");
  const { id, rev } = await detail(page);
  assert.equal(await btn(page, "Send").isDisabled(), true);
  const refused = await post(page, sessionApi(id, "/messages"), { rev, text: "Overlap" });
  assert.equal(refused.status(), 409);
  assert.equal((await refused.json()).error, "answer_running");
  const skill = { text: "Queue a skill", skillIds: ["frame-question"] };
  assert.equal((await post(page, sessionApi(id, "/queue"), skill)).status(), 400);
  await question(page).fill("Cancel this follow-up");
  await btn(page, "Queue").click();
  await has(tray, "Cancel this follow-up");
  await tray.getByRole("button", { name: /^Cancel follow-up/u }).click();
  await tray.waitFor({ state: "hidden" });
  await pick(page, "@ExP", /Example P/u);
  await question(page).fill("Check maturities next");
  const queued = page.waitForResponse(matchResponse("/queue"));
  await btn(page, "Queue").click();
  assert.equal((await queued).status(), 201);
  await has(tray, "Check maturities next");
  await shot(page, "wb-5-queue-tray");
  server.release("wb-slow");
  await done(page, "Maturities wall peaks in 2029.");
  assert.equal((await detail(page)).messages.at(-1).pins[0]?.key, "id:xp");
  await send(page, "Second slow turn");
  await has(page, "Partial");
  await question(page).fill("Resume after stop");
  await btn(page, "Queue").click();
  await has(tray, "Resume after stop");
  await btn(page, "Stop").click();
  await has(tray, "Queue paused");
  server.release("wb-stop");
  await btn(tray, "Resume queue").click();
  await done(page, "Queued follow-up resumed cleanly.");
}
async function memory(page, db) {
  const chat = page.url();
  await sidebar(page).getByRole("link", { name: "Memory", exact: true }).click();
  const form = page.getByRole("form", { name: "Add memory" });
  const publicRevisions = [];
  for (const [name, text] of [
    ["Public", publicMemory],
    ["Private", privateMemory],
  ]) {
    await form.getByRole("textbox", { name: "New memory" }).fill(text);
    await form.getByRole("radio", { name, exact: true }).check();
    const saved = page.waitForResponse(matchResponse("/memory"));
    await btn(form, "Add memory").click();
    const reply = await saved;
    assert.equal(reply.status(), 201);
    const { id, rev } = await reply.json();
    if (name === "Public") publicRevisions.push([id, rev]);
    await has(page.getByRole("list", { name: "Saved memories" }), text);
  }
  const notice = page.getByRole("status", { name: "Private memory notice" });
  await notice.waitFor();
  assert.ok((await notice.innerText()).includes(privateNotice));
  await shot(page, "wb-6-memory");
  await openIq(page, chat);
  await selectTab(page, "Context & Files");
  const pane = inspector(page);
  await pane.getByText(/1 active entry/u).waitFor();
  await has(pane, privateNotice + ".");
  assert.equal(accounting(db, sessionId(page)).carried, 0);
  await send(page, "Verify loaded memory");
  await done(page, "Public memory active.");
  const first = prepared(db, (await detail(page)).messages.at(-1).id);
  assert.deepEqual(JSON.parse(first.memory_revs), publicRevisions);
  const made = await post(page, iqApi("memory"), {
    label: "public",
    text: "Include cash interest coverage",
  });
  assert.equal(made.status(), 201);
  const updated = await made.json();
  publicRevisions.push([updated.id, updated.rev]);
  const { id, rev } = await detail(page);
  const prior = accounting(db, id);
  // An unprepared prompt would fit the fixture's 8 KiB above its system and tool baseline.
  const charsThatFit = Math.floor((prior.base + 8192 - prior.total) / 2);
  assert.ok(charsThatFit > 0);
  const text = "é".repeat(charsThatFit);
  const refused = await post(page, sessionApi(id, "/messages"), { rev, text });
  assert.equal(refused.status(), 413);
  assert.equal((await refused.json()).error, "will_not_fit");
  assert.deepEqual(accounting(db, id), prior);
  assert.equal((await detail(page)).rev, rev + 1);
  await openIq(page, chat);
  await send(page, "Verify loaded memory");
  await done(page, "Updated memory active.");
  const answer = (await detail(page)).messages.at(-1);
  const second = prepared(db, answer.id);
  assert.deepEqual(JSON.parse(second.memory_revs), publicRevisions);
  assert.equal(second.input_bytes, Buffer.byteLength(second.model_prompt));
  assert.equal(
    accounting(db, id).total,
    prior.total + second.input_bytes + Buffer.byteLength(answer.body),
  );
}
async function draftPrefill(page) {
  await openIq(page);
  await pick(page, "/3 earn", /Earnings Refresh/u);
  await pick(page, "@ExP", /Example P/u);
  await btn(page, "Check evidence").click();
  await region(page, "Evidence check").waitFor();
  await question(page).fill("Compare the reported margin");
  await question(page).press("Enter");
  await has(region(page, "Workflow plan"), "Earnings Refresh · Example P");
  assert.equal(await question(page).inputValue(), "Compare the reported margin");
  await noRawWorkflowLabels(page);

  await openIq(page);
  await pick(page, "/3 earn", /Earnings Refresh/u);
  await pick(page, "@ExZ", /Example Z/u);
  await btn(page, "Check evidence").click();
  await btn(region(page, "Evidence check"), "Draft a new run").click();
  const draft = region(page, "Run drafts");
  await has(draft, "Example Z");
  await has(draft, "Earnings update");
  await noRawWorkflowLabels(page);
  const startLink = draft.getByRole("link", { name: "Open Start run", exact: true });
  const url = new URL(await startLink.getAttribute("href"), server.endpoint);
  assert.equal(url.pathname, "/start");
  assert.equal(url.searchParams.get("issuer"), "name:Example Z");
  assert.equal(url.searchParams.get("purpose"), "earnings_update");
  const conflict = new URL(url);
  conflict.searchParams.set("issuer", "name:Wrong Issuer");
  conflict.searchParams.set("purpose", "lite_credit_assessment");
  const lookupDraft = matchResponse("/run-drafts/" + url.searchParams.get("draft"), "GET");
  const [popup] = await Promise.all([page.context().waitForEvent("page"), startLink.click()]);
  try {
    await popup.waitForURL(url.href);
    await popup.setViewportSize(wide);
    const issuer = popup.getByLabel("Issuer name", { exact: true });
    const date = popup.getByLabel("As-of date", { exact: true });
    const purpose = popup.getByRole("radio", { name: "Earnings Update", exact: true });
    for (const target of [url, conflict]) {
      if (target === conflict) {
        const lookup = popup.waitForResponse(lookupDraft);
        await popup.goto(conflict.href);
        assert.equal((await lookup).status(), 200);
      }
      assert.equal(await issuer.inputValue(), "Example Z");
      assert.equal(await date.inputValue(), "");
      assert.equal(await btn(popup, "Submit run").count(), 0);
      if (target === url) await shot(popup, "wb-7-start-prefill");
      await date.fill("2026-09-30");
      await popup.getByLabel("Documents", { exact: true }).setInputFiles(fileURLToPath(filing));
      await btn(popup, "Continue to purpose").click();
      assert.equal(await purpose.isChecked(), true);
      assert.equal(await btn(popup, "Submit run").count(), 0);
    }
  } finally {
    await popup.close();
  }
}
async function failures(page, chatUrl) {
  const paths = [
    ["**/connected/iq/sessions/*/queries", 500, "Could not load outbound queries."],
    ["**/connected/iq/sessions/*/drafts", 500, "Could not load drafts."],
    ["**/connected/iq/topics*", 404, "Topic lookup unavailable."],
    ["**/connected/iq/admin/mcp-servers", 500, "Could not load MCP servers."],
  ];
  for (const [glob, status, message] of paths) {
    await page.route(glob, (route) =>
      route.fulfill({ status, json: { error: "proof_failure", message } }),
    );
  }
  const serverError = allowHttp(500, /\/(?:queries|drafts|mcp-servers)$/u);
  const missingTopic = allowHttp(404, /\/topics\?/u);
  const expectedError = (url, text) => serverError(url, text) || missingTopic(url, text);
  try {
    await withAllowedConsole(expectedError, async () => {
      await openIq(page, chatUrl);
      await selectTab(page, "Activity & Workflow");
      for (const [, , message] of paths.slice(0, 2)) {
        await has(inspector(page).getByRole("alert"), message);
      }
      await question(page).fill("@Ex");
      await has(region(page, "Composer").getByRole("alert"), "Topic lookup unavailable.");
      await heading(page).waitFor();
      await page.goto(new URL("/iq/admin", server.endpoint).href);
      await has(page.getByRole("alert"), "Could not load MCP servers.");
    });
  } finally {
    for (const [glob] of paths) await page.unroute(glob);
  }
  await withAllowedConsole(allowHttp(409, /\/mcp-servers$/u), async () => {
    const gated = page.waitForResponse(matchResponse("/admin/mcp-servers", "GET"));
    await page.reload();
    const response = await gated;
    assert.equal(response.status(), 409);
    assert.equal((await response.json()).error, "feature_off");
    await page.getByRole("heading", { name: "IQ administration", exact: true }).waitFor();
  });
  assert.doesNotMatch(await page.locator("main").innerText(), /\bmcp\b/iu);
}
async function retry(page) {
  await openIq(page);
  await pick(page, "/2 frame", /Frame Question/u);
  await pick(page, "@ExP", /Example P/u);
  await send(page, "Frame the refinancing question");
  await page.waitForURL(sessionPath);
  await btn(page, "Retry").waitFor();
  const first = (await detail(page)).messages.at(-1);
  assert.equal(first.state, "interrupted");
  assert.equal(first.isChainStep, false);
  assert.deepEqual(first.skillIds, ["frame-question"]);
  const retried = page.waitForResponse(matchResponse("/messages"));
  await btn(page, "Retry").click();
  const payload = (await retried).request().postDataJSON();
  assert.equal(payload.text, "Frame the refinancing question");
  assert.deepEqual(payload.skillIds, first.skillIds);
  const expected = first.pins.map(({ key }) => key);
  assert.deepEqual(payload.topicIds, expected);
  assert.ok(payload.topicIds.length > 0);
  await done(page, "Ordinary retry kept the issuer and skill.");

  await openIq(page);
  await pick(page, "/1 whats", /Whats Changed/u);
  await pick(page, "@ExP", /Example P/u);
  await btn(page, "Check evidence").click();
  await region(page, "Evidence check").waitFor();
  const intent = "Compare leverage on a consistent basis";
  await question(page).fill(intent);
  await question(page).press("Enter");
  const plan = region(page, "Workflow plan");
  await has(plan, "What's Changed · Example P");
  await btn(plan, "Start").click();
  const chain = region(page, "Chain");
  const continued = page.waitForResponse(matchResponse("/continue"));
  await btn(chain, "Continue").click();
  const { stepPrompt } = (await continued).request().postDataJSON();
  assert.equal(stepPrompt, intent);
  await has(chain, "Stopped");
  const last = (await detail(page)).messages.at(-1);
  assert.equal(last.state, "interrupted");
  assert.equal(last.isChainStep, true);
  assert.equal(await btn(page, "Retry").count(), 0);
  await btn(chain, "Resume step").click();
  await done(page, "Example P prior-period changes reviewed.");
}
async function audit(page, chatUrl) {
  await withAllowedConsole(allowHttp(403, /\/sessions\/[0-9a-f]{32}$/u), async () => {
    await openIq(page, chatUrl);
    await page.getByText(/will be logged for the chat owner/u).waitFor();
  });
  await page.getByLabel("Reason to read this chat", { exact: true }).fill("Workbench audit proof");
  const read = page.waitForResponse(matchResponse("/read"));
  await btn(page, "Read").click();
  const payload = await (await read).json();
  const keys = Object.keys(payload).sort();
  assert.deepEqual(keys, ["budget", "files", "id", "label", "lastSeq", "messages", "rev", "state"]);
  await page.getByRole("status", { name: "Audit read notice" }).waitFor();
  await page.getByRole("heading", { name: "Bottom line", level: 2 }).waitFor();
  await page.getByRole("table").waitFor();
  assert.equal(await page.locator("pre code").innerText(), "net_leverage = 4.2x");
  const main = page.locator("main");
  const forbidden = /\b(?:send|attach|stop|continue|copy|use)\b/iu;
  for (const role of ["button", "link", "textbox", "checkbox", "radio", "combobox"]) {
    assert.equal(await main.getByRole(role, { name: forbidden }).count(), 0);
  }
  const sources = main.getByRole("list", { name: "Sources cited" });
  await sources.waitFor();
  assert.ok((await sources.getByRole("listitem").count()) > 0);
  assert.equal(await sources.getByRole("link").count(), 0);
  await shot(page, "wb-10-admin-audit", [figure]);
}
async function openPage(context) {
  const page = await context.newPage();
  await page.setViewportSize(wide);
  return page;
}
function watchErrors(context, errors) {
  context.on("weberror", (error) => errors.push("pageerror: " + error.error().message));
  context.on("console", (message) => {
    if (message.type() !== "error") return;
    const url = message.location().url;
    if (!allowedConsole(url, message.text())) {
      errors.push("console.error (" + url + "): " + message.text());
    }
  });
}

await using resources = new AsyncDisposableStack();
const artifacts = await createIqArtifacts();
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const channel = process.env.CREDIT_OS_PROOF_BROWSER;
const browser = await chromium.launch({ ...(channel ? { channel } : {}), proxy: proxy.settings });
resources.defer(() => browser.close());
const server = await startIqChat("workbench");
resources.defer(() => stopIqChat(server));
const db = new DatabaseSync(path.resolve(server.root, "../accounts/iq.db"), { readOnly: true });
resources.defer(() => db.close());
const owner = await server.context(browser, "admin");
await owner.grantPermissions(["clipboard-read", "clipboard-write"]);
const admin = await server.context(browser, "admin2");
const guards = await Promise.all([installOfflineGuard(owner), installOfflineGuard(admin)]);
const errors = [];
for (const context of [owner, admin]) watchErrors(context, errors);
await runGuarded(async () => {
  const page = await openPage(owner);
  await fresh(page);
  const structuredChat = await structured(page, db);
  await attachment(page);
  const attachedChat = page.url();
  await queue(page);
  await memory(page, db);
  await privateAttachment(page);
  await draftPrefill(page);
  await failures(page, attachedChat);
  await retry(page);
  await audit(await openPage(admin), structuredChat);
}, guards);
assert.deepEqual(errors, [], "Expected zero unexpected console or page errors");
console.log("PASS iq-proof-workbench (" + artifacts.directory + ")");
