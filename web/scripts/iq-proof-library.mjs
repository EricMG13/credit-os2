import assert from "node:assert/strict";
import { chromium } from "playwright";
import { createIqArtifacts, startIqService } from "./iq-proof-harness.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const FIELD = /Analyst view/u;
const JUNE = "30 June 2025";
const SEPTEMBER = "30 September 2025";
const reviewed = (run) => ({ kind: "reviewed", run });
const note = (run, text) => ({ kind: "note", run, text, publicConfirmed: true });
const mark = (text, outline, icon) => ({ text, outline, icon });

/** The write is made through the service's own route, as the account the page is signed in as. */
async function write(context, endpoint, body, status) {
  const page = await context.newPage();
  try {
    await page.goto(new URL("/", endpoint).href);
    const reply = await page.evaluate(async (payload) => {
      const response = await fetch("/connected/iq/inputs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      return { status: response.status, body: await response.json() };
    }, body);
    assert.equal(reply.status, status, `${JSON.stringify(body)} replied ${reply.status}`);
    return reply.body;
  } finally {
    await page.close();
  }
}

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
  await page.getByRole("button", { name: `Show runs of ${name}`, exact: true }).click();
  assert.deepEqual(await readMark(runLine(page, date)), expected, `${name}, ${date}`);
  await page.getByRole("button", { name: `Hide runs of ${name}`, exact: true }).click();
}

async function choose(page, choice) {
  await page.getByRole("button", { name: FIELD }).click();
  await page.getByRole("option", { name: choice, exact: true }).click();
}

async function listed(page, name, yes, view) {
  const row = issuer(page, name).first();
  if (yes) await row.waitFor({ state: "visible" });
  else await row.waitFor({ state: "detached" });
  assert.equal(await issuer(page, name).count(), yes ? 1 : 0, `${name} under ${view}`);
}

/** P is in the named choice or not; the choice is picked on the page and then put back to All. */
async function inChoice(page, name, view, yes) {
  await choose(page, view);
  await listed(page, name, yes, view);
  await choose(page, "All");
  await listed(page, name, true, "All");
}

async function look(context, service, artifacts, step, check) {
  const page = await context.newPage();
  try {
    await page.goto(new URL("/", service.endpoint).href);
    await page.getByRole("button", { name: FIELD }).waitFor();
    await page.getByRole("rowheader").first().waitFor();
    await check(page);
    await artifacts.capture(page, step);
  } catch (error) {
    throw new Error(`${step} failed.\n${await page.locator("body").innerText()}`, {
      cause: error,
    });
  } finally {
    await page.close();
  }
}

async function scenario(browser, artifacts, name, steps) {
  await using resources = new AsyncDisposableStack();
  const service = await startIqService(resources, { scenario: name });
  const people = { a: await service.context(browser, "a"), b: await service.context(browser, "b") };
  const guards = await Promise.all(Object.values(people).map((held) => installOfflineGuard(held)));
  const see = (context, step, check) =>
    look(context, service, artifacts, `${name}-${step}`, check);
  await steps({ ...people, look: see, endpoint: service.endpoint });
  for (const guard of guards) guard.assertOffline();
}

async function base(browser, artifacts) {
  await scenario(browser, artifacts, "base", async ({ a, b, look, endpoint }) => {
    await look(a, "s0-1-nothing-written", async (page) => {
      await expectRow(page, "Example P", null);
      await expectLine(page, "Example P", SEPTEMBER, null);
      await inChoice(page, "Example P", "Needs analyst view", true);
      await inChoice(page, "Example P", "Has analyst view", false);
    });
    await write(a, endpoint, reviewed("P2"), 201);
    await look(a, "s0-2-reviewed-on-latest", async (page) => {
      await expectRow(page, "Example P", mark("AA", "solid", false));
      await expectLine(page, "Example P", SEPTEMBER, mark("AA", "solid", false));
      await expectLine(page, "Example P", JUNE, null);
      await inChoice(page, "Example P", "Needs analyst view", false);
      await inChoice(page, "Example P", "Has analyst view", false);
    });
    await write(b, endpoint, note("P1", "Spoke to management"), 201);
    await look(a, "s0-4-note-on-older-run", async (page) => {
      await expectRow(page, "Example P", mark("AB+1", "dashed", true));
      await expectLine(page, "Example P", JUNE, mark("AB", "solid", true));
      await expectLine(page, "Example P", SEPTEMBER, mark("AB+1", "dashed", true));
      await inChoice(page, "Example P", "Has analyst view", true);
      await inChoice(page, "Example P", "Needs analyst view", false);
    });
    await write(a, endpoint, reviewed("Q1"), 201);
    await look(a, "s0-8-private-reviewed", async (page) => {
      await expectRow(page, "Example Q", null);
      await expectLine(page, "Example Q", SEPTEMBER, mark("AA", "solid", false));
      await inChoice(page, "Example Q", "Needs analyst view", true);
      await inChoice(page, "Example Q", "Has analyst view", false);
    });
    await write(a, endpoint, note("Q1", "Not allowed"), 409);
    await write(a, endpoint, note("U1", "Not allowed"), 409);
    await write(a, endpoint, note("N1", "Checked with the desk"), 201);
    await write(a, endpoint, reviewed("U1"), 201);
    await look(a, "s0-7-public-and-private-label", async (page) => {
      await expectRow(page, "Example N", mark("AA", "solid", true));
      await expectLine(page, "Example N", SEPTEMBER, mark("AA", "solid", true));
      await expectRow(page, "Example U", null);
      await expectLine(page, "Example U", SEPTEMBER, mark("AA", "solid", false));
      await inChoice(page, "Example N", "Has analyst view", true);
      await inChoice(page, "Example N", "Needs analyst view", false);
      await inChoice(page, "Example U", "Needs analyst view", true);
      await inChoice(page, "Example U", "Has analyst view", false);
    });
  });
}

