// Browser proof for IQ slice 0 Task 9: one journey on the signed-in `base` service across the
// Overview, the Library, the Admin page and Start run (S0-1, S0-2, S0-4, S0-8, S0-9, S0-20).
// Each write is made once, through the page's own control, and its effect is then read on the
// other pages in the same run. Each step asserts text, role and accessible name, and writes a
// capture. Run it on a cloud candidate, never on a laptop.
import assert from "node:assert/strict";
import { pathToFileURL, fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createIqArtifacts, startIqService } from "./iq-proof-harness.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const EMPTY = "No analyst has commented yet";
const PUBLIC_TICK = "This note holds only public information";
const NOTHING_WAITS = "No analyst input is waiting to be matched";
const FIELD = /Analyst view/u;
const JUNE = "30 June 2025";
const SEPTEMBER = "30 September 2025";
const NOTE = "Spoke to management";
const REASON = "wrong issuer";
const dated = /^Analyst [AB] reviewed this run on \d{1,2} [A-Z][a-z]+ \d{4}$/u;
const submitPath = /^\/api\/submissions\/[^/]+\/submit$/u;
const summaryPath = /\/api\/submissions\/[^/]+\/summary$/u;
const source = new URL("../../proof/northbridge-filing.txt", import.meta.url);

// Headless Chromium leaves the pointer at (0,0), which hovers the navigation rail open over the
// page: park it clear of the rail before every click and capture.
const park = (page) => page.mouse.move(800, 400);
async function capture(artifacts, page, step) {
  await park(page);
  await artifacts.capture(page, step);
}

const button = (scope, name) => scope.getByRole("button", { name, exact: true });
const item = (block, text) => block.getByRole("listitem").filter({ hasText: text });

// ---- Overview ---------------------------------------------------------------------------------

async function openOverview(context, endpoint, folder) {
  const page = await context.newPage();
  await page.goto(new URL(`/report/${folder}`, endpoint).href);
  await park(page);
  await page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
  const block = page.getByRole("region", { name: "Analyst view", exact: true });
  await block.waitFor();
  await page.locator("nav.cs-rail[data-expanded='false']").waitFor();
  return { page, block };
}

async function captureBlock({ page, block }, artifacts, step) {
  await block.scrollIntoViewIfNeeded();
  await capture(artifacts, page, step);
}

async function addNote(page, block, text) {
  await button(block, "Add note").click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("textbox", { name: "Note", exact: true }).fill(text);
  const save = button(dialog, "Save");
  assert.equal(await save.isDisabled(), true, "Save waits for the public-information tick");
  await dialog.getByRole("checkbox", { name: PUBLIC_TICK, exact: true }).check();
  assert.equal(await save.isDisabled(), false);
  await save.click();
  await dialog.waitFor({ state: "detached" });
}

async function withdrawNote({ page, block }, author, text) {
  await item(block, text)
    .getByRole("button", { name: `Withdraw note by ${author}`, exact: true })
    .click();
  const dialog = page.getByRole("dialog");
  const confirm = button(dialog, "Withdraw");
  assert.equal(await confirm.isDisabled(), true, "Withdraw waits for a reason");
  await dialog.getByRole("textbox", { name: "Reason", exact: true }).fill(REASON);
  await confirm.click();
  await dialog.waitFor({ state: "detached" });
}

/** The withdrawn entry shows its author, date and reason, and no text. */
async function expectWithdrawn(block) {
  const entry = item(block, REASON);
  assert.equal(await entry.count(), 1, "one withdrawn entry");
  const shown = (await entry.innerText()).replace(/\s+/gu, " ").trim();
  assert.match(
    shown,
    /^Analyst B, \d{1,2} [A-Z][a-z]+ \d{4}\. Withdrawn by Analyst B on /u,
    "withdrawn entry",
  );
  assert.ok(shown.includes(REASON), "the withdrawn entry gives the reason");
  assert.equal(shown.includes(NOTE), false, "the withdrawn entry holds no note text");
}

