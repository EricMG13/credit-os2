// Cloud Chrome proof for the Research Notes portions of AE-5 and AE-6.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { proofRevision } from "./iq-proof-harness.mjs";
import { checkThemeContrast, park, runGuarded } from "./iq-proof-steps.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const project = fileURLToPath(new URL("../../", import.meta.url));
const pythonBin = process.platform === "win32" ? "Scripts/python.exe" : "bin/python";
const python = path.join(project, ".venv", pythonBin);
const seed = fileURLToPath(new URL("./iq-proof-p4-research-notes-seed.py", import.meta.url));
const widths = [1024, 1280, 1360, 1440];
const themes = ["light", "dark", "dim"];
const modes = ["Ask", "Note", "Compare", "Published"];
const height = 900;
const notesPath = "/connected/iq/notes";
const draftTitle = "PrimaryCo Liquidity Review";
const draftText = "Leverage at 4.2x; targets ~3.5x by 2028.";
const editedText = draftText + " Monitor liquidity.";
const webUnavailable = "Web search is not enabled in this workbench.";
const policyHold = "Publication is on hold until the owner’s publication policy is approved.";
const question = "What is Alder Foods' published guidance for 2027?";
const sessionPath = (id) => `/connected/iq/sessions/${id}`;
const publishedTitle = "Published Sector View";
const publishedText = "Covenant headroom remains adequate at 3.8x.";
const screenshots = {
  ask: "rn-ask-1440-light.png",
  lock: "rn-mnpi-lock-1360-dark.png",
  split: "rn-split-1440-dim.png",
  note: "rn-note-1024-light.png",
};

const named = (scope, role, name) => scope.getByRole(role, { name, exact: true });
const button = (scope, name) => named(scope, "button", name);
const text = (scope, value) => scope.getByText(value, { exact: true });
const tabs = (page) => named(page, "tablist", "Research Notes modes");
const tab = (page, name) => named(tabs(page), "tab", name);
const composer = (page) => named(page, "region", "Composer");
const search = (page) => named(composer(page), "group", "Search options");
const noteText = (page) => named(page, "textbox", "Note text");
const noteRoute = (id) => `/research-notes?note=${id}`;

async function startSeedService(resources) {
  const ws = await mkdtemp(path.join(tmpdir(), "iq-p4-10-"));
  resources.defer(() => rm(ws, { recursive: true, force: true }));
  const env = { PYTHONPATH: [project, path.join(project, "src")].join(path.delimiter) };
  for (const key of ["PATH", "LANG", "TMPDIR", "TMP", "TEMP", "SystemRoot", "LOCALAPPDATA"]) {
    if (process.env[key] !== undefined) env[key] = process.env[key];
  }
  const args = [seed];
  for (const name of ["root", "accounts-dir", "host-private-dir", "shared-catalog-dir"]) {
    args.push(`--${name}`, path.join(ws, name));
  }
  const child = spawn(python, args, { cwd: project, env, stdio: ["ignore", "pipe", "pipe"] });
  let stderr = "";
  child.stderr.setEncoding("utf8").on("data", (chunk) => {
    stderr = (stderr + chunk).slice(-8000);
  });
  const exited = new Promise((resolve, reject) => {
    child.once("error", reject).once("close", resolve);
  });
  resources.defer(async () => {
    if (child.exitCode === null && child.signalCode === null) child.kill();
    const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
    await exited.finally(() => clearTimeout(timer));
  });
  const lines = createInterface({ input: child.stdout });
  let timer;
  try {
    const line = await Promise.race([
      new Promise((resolve) => lines.once("line", resolve)),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error(`Proof seed timed out. ${stderr}`)), 30000);
      }),
      exited.then((code) => {
        throw new Error(`Proof seed exited (${code}). ${stderr}`);
      }),
    ]);
    return parseSeed(line);
  } finally {
    clearTimeout(timer);
    lines.close();
    child.stdout.resume();
  }
}