async function mixed(browser, artifacts) {
  await scenario(browser, artifacts, "mixed", async ({ a, b, look, endpoint }) => {
    await write(b, endpoint, reviewed("M2"), 201);
    await look(a, "s0-28-after-b-click", async (page) => {
      await expectRow(page, "Example M", null);
      await expectLine(page, "Example M", SEPTEMBER, mark("AB", "solid", false));
      await inChoice(page, "Example M", "Needs analyst view", true);
      await inChoice(page, "Example M", "Has analyst view", false);
    });
    await write(a, endpoint, note("M1", "Public note on the June run"), 201);
    await look(a, "s0-28-after-a-note", async (page) => {
      await expectRow(page, "Example M", mark("AA", "dashed", true));
      await expectLine(page, "Example M", SEPTEMBER, mark("AA+1", "dashed", true));
      await expectLine(page, "Example M", JUNE, mark("AA", "solid", true));
      await inChoice(page, "Example M", "Has analyst view", true);
      await inChoice(page, "Example M", "Needs analyst view", false);
    });
  });
}

async function latestRunOf(context, endpoint, folder) {
  const page = await context.newPage();
  try {
    await page.goto(new URL("/", endpoint).href);
    const marks = await page.evaluate(async () => {
      const response = await fetch("/connected/iq/marks");
      return response.json();
    });
    return marks.runs[folder].latestRun;
  } finally {
    await page.close();
  }
}

/**
 * S0-16 and S0-22: A presses Reviewed on the run the spec calls P2, and P's row follows only if
 * that run is the latest. `followsP2` is the spec's answer, written by hand. `folder` is where
 * the seed put that run: with the two folder names exchanged (S0-22) it is "P3".
 */
async function latestRun(browser, artifacts, name, followsP2, folder = "P2") {
  await scenario(browser, artifacts, name, async ({ a, look, endpoint }) => {
    await write(a, endpoint, reviewed(folder), 201);
    const latest = (await latestRunOf(a, endpoint, folder)) === folder;
    assert.equal(latest, followsP2, `${name}: P2 is latest`);
    await look(a, `reviewed-on-p2-${latest ? "latest" : "not-latest"}`, async (page) => {
      await expectRow(page, "Example P", latest ? mark("AA", "solid", false) : null);
      await inChoice(page, "Example P", "Needs analyst view", !latest);
    });
  });
}

await using resources = new AsyncDisposableStack();
  const service = await startIqService(resources, { scenario: name });
  const people = { a: await service.context(browser, "a"), b: await service.context(browser, "b") };
  const guards = await Promise.all(Object.values(people).map((held) => installOfflineGuard(held)));
  const see = (context, step, check) =>
    look(context, service, artifacts, `${name}-${step}`, check);
  await steps({ ...people, look: see, endpoint: service.endpoint });
  for (const guard of guards) guard.assertOffline();
}