// ---- Library ----------------------------------------------------------------------------------

const mark = (text, outline, icon) => ({ text, outline, icon });

async function readMark(scope) {
  const marks = scope.locator("[data-outline]");
  const count = await marks.count();
  if (count === 0) return null;
  assert.equal(count, 1, "one mark per row or line");
  const held = marks.first();
  return mark(
    (await held.innerText()).replace(/\s+/gu, ""),
    await held.getAttribute("data-outline"),
    (await held.locator("svg").count()) > 0,
  );
}

const issuer = (page, name) => page.getByRole("rowheader").filter({ hasText: name });
const runLine = (page, date) => page.getByRole("listitem").filter({ hasText: date });

async function expectRow(page, name, expected) {
  assert.deepEqual(await readMark(issuer(page, name)), expected, `${name}'s row`);
}

async function expectLine(page, name, date, expected) {
  await button(page, `Show runs of ${name}`).click();
  // Anchor on the line itself so an expected `null` cannot pass because the line is not drawn.
  await runLine(page, date).waitFor();
  assert.equal(await runLine(page, date).count(), 1, `${name}, ${date}: one run line`);
  assert.deepEqual(await readMark(runLine(page, date)), expected, `${name}, ${date}`);
  await button(page, `Hide runs of ${name}`).click();
}

async function choose(page, choice) {
  await page.getByRole("button", { name: FIELD }).click();
  await page.getByRole("option", { name: choice, exact: true }).click();
}

async function listed(page, name, yes, view) {
  const row = issuer(page, name).first();
  await row.waitFor({ state: yes ? "visible" : "detached" });
  assert.equal(await issuer(page, name).count(), yes ? 1 : 0, `${name} under ${view}`);
}

/** The issuer is in the named choice or not; the choice is then put back to All. */
async function inChoice(page, name, view, yes) {
  await choose(page, view);
  await listed(page, name, yes, view);
  await choose(page, "All");
  await listed(page, name, true, "All");
}

async function library(context, endpoint, artifacts, step, check, expanded = []) {
  const page = await context.newPage();
  try {
    await page.goto(new URL("/", endpoint).href);
    await park(page);
    await page.getByRole("button", { name: FIELD }).waitFor();
    await page.getByRole("rowheader").first().waitFor();
    await check(page);
    for (const name of expanded) await button(page, `Show runs of ${name}`).click();
    await capture(artifacts, page, step);
  } catch (error) {
    throw new Error(`${step} failed.\n${await page.locator("body").innerText()}`, {
      cause: error,
    });
  } finally {
    await page.close();
  }
}

// ---- Admin ------------------------------------------------------------------------------------

async function admin(context, endpoint, artifacts, step) {
  const page = await context.newPage();
  try {
    await page.goto(new URL("/admin", endpoint).href);
    await park(page);
    const region = page.getByRole("region", { name: "Unmatched analyst inputs", exact: true });
    await region.waitFor();
    // The loaded state: the list's own sentence, not the loading skeleton, so the absences
    // below follow the server's reply.
    await region.getByText(NOTHING_WAITS, { exact: true }).waitFor();
    assert.equal(await region.getByRole("table").count(), 0, "base lists no unmatched topic");
    assert.equal(await region.getByRole("alert").count(), 0);
    for (const text of [NOTE, REASON, "Example P", "Example Q"]) {
      assert.equal(await region.getByText(text).count(), 0, `Admin lists no ${text}`);
    }
    await capture(artifacts, page, step);
  } finally {
    await page.close();
  }
}

// ---- Start run --------------------------------------------------------------------------------