function parseSeed(line) {
  let data;
  try {
    data = JSON.parse(line);
  } catch {
    // A parser message could expose a token from the announcement.
    throw new Error("Invalid JSON from the Research Notes proof seed");
  }
  assert.ok(
    /^http:\/\/127\.0\.0\.1:\d+\/$/u.test(data?.endpoint) &&
      [data.draftNoteId, data.pubNoteId, data.privateNoteId].every(
        (id) => Number.isSafeInteger(id) && id > 0,
      ) &&
      [data.publicSessionId, data.lockedSessionId].every((id) => /^[a-f0-9]{32}$/u.test(id)) &&
      [data.tokens?.admin, data.tokens?.other].every((token) => /^[\w-]{43}$/u.test(token)),
    "Invalid Research Notes proof seed announcement",
  );
  return data;
}

async function signedInContext(resources, browser, endpoint, token) {
  const viewport = { width: 1440, height };
  const context = await browser.newContext({ viewport, serviceWorkers: "block" });
  resources.defer(() => context.close());
  const cookie = { name: "credit_os_session", value: token, url: endpoint, httpOnly: true };
  await context.addCookies([cookie]);
  return context;
}

function isPublishRefusal(message, publishUrl) {
  const refused = /^Failed to load resource: the server responded with a status of 422\b/u;
  const { url } = message.location();
  return message.type() === "error" && url === publishUrl && refused.test(message.text());
}

function watchErrors(page, errors, expected) {
  page.on("pageerror", (error) => errors.push(`pageerror: ${error.message}`));
  page.on("console", (message) => {
    if (message.type() !== "error" || isPublishRefusal(message, expected.publishUrl)) return;
    errors.push(`console.error (${message.location().url}): ${message.text()}`);
  });
}

async function visit(page, endpoint, route) {
  const response = await page.goto(new URL(route, endpoint).href);
  assert.equal(response?.status(), 200, `Open ${route}`);
  await park(page);
}

async function theme(page, value) {
  // The app reads this preference on navigation. Apply it to the current page as well.
  await page.evaluate((choice) => {
    localStorage.setItem("credit-os:theme", choice);
    document.documentElement.dataset.theme = choice;
  }, value);
}

async function capture(page, out, name, value) {
  await park(page);
  await page.locator(`html[data-theme="${value}"]`).waitFor();
  await page.screenshot({ path: path.join(out, name), animations: "disabled" });
}

async function verifyModes(page) {
  for (const name of modes) await tab(page, name).waitFor();
  assert.equal(await tabs(page).getByRole("tab").count(), modes.length);
  assert.equal(await tab(page, "Ask").getAttribute("aria-selected"), "true");
}

function publishedDetails(page, title) {
  return named(page, "region", "Published notes")
    .locator("details")
    .filter({ has: page.locator("summary").and(text(page, title)) });
}

async function verifyNavigation(page, endpoint) {
  await visit(page, endpoint, "/");
  const link = named(named(page, "navigation", "Areas"), "link", "Research Notes");
  await link.waitFor();
  assert.equal(await link.getAttribute("href"), "/iq");
  await link.click();
  await page.waitForURL(new URL("/iq", endpoint).href);
  await park(page);
  await verifyModes(page);
  await visit(page, endpoint, "/research-notes");
  await verifyModes(page);
  const sidebar = named(page, "navigation", "Chat sessions");
  const filters = named(sidebar, "group", "Research note filters");
  const list = named(sidebar, "list", "Research notes");
  for (const name of ["My Drafts", "Review Due", "Published"]) await text(filters, name).waitFor();
  await button(list, draftTitle).waitFor();
  await text(filters, "Published").click();
  await button(list, publishedTitle).waitFor();

  await tab(page, "Published").click();
  const edition = publishedDetails(page, publishedTitle);
  await edition.locator("summary").click();
  await text(edition, publishedText).waitFor();
}