async function base(browser, artifacts) {
  await scenario(browser, artifacts, "base", async ({ a, b, look, endpoint }) => {
    await look(a, "s0-1-nothing-written", async (page) => {
      await expectRow(page, "Example P", null);
      await expectLine(page, "Example P", SEPTEMBER, null);
      await inChoice(page, "Example P", "Needs analyst view", true);
      await inChoice(page, "Example P", "Has analyst view", false);
    });
    await write(a, endpoint, reviewed("P2"), 201);
    await look(a, "s0-2-reviewed-on-latest", async (page) => {
      await expectRow(page, "Example P", mark("AA", "solid", false));
      await expectLine(page, "Example P", SEPTEMBER, mark("AA", "solid", false));
      await expectLine(page, "Example P", JUNE, null);
      await inChoice(page, "Example P", "Needs analyst view", false);
      await inChoice(page, "Example P", "Has analyst view", false);
    });
    await write(b, endpoint, note("P1", "Spoke to management"), 201);
    await look(a, "s0-4-note-on-older-run", async (page) => {
      await expectRow(page, "Example P", mark("AB+1", "dashed", true));
      await expectLine(page, "Example P", JUNE, mark("AB", "solid", true));
      await expectLine(page, "Example P", SEPTEMBER, mark("AB+1", "dashed", true));
      await inChoice(page, "Example P", "Has analyst view", true);
      await inChoice(page, "Example P", "Needs analyst view", false);
    });
    await write(a, endpoint, reviewed("Q1"), 201);
    await look(a, "s0-8-private-reviewed", async (page) => {
      await expectRow(page, "Example Q", null);
      await expectLine(page, "Example Q", SEPTEMBER, mark("AA", "solid", false));
      await inChoice(page, "Example Q", "Needs analyst view", true);
      await inChoice(page, "Example Q", "Has analyst view", false);
    });
    await write(a, endpoint, note("Q1", "Not allowed"), 409);
    await write(a, endpoint, note("U1", "Not allowed"), 409);
    await write(a, endpoint, note("N1", "Checked with the desk"), 201);
    await write(a, endpoint, reviewed("U1"), 201);
    await look(a, "s0-7-public-and-private-label", async (page) => {
      await expectRow(page, "Example N", mark("AA", "solid", true));
      await expectLine(page, "Example N", SEPTEMBER, mark("AA", "solid", true));
      await expectRow(page, "Example U", null);
      await expectLine(page, "Example U", SEPTEMBER, mark("AA", "solid", false));
      await inChoice(page, "Example N", "Has analyst view", true);
      await inChoice(page, "Example N", "Needs analyst view", false);
      await inChoice(page, "Example U", "Needs analyst view", true);
      await inChoice(page, "Example U", "Has analyst view", false);
    });
  });
}

async function mixed(browser, artifacts) {
  await scenario(browser, artifacts, "mixed", async ({ a, b, look, endpoint }) => {
    await write(b, endpoint, reviewed("M2"), 201);
    await look(a, "s0-28-after-b-click", async (page) => {
      await expectRow(page, "Example M", null);
      await expectLine(page, "Example M", SEPTEMBER, mark("AB", "solid", false));
      await inChoice(page, "Example M", "Needs analyst view", true);
      await inChoice(page, "Example M", "Has analyst view", false);
    });
    await write(a, endpoint, note("M1", "Public note on the June run"), 201);
    await look(a, "s0-28-after-a-note", async (page) => {
      await expectRow(page, "Example M", mark("AA", "dashed", true));
      await expectLine(page, "Example M", SEPTEMBER, mark("AA+1", "dashed", true));
      await expectLine(page, "Example M", JUNE, mark("AA", "solid", true));
      await inChoice(page, "Example M", "Has analyst view", true);
      await inChoice(page, "Example M", "Needs analyst view", false);
    });
  });
}

async function latestRunOf(context, endpoint, folder) {
  const page = await context.newPage();
  try {
    await page.goto(new URL("/", endpoint).href);
    const marks = await page.evaluate(async () => {
      const response = await fetch("/connected/iq/marks");
      return response.json();
    });
    return marks.runs[folder].latestRun;
  } finally {
    await page.close();
  }
}

/**
 * S0-16 and S0-22: A presses Reviewed on P2, and P's row follows only if P2 is the latest run.
 * `followsP2` is the spec's answer; null leaves it to the service's own marks reply (folder
 * names exchanged on equal times).
 */
async function latestRun(browser, artifacts, name, followsP2) {
  await scenario(browser, artifacts, name, async ({ a, look, endpoint }) => {
    await write(a, endpoint, reviewed("P2"), 201);
    const latest = (await latestRunOf(a, endpoint, "P2")) === "P2";
    if (followsP2 !== null) assert.equal(latest, followsP2, `${name}: P2 is latest`);
    await look(a, `reviewed-on-p2-${latest ? "latest" : "not-latest"}`, async (page) => {
      await expectRow(page, "Example P", latest ? mark("AA", "solid", false) : null);
      await inChoice(page, "Example P", "Needs analyst view", !latest);
    });
  });
}

await using resources = new AsyncDisposableStack();
const artifacts = await createIqArtifacts();
console.log(`IQ proof artifacts: ${artifacts.directory}`);
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const browser = await chromium.launch({ proxy: proxy.settings });
resources.defer(() => browser.close());

await base(browser, artifacts);
await mixed(browser, artifacts);
await latestRun(browser, artifacts, "same-day", false);
await latestRun(browser, artifacts, "same-day-swapped", true);
await latestRun(browser, artifacts, "ties-equal", true);
await latestRun(browser, artifacts, "ties-equal-renamed", false, "P3");
await latestRun(browser, artifacts, "ties-missing", true);
await latestRun(browser, artifacts, "ties-one-missing", true);