async function startRun(context, endpoint, artifacts, step) {
  let submits = 0;
  const preventSubmit = async (route) => {
    submits += 1;
    await route.abort("blockedbyclient");
  };
  const matchesSubmit = (url) => submitPath.test(url.pathname);
  await context.route(matchesSubmit, preventSubmit);
  const page = await context.newPage();
  try {
    const nextContext = page.waitForResponse(
      (reply) => new URL(reply.url()).pathname === "/connected/context",
    );
    const [served] = await Promise.all([nextContext, page.goto(new URL("/start", endpoint).href)]);
    assert.ok(served.ok(), "Start run context loaded");
    assert.equal((await served.json()).iq_inputs, true, "the flag is true signed in");
    await page.getByLabel("Issuer name", { exact: true }).fill("Example G");
    await page.getByLabel("As-of date", { exact: true }).fill("2026-11-09");
    await page.getByLabel("Documents", { exact: true }).setInputFiles(fileURLToPath(source));
    await button(page, "Inspect documents").click();
    await page.getByText("1 document inspected, 0 ignored.", { exact: true }).waitFor();
    await button(page, "Continue to purpose").click();
    await button(page, "Continue to context").click();
    const nextSummary = page.waitForResponse(
      (reply) =>
        reply.request().method() === "POST" && summaryPath.test(new URL(reply.url()).pathname),
    );
    const [summary] = await Promise.all([nextSummary, button(page, "Review run").click()]);
    assert.ok(summary.ok(), "The server accepted the summary request");
    const reply = await summary.json();
    assert.equal(reply.error, "");
    assert.ok(reply.digest, "The server issued a summary digest");
    assert.equal(Object.hasOwn(summary.request().postDataJSON().context, "iq_inputs"), false);
    await page.getByRole("region", { name: "Review and start", exact: true }).waitFor();
    await button(page, "Submit run").waitFor();
    assert.equal(await page.getByRole("alert").count(), 0);
    assert.equal(submits, 0, "Submit is never pressed");
    await capture(artifacts, page, step);
  } finally {
    await page.close();
    await context.unroute(matchesSubmit, preventSubmit);
  }
}

// ---- The journey ------------------------------------------------------------------------------

/**
 * Runs S0-1, S0-2, S0-4, S0-8, S0-9 and S0-20 as one journey on the `base` service started by
 * `startIqService`. `artifacts` has `capture(page, step)`. Returns the steps that passed.
 */