async function assertWebBlocked(page, reason = webUnavailable) {
  const web = button(search(page), "Web search");
  await web.waitFor();
  await text(composer(page), reason).waitFor();
  assert.equal(await web.evaluate((element) => element.disabled), true);
  assert.equal(await web.getAttribute("aria-pressed"), "false");
  assert.equal(
    await web.evaluate((element) =>
      document.getElementById(element.getAttribute("aria-describedby"))?.textContent?.trim(),
    ),
    reason,
  );
  assert.equal(
    await text(composer(page), webUnavailable).count(),
    Number(reason === webUnavailable),
  );
}

async function assertNoWebMode(page) {
  assert.equal(
    await page
      .getByText(/general chat mode|web search (?:is on|will be used|was (?:just )?used)/iu)
      .count(),
    0,
  );
}

async function verifySearchPresses(page, endpoint, id, enableInReply) {
  const api = sessionPath(id);
  const poll = (url) => url.pathname === `${api}/events` && url.searchParams.get("wait") === "25";
  const routeSearch = async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    if (poll(new URL(route.request().url()))) return;
    const response = await route.fetch();
    const json = await response.json();
    assert.equal(json.capabilities.webSearch, false);
    json.capabilities.webSearch = true;
    await route.fulfill({ response, json });
  };
  const requests = new Set();
  const started = (request) => requests.add(request);
  const finished = (request) => requests.delete(request);
  page.on("request", started);
  page.on("requestfinished", finished);
  page.on("requestfailed", finished);
  const match = (url) => poll(url) || (enableInReply && url.pathname === api && url.search === "");
  await page.route(match, routeSearch);
  const loaded = Date.now();
  try {
    await page.bringToFront();
    await visit(page, endpoint, `/iq/s/${id}`);
    const box = named(composer(page), "textbox", "Question");
    const cos = button(search(page), "Credit OS");
    const web = button(search(page), "Web search");
    await box.fill(question);
    const deadline = Date.now() + 5000;
    while (requests.size !== 1 || !poll(new URL([...requests][0].url()))) {
      assert.ok(
        Date.now() < deadline,
        "Expected one held event poll and no other pending requests",
      );
      await page.waitForTimeout(20);
    }

    const traffic = [];
    const record = (request) => traffic.push([request.method(), request.url()]);
    page.on("request", record);
    async function quiet(action) {
      traffic.length = 0;
      await action?.();
      await page.waitForTimeout(1000);
      assert.deepEqual(traffic, []);
      assert.ok(Date.now() - loaded < 50000);
    }

    const keyPress = (key, code) => async () => {
      await cos.press("Tab");
      console.log(
        "Focus after Tab",
        await page.evaluate(
          () =>
            document.activeElement?.getAttribute("aria-label") ||
            document.activeElement?.textContent?.trim() ||
            document.activeElement?.tagName,
        ),
      );
      if (!enableInReply)
        assert.equal(await web.evaluate((el) => el === document.activeElement), false);
      const event = { key, code, bubbles: true, cancelable: true };
      await web.dispatchEvent("keydown", event);
      await web.dispatchEvent("keyup", event);
    };
    try {
      await quiet();
      for (const cosOn of enableInReply ? [true] : [true, false]) {
        assert.equal(await cos.getAttribute("aria-pressed"), String(cosOn));
        assert.equal(await web.getAttribute("aria-pressed"), "false");
        if (enableInReply) {
          assert.equal(await web.isEnabled(), true);
          assert.equal(await text(composer(page), webUnavailable).count(), 0);
        } else await assertWebBlocked(page);
        await assertNoWebMode(page);
        let pressed = false;
        const pointer = async () => {
          const hit = await web.boundingBox();
          assert.ok(hit);
          await page.mouse.click(hit.x + hit.width / 2, hit.y + hit.height / 2);
        };
        for (const action of [pointer, keyPress("Enter", "Enter"), keyPress(" ", "Space")]) {
          if (enableInReply) pressed = !pressed;
          await quiet(async () => {
            await action();
            assert.equal(await web.getAttribute("aria-pressed"), String(pressed));
          });
          assert.equal(await web.getAttribute("aria-pressed"), String(pressed));
          assert.equal(await box.inputValue(), question);
          await assertNoWebMode(page);
        }
        if (cosOn && !enableInReply) await cos.click();
      }
      if (!enableInReply) {
        for (const pressed of ["true", "false", "true"]) {
          await cos.click();
          assert.equal(await cos.getAttribute("aria-pressed"), pressed);
          await assertWebBlocked(page);
          assert.equal(await box.inputValue(), question);
          for (const name of ["Skills", "Topics", "Attach file"]) {
            assert.equal(await button(composer(page), name).isEnabled(), true);
          }
        }
      }
    } finally {
      page.off("request", record);
    }
  } finally {
    await page.unroute(match, routeSearch);
    page.off("request", started);
    page.off("requestfinished", finished);
    page.off("requestfailed", finished);
  }
}