export async function checkIqSlice0(browser, service, { artifacts }) {
  const { endpoint } = service;
  const contexts = {};
  const guards = [];
  for (const role of ["reader", "a", "b", "admin"]) {
    contexts[role] = await service.context(browser, role);
    guards.push(await installOfflineGuard(contexts[role]));
  }
  const steps = [];
  const done = (step) => steps.push(step);
  let journeyError;
  let journeyFailed = false;
  try {
    // S0-1: nothing written. The Overview says so (a reader sees no controls) and the Library
    // draws no mark: P is among those that need an analyst view and not among those that have one.
    const asReader = await openOverview(contexts.reader, endpoint, "P2");
    await asReader.block.getByText(EMPTY, { exact: true }).waitFor();
    assert.equal(await button(asReader.block, "Reviewed").count(), 0);
    assert.equal(await button(asReader.block, "Add note").count(), 0);
    await captureBlock(asReader, artifacts, "s0-1-overview-reader");
    await asReader.page.close();
    const overviewA = await openOverview(contexts.a, endpoint, "P2");
    await overviewA.block.getByText(EMPTY, { exact: true }).waitFor();
    await button(overviewA.block, "Reviewed").waitFor();
    await button(overviewA.block, "Add note").waitFor();
    await captureBlock(overviewA, artifacts, "s0-1-overview-analyst");
    await library(contexts.a, endpoint, artifacts, "s0-1-library", async (page) => {
      await expectRow(page, "Example P", null);
      await expectLine(page, "Example P", SEPTEMBER, null);
      await inChoice(page, "Example P", "Needs analyst view", true);
      await inChoice(page, "Example P", "Has analyst view", false);
      // S0-8's "before the click": Q has no badge and no "+n", is in Needs and never in Has.
      await expectRow(page, "Example Q", null);
      await expectLine(page, "Example Q", SEPTEMBER, null);
      await inChoice(page, "Example Q", "Needs analyst view", true);
      await inChoice(page, "Example Q", "Has analyst view", false);
    });
    done("s0-1");

    // S0-2: A presses Reviewed on P2, the latest run. The Overview lists A; the Library draws a
    // solid AA mark on the row and on the September line, and P is in neither filter choice.
    await button(overviewA.block, "Reviewed").click();
    const line = overviewA.block.getByText(dated);
    await line.waitFor();
    assert.match(await line.innerText(), /^Analyst A reviewed this run on /u);
    assert.equal(await overviewA.block.getByText(EMPTY, { exact: true }).count(), 0);
    await captureBlock(overviewA, artifacts, "s0-2-overview-reviewed");
    await library(
      contexts.a,
      endpoint,
      artifacts,
      "s0-2-library",
      async (page) => {
        await expectRow(page, "Example P", mark("AA", "solid", false));
        await expectLine(page, "Example P", SEPTEMBER, mark("AA", "solid", false));
        await expectLine(page, "Example P", JUNE, null);
        await inChoice(page, "Example P", "Needs analyst view", false);
        await inChoice(page, "Example P", "Has analyst view", false);
      },
      ["Example P"],
    );
    done("s0-2");

    // S0-4: B writes a note on P1, the older run, through the Overview's control. A's Overview of
    // P2 shows it with B's name and the run's date; the Library row draws a dashed mark with
    // "+1" and P is in "Has analyst view", not "Needs".
    const onP1 = await openOverview(contexts.b, endpoint, "P1");
    await addNote(onP1.page, onP1.block, NOTE);
    const own = item(onP1.block, NOTE);
    await own.getByText("Analyst B", { exact: true }).waitFor();
    await own.getByText("written on the run of 30 June 2025", { exact: true }).waitFor();
    await captureBlock(onP1, artifacts, "s0-4-overview-p1");
    await onP1.page.close();
    await overviewA.page.reload();
    await overviewA.page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
    await park(overviewA.page);
    const seen = item(overviewA.block, NOTE);
    await seen.getByText("Analyst B", { exact: true }).waitFor();
    await seen.getByText("written on the run of 30 June 2025", { exact: true }).waitFor();
    await captureBlock(overviewA, artifacts, "s0-4-overview-p2");
    await library(contexts.a, endpoint, artifacts, "s0-4-library", async (page) => {
      await expectRow(page, "Example P", mark("AB+1", "dashed", true));
      await expectLine(page, "Example P", JUNE, mark("AB", "solid", true));
      await expectLine(page, "Example P", SEPTEMBER, mark("AB+1", "dashed", true));
      await inChoice(page, "Example P", "Has analyst view", true);
      await inChoice(page, "Example P", "Needs analyst view", false);
    });
    done("s0-4");

    // S0-8: A presses Reviewed on Q1, a private run. Its own Overview lists A and offers no
    // Add note; the Library draws the mark on Q1's line only, Q's row stays bare, and P's row is
    // as it was.
    const onQ1 = await openOverview(contexts.a, endpoint, "Q1");
    await button(onQ1.block, "Reviewed").click();
    await onQ1.block.getByText(dated).waitFor();
    assert.match(
      await onQ1.block.getByText(dated).innerText(),
      /^Analyst A reviewed this run on /u,
    );
    assert.equal(await button(onQ1.block, "Add note").count(), 0, "a private run takes no note");
    await captureBlock(onQ1, artifacts, "s0-8-overview-q1");
    await onQ1.page.close();
    await library(
      contexts.a,
      endpoint,
      artifacts,
      "s0-8-library",
      async (page) => {
        await expectRow(page, "Example Q", null);
        await expectLine(page, "Example Q", SEPTEMBER, mark("AA", "solid", false));
        await expectRow(page, "Example P", mark("AB+1", "dashed", true));
        await inChoice(page, "Example Q", "Needs analyst view", true);
        await inChoice(page, "Example Q", "Has analyst view", false);
      },
      ["Example Q"],
    );
    const onP2Again = await openOverview(contexts.a, endpoint, "P2");
    await item(onP2Again.block, NOTE).waitFor();
    await onP2Again.block.getByText(dated).waitFor();
    assert.equal(await onP2Again.block.getByText(dated).count(), 1, "P2 lists only its own review");
    await onP2Again.page.close();
    done("s0-8");

    // S0-9: B withdraws the note with a reason, on P2's Overview. The text leaves the Overview and
    // the Library: P's row is back to A's solid AA mark and P is in neither filter choice.
    const asB = await openOverview(contexts.b, endpoint, "P2");
    await withdrawNote(asB, "Analyst B", NOTE);
    await asB.block.getByText(REASON, { exact: true }).waitFor();
    await expectWithdrawn(asB.block);
    assert.equal(await asB.block.getByText(NOTE, { exact: true }).count(), 0);
    await captureBlock(asB, artifacts, "s0-9-overview-withdrawn");
    await asB.page.close();
    await overviewA.page.reload();
    await overviewA.page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
    await park(overviewA.page);
    await overviewA.block.getByText(REASON, { exact: true }).waitFor();
    await expectWithdrawn(overviewA.block);
    assert.equal(await overviewA.block.getByText(NOTE, { exact: true }).count(), 0);
    await captureBlock(overviewA, artifacts, "s0-9-overview-a");
    await library(
      contexts.a,
      endpoint,
      artifacts,
      "s0-9-library",
      async (page) => {
        await expectRow(page, "Example P", mark("AA", "solid", false));
        await expectLine(page, "Example P", SEPTEMBER, mark("AA", "solid", false));
        await expectLine(page, "Example P", JUNE, null);
        await inChoice(page, "Example P", "Has analyst view", false);
        await inChoice(page, "Example P", "Needs analyst view", false);
      },
      ["Example P"],
    );
    await overviewA.page.close();
    done("s0-9");

    // The Admin page, as the Admin account: `base` has no unmatched topic, and nothing written
    // above made one.
    await admin(contexts.admin, endpoint, artifacts, "s0-admin-unmatched");
    done("admin");

    // S0-20: signed in, the flag is true and a Start run summary is prepared and accepted.
    await startRun(contexts.a, endpoint, artifacts, "s0-20-summary");
    done("s0-20");
  } catch (error) {
    journeyError = error;
    journeyFailed = true;
  }
  // The guards are always checked; a journey error is never replaced by a guard error.
  const guardErrors = [];
  for (const guard of guards) {
    try {
      guard.assertOffline();
    } catch (error) {
      guardErrors.push(error);
    }
  }
  if (journeyFailed) {
    if (guardErrors.length === 0) throw journeyError;
    throw new AggregateError(
      [journeyError, ...guardErrors],
      "The journey failed and a non-loopback request was also made",
    );
  }
  if (guardErrors.length === 1) throw guardErrors[0];
  if (guardErrors.length > 1) throw new AggregateError(guardErrors, "Non-loopback requests made");
  return { scenario: "base", steps };
}

const runAsScript = process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href;
if (runAsScript) {
  await using resources = new AsyncDisposableStack();
  const artifacts = await createIqArtifacts();
  console.log(`IQ proof artifacts: ${artifacts.directory}`);
  const proxy = await createOfflineProxy();
  resources.defer(() => proxy.close());
  const browser = await chromium.launch({ proxy: proxy.settings });
  resources.defer(() => browser.close());
  const service = await startIqService(resources);
  const result = await checkIqSlice0(browser, service, { artifacts });
  for (const step of result.steps) console.log(`PASS ${step}`);
}