async function verifyBlockedNavigation(page, id, title) {
  const route = `/iq/s/${id}`;
  const api = new URL(sessionPath(id), page.url()).href;
  const release = Promise.withResolvers();
  const hold = async (intercepted) => {
    if (intercepted.request().method() !== "GET") return intercepted.fallback();
    await release.promise;
    const response = await intercepted.fetch();
    assert.equal(response.status(), 200);
    const json = await response.json();
    assert.equal(json.id, id);
    assert.equal(json.capabilities.webSearch, false);
    await intercepted.fulfill({ response, json: { ...json, title } });
  };
  await page.route(api, hold);
  try {
    const isRead = (request) => request.method() === "GET" && request.url() === api;
    const sidebar = named(page, "navigation", "Chat sessions");
    await Promise.all([page.waitForRequest(isRead), sidebar.locator(`a[href="${route}"]`).click()]);
    await page.waitForURL(new URL(route, api).href);
    if (await button(search(page), "Web search").count()) await assertWebBlocked(page);

    const read = page.waitForResponse((response) => isRead(response.request()));
    release.resolve();
    assert.equal((await read).status(), 200);
    await text(page.locator("header"), title).waitFor();
    await assertWebBlocked(page);
  } finally {
    release.resolve();
    await page.unroute(api, hold);
  }
}

async function verifySearch(page, { endpoint, publicSessionId, lockedSessionId }, out) {
  const api = sessionPath(publicSessionId);
  const route = `/iq/s/${publicSessionId}`;
  function record({ rev, lastSeq, messages, queued }) {
    return [rev, lastSeq, messages.length, queued.items.length];
  }
  const chat = async () => {
    const response = await page.request.get(new URL(api, endpoint).href);
    assert.equal(response.status(), 200);
    return record(await response.json());
  };
  const before = await chat();
  await verifySearchPresses(page, endpoint, publicSessionId, false);
  assert.deepEqual(await chat(), before);
  const queries = await page.request.get(new URL(`${api}/queries`, endpoint).href);
  assert.equal(queries.status(), 200);
  assert.deepEqual((await queries.json()).queries, []);
  const second = await jsonRequest(page, "/connected/iq/sessions", {});
  assert.equal(second.status, 201);
  await visit(page, endpoint, route);
  await assertWebBlocked(page);
  await assertNoWebMode(page);
  await verifyBlockedNavigation(page, second.data.id, "Second public chat");
  await verifyBlockedNavigation(page, publicSessionId, "First public chat");
  await verifySearchPresses(page, endpoint, publicSessionId, true);

  await page.setViewportSize({ width: 1360, height });
  await theme(page, "dark");
  await visit(page, endpoint, `/iq/s/${lockedSessionId}`);
  await composer(page)
    .getByRole("status")
    .filter({ hasText: /^An attachment was flagged as confidential$/u })
    .waitFor();
  await assertWebBlocked(page, "An attachment was flagged as confidential");
  await capture(page, out, screenshots.lock, "dark");
  await page.setViewportSize({ width: 1440, height });
  await theme(page, "light");
}

async function clickAndRead(page, control, method, route, status) {
  const url = new URL(route, page.url()).href;
  const [response] = await Promise.all([
    page.waitForResponse((res) => res.url() === url && res.request().method() === method),
    button(page, control).click(),
  ]);
  assert.equal(response.status(), status, `${method} ${route}`);
  return response.json();
}

async function jsonRequest(page, route, body) {
  return page.evaluate(
    async ({ url, body }) => {
      const response = await fetch(url, {
        method: body === undefined ? "GET" : "POST",
        headers: body === undefined ? {} : { "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
        redirect: "error",
      });
      return { status: response.status, data: await response.json() };
    },
    { url: route, body },
  );
}

async function verifySplit(page, out) {
  const split = button(page, "Show Ask beside note");
  const ask = named(page, "region", "Ask alongside note");
  await theme(page, "dim");
  await split.click();
  assert.equal(await split.getAttribute("aria-pressed"), "true");
  await ask.waitFor();
  const [left, right] = await Promise.all([noteText(page).boundingBox(), ask.boundingBox()]);
  assert.ok(left && right, "Ask and the editor are visible");
  assert.ok(left.x + left.width <= right.x, "The editor is to the left of Ask");
  assert.ok(left.y < right.y + right.height && right.y < left.y + left.height);
  await capture(page, out, screenshots.split, "dim");
  await split.click();
  assert.equal(await split.getAttribute("aria-pressed"), "false");
  await ask.waitFor({ state: "hidden" });
  await theme(page, "light");
}

async function verifyDraft(page, { endpoint, draftNoteId }, expected, out) {
  const route = noteRoute(draftNoteId);
  const api = `${notesPath}/${draftNoteId}`;
  await visit(page, endpoint, route);
  await named(page, "heading", "Note editor").waitFor();
  await noteText(page).waitFor();
  assert.equal(await noteText(page).inputValue(), draftText);
  const reconciliation = page.locator("section").filter({
    has: named(page, "heading", "Analyst reconciliation"),
  });
  await text(reconciliation, "Analyst prose — unchecked").waitFor();
  await verifySplit(page, out);

  await noteText(page).fill(editedText);
  const save = await clickAndRead(page, "Save draft", "PATCH", api, 200);
  assert.equal(save.text, editedText);
  await visit(page, endpoint, route);
  await noteText(page).waitFor();
  assert.equal(await noteText(page).inputValue(), editedText);
  const linked = await jsonRequest(page, "/connected/iq/sessions", { ideaId: draftNoteId });
  assert.equal(linked.status, 201);
  await visit(page, endpoint, `/iq/s/${linked.data.id}`);
  await assertWebBlocked(page);
  const detail = (await jsonRequest(page, sessionPath(linked.data.id))).data;
  assert.deepEqual([detail.webLocked, detail.webLockReason], [false, null]);
  await tab(page, "Note").click();
  const checks = named(page, "form", "Pre-publish checks");
  await text(checks, policyHold).waitFor();
  assert.equal(await button(checks, "Publish").isEnabled(), true);
  assert.doesNotMatch(await checks.innerText(), /private|confidential|locked|scan|web search/iu);
  const before = (await jsonRequest(page, api)).data;
  const publishPath = `${api}/publish`;
  expected.publishUrl = new URL(publishPath, endpoint).href;
  let publishPosts = 0;
  const countPublish = (request) => {
    const pathname = new URL(request.url()).pathname;
    if (
      request.method() === "POST" &&
      pathname.startsWith(`${notesPath}/`) &&
      pathname.endsWith("/publish")
    ) {
      publishPosts += 1;
    }
  };
  page.on("request", countPublish);
  try {
    const [, publish] = await Promise.all([
      page.waitForEvent("console", {
        predicate: (message) => isPublishRefusal(message, expected.publishUrl),
        timeout: 10000,
      }),
      clickAndRead(page, "Publish", "POST", publishPath, 422),
    ]);
    assert.equal(publish.error, "owner_decisions_pending");
    await button(checks, "Publish").and(checks.locator(":disabled")).waitFor();
    await checks.locator('[aria-live="polite"]').filter({ hasText: policyHold }).waitFor();
    assert.equal(await text(checks, policyHold).count(), 1);
    assert.equal(await checks.getByRole("alert").count(), 0);
    assert.doesNotMatch(await checks.innerText(), /private|confidential|locked|scan|web search/iu);
    assert.equal(publishPosts, 1);
    const after = (await jsonRequest(page, api)).data;
    for (const field of ["rev", "text", "status"]) assert.equal(after[field], before[field]);
    assert.equal(after.status, "draft");
  } finally {
    page.off("request", countPublish);
    expected.publishUrl = undefined;
  }
}

async function verifyPublished(page, { endpoint, pubNoteId }) {
  const route = noteRoute(pubNoteId);
  const api = `${notesPath}/${pubNoteId}`;
  await visit(page, endpoint, route);
  await text(page, "Published edition").waitFor();
  const draft = await clickAndRead(page, "Create new draft revision", "POST", notesPath, 201);
  assert.ok(Number.isSafeInteger(draft.id) && draft.id > 0 && draft.id !== pubNoteId);
  assert.equal(draft.supersedes_id, pubNoteId);
  assert.equal(draft.status, "draft");
  assert.equal(await noteText(page).inputValue(), publishedText);
  const current = await jsonRequest(page, api);
  assert.equal(current.status, 200);
  assert.equal(current.data.status, "published");
  const withdrawn = await jsonRequest(page, `${api}/withdraw`, { rev: current.data.rev });
  assert.equal(withdrawn.status, 200);
  assert.equal(withdrawn.data.status, "withdrawn");
  assert.equal(withdrawn.data.rev, current.data.rev + 1);
  await page.reload();
  await text(page, "Withdrawn edition").waitFor();
  await park(page);
  await tab(page, "Published").click();
  // The private published note remains, so the absence assertion waits on the live list.
  await publishedDetails(page, "Private Liquidity Review").waitFor();
  assert.equal(await publishedDetails(page, publishedTitle).count(), 0);
}

async function verifyEntitlement(other, { endpoint, pubNoteId, privateNoteId }) {
  // Use the other context's cookies without logging the expected 403 to the page console.
  const read = (id) =>
    other.request.get(new URL(`${notesPath}/${id}`, endpoint).href, { maxRedirects: 0 });
  assert.equal((await read(pubNoteId)).status(), 200);
  const denied = await read(privateNoteId);
  assert.equal(denied.status(), 403);
  assert.deepEqual(await denied.json(), { error: "forbidden" });
}

async function verifyEvidence(page) {
  const evidence = await jsonRequest(page, "/connected/iq/evidence", {
    issuerKey: "id:xp",
    period: "FY 2026",
  });
  assert.equal(evidence.status, 200);
  assert.equal(evidence.data.runFolder, "P2"); // The September 2025 run predates FY 2026.
  assert.deepEqual(evidence.data.dimensions, {
    scope: "not_supplied",
    event_id: "not_supplied",
    event_date: "not_supplied",
    period: "mismatch",
    instrument: "not_supplied",
    terms_version: "not_supplied",
  });
}

async function checkTargets(controls, label) {
  for (const control of controls) {
    await control.waitFor();
    const box = await control.boundingBox();
    assert.ok(box && box.width >= 32 && box.height >= 32, `${label}: ${control} target < 32px`);
  }
}

async function checkLayout(page, width, value) {
  await page.locator(`html[data-theme="${value}"]`).waitFor();
  const sizes = await page.evaluate(async () => {
    await document.fonts.ready;
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    return { width: innerWidth, content: document.documentElement.scrollWidth };
  });
  const label = `${width}px ${value} ${new URL(page.url()).pathname}`;
  assert.equal(sizes.width, width, label);
  assert.ok(sizes.content <= width, `${label}: horizontal overflow (${sizes.content}px)`);
  await checkTargets(
    modes.map((name) => tab(page, name)),
    label,
  );
}

async function verifyMatrix(page, { endpoint, draftNoteId }, out, errors) {
  const cells = [];
  const route = noteRoute(draftNoteId);
  const askButtons = ["Chats", "Inspector", "Attach file", "Send"];
  for (const width of widths) {
    await page.setViewportSize({ width, height });
    for (const value of themes) {
      const contrast = value === "light" && (width === 1024 || width === 1440);
      await theme(page, value);
      await visit(page, endpoint, "/iq");
      const ask = askButtons.map((name) => button(page, name));
      ask.push(button(search(page), "Credit OS"), button(search(page), "Web search"));
      await checkTargets(ask, `${width}px ${value} Ask`);
      await checkLayout(page, width, value);
      if (contrast) await checkThemeContrast(page, `/iq at ${width}px`);
      if (width === 1440 && value === "light") await capture(page, out, screenshots.ask, value);

      await visit(page, endpoint, route);
      assert.equal(await noteText(page).inputValue(), editedText);
      const controls = [button(page, "Save draft"), button(page, "Publish")];
      if (width === 1440) controls.push(button(page, "Show Ask beside note"));
      await checkTargets(controls, `${width}px ${value} Note`);
      await checkLayout(page, width, value);
      if (contrast) await checkThemeContrast(page, `/research-notes at ${width}px`);
      if (width === 1024 && value === "light") await capture(page, out, screenshots.note, value);
      assert.deepEqual(errors, [], `${width}px ${value}: browser errors`);
      cells.push({ width, height, theme: value, routes: ["/iq", "/research-notes?note"] });
    }
  }
  return cells;
}

await using resources = new AsyncDisposableStack();
const revision = proofRevision(project);
assert.equal(process.env.CREDIT_OS_PROOF_SHA ?? revision, revision, "Proof checkout SHA");
const configured = process.env.CREDIT_OS_IQ_PROOF_OUT ?? "proof-artifacts/iq-proof";
const outDir = path.resolve(project, configured);
const rel = path.relative(project, outDir);
assert.ok(rel && !rel.startsWith("..") && !path.isAbsolute(rel), "out dir inside workspace");
const out = path.join(outDir, "p4-10");
await mkdir(out, { recursive: true });
const receipt = path.join(out, "impeccable-receipt.json");
await rm(receipt, { force: true });
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const ch = process.env.CREDIT_OS_PROOF_BROWSER;
const browser = await chromium.launch({ ...(ch ? { channel: ch } : {}), proxy: proxy.settings });
resources.defer(() => browser.close());
const fixture = await startSeedService(resources);
const { endpoint, tokens } = fixture;
const admin = await signedInContext(resources, browser, endpoint, tokens.admin);
const other = await signedInContext(resources, browser, endpoint, tokens.other);
const guards = await Promise.all([installOfflineGuard(admin), installOfflineGuard(other)]);
const page = await admin.newPage();
const errors = [];
const expected = {};
watchErrors(page, errors, expected);
let cells;
await runGuarded(async () => {
  await verifyNavigation(page, endpoint);
  await verifySearch(page, fixture, out);
  await verifyDraft(page, fixture, expected, out);
  await verifyEntitlement(other, fixture);
  await verifyPublished(page, fixture);
  await verifyEvidence(page);
  cells = await verifyMatrix(page, fixture, out, errors);
  await page.close();
  assert.deepEqual(errors, [], "Expected zero unexpected browser errors");
}, guards);

const result = {
  proof: "P4-10",
  revision,
  browser: { channel: ch || "chromium", version: browser.version() },
  acceptance: ["AE-5 Research Notes workspace and web lock", "AE-6 note lifecycle"],
  cells,
  contrastWidths: [1024, 1440],
  checks: ["horizontal overflow", "32px control targets", "WCAG AA contrast", "offline"],
  browserErrors: errors.length,
  browserProxyBlocks: proxy.attempts.length,
  screenshots: Object.values(screenshots),
  visualReview: "pending screenshot review",
};
await writeFile(receipt, JSON.stringify(result, null, 2) + "\n");
console.log(`PASS iq-proof-p4-research-notes (${out})`);
