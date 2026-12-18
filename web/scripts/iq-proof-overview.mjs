// Browser proof for IQ slice 0 Task 6: the Overview's "Analyst view" block (S0-1, S0-2, S0-4,
// S0-5, S0-9) on the signed-in `base` service, as the stated accounts. Each step asserts text,
// role and accessible name, and writes a capture. Run it on a cloud candidate, never on a laptop.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { createIqArtifacts, startIqService } from "./iq-proof-harness.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const EMPTY = "No analyst has commented yet";
const PUBLIC_TICK = "This note holds only public information";
const dated = /^Analyst [AB] reviewed this run on \d{1,2} [A-Z][a-z]+ \d{4}$/u;

async function open(context, endpoint, folder) {
  const page = await context.newPage();
  await page.goto(new URL(`/report/${folder}`, endpoint).href);
  await page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
  const block = page.getByRole("region", { name: "Analyst view", exact: true });
  await block.waitFor();
  // A new page's pointer rests at the top left, which opens the navigation rail over the block;
  // park it clear of the rail so the block's buttons can be pressed.
  const { width } = page.viewportSize();
  await page.mouse.move(width - 2, 2);
  await page.locator("nav.cs-rail[data-expanded='false']").waitFor();
  return { page, block };
}

/** Brings the "Analyst view" region into frame, then captures the page. */
async function show(page, artifacts, name) {
  const block = page.getByRole("region", { name: "Analyst view", exact: true });
  await block.scrollIntoViewIfNeeded();
  await artifacts.capture(page, name);
}

const button = (scope, name) => scope.getByRole("button", { name, exact: true });
const item = (block, text) => block.getByRole("listitem").filter({ hasText: text });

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

async function checkEmpty(reader, analyst, endpoint, artifacts) {
  const asReader = await open(reader, endpoint, "P2");
  await asReader.block.getByText(EMPTY, { exact: true }).waitFor();
  assert.equal(await button(asReader.block, "Reviewed").count(), 0);
  assert.equal(await button(asReader.block, "Add note").count(), 0);
  await show(asReader.page, artifacts, "s0-1-reader");
  await asReader.page.close();
  const asAnalyst = await open(analyst, endpoint, "P2");
  await asAnalyst.block.getByText(EMPTY, { exact: true }).waitFor();
  await button(asAnalyst.block, "Reviewed").waitFor();
  await button(asAnalyst.block, "Add note").waitFor();
  await show(asAnalyst.page, artifacts, "s0-1-analyst");
  return asAnalyst;
}

async function checkReviewed({ page, block }, artifacts) {
  await button(block, "Reviewed").click();
  const line = block.getByText(dated);
  await line.waitFor();
  assert.match(await line.innerText(), /^Analyst A reviewed this run on /u);
  assert.equal(await block.getByText(EMPTY, { exact: true }).count(), 0);
  await show(page, artifacts, "s0-2-reviewed");
}

async function checkOlderNote(authorB, analyst, endpoint, artifacts) {
  const onP1 = await open(authorB, endpoint, "P1");
  await addNote(onP1.page, onP1.block, "Spoke to management");
  const own = item(onP1.block, "Spoke to management");
  await own.getByText("Analyst B", { exact: true }).waitFor();
  await own.getByText("written on the run of 30 June 2025", { exact: true }).waitFor();
  await show(onP1.page, artifacts, "s0-4-on-p1");
  await onP1.page.close();
  await analyst.page.reload();
  await analyst.page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
  const seen = item(analyst.block, "Spoke to management");
  await seen.getByText("Analyst B", { exact: true }).waitFor();
  await seen.getByText("written on the run of 30 June 2025", { exact: true }).waitFor();
  await show(analyst.page, artifacts, "s0-4-on-p2");
}

async function checkFigures(authorB, endpoint, artifacts) {
  const onP2 = await open(authorB, endpoint, "P2");
  await addNote(onP2.page, onP2.block, "Leverage is 6.2x");
  const note = item(onP2.block, "Leverage is 6.2x");
  await note.getByText("figures not checked", { exact: true }).waitFor();
  await show(onP2.page, artifacts, "s0-5-figures");
  return onP2;
}

async function checkWithdrawn({ page, block }, artifacts) {
  const note = item(block, "Spoke to management");
  await note.getByRole("button", { name: "Withdraw note by Analyst B", exact: true }).click();
  const dialog = page.getByRole("dialog");
  const confirm = button(dialog, "Withdraw");
  assert.equal(await confirm.isDisabled(), true, "Withdraw waits for a reason");
  await dialog.getByRole("textbox", { name: "Reason", exact: true }).fill("wrong issuer");
  await confirm.click();
  await dialog.waitFor({ state: "detached" });
  await block.getByText("wrong issuer", { exact: true }).waitFor();
  assert.equal(await block.getByText("Spoke to management", { exact: true }).count(), 0);
  assert.equal(await block.getByText("Leverage is 6.2x", { exact: true }).count(), 1);
  await show(page, artifacts, "s0-9-withdrawn");
}

await using resources = new AsyncDisposableStack();
const artifacts = await createIqArtifacts();
console.log(`IQ proof artifacts: ${artifacts.directory}`);
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const browser = await chromium.launch({ proxy: proxy.settings });
resources.defer(() => browser.close());

const service = await startIqService(resources);
const { endpoint } = service;
const guards = [];
const contexts = {};
for (const role of ["reader", "a", "b"]) {
  contexts[role] = await service.context(browser, role);
  guards.push(await installOfflineGuard(contexts[role]));
}

try {
  const analyst = await checkEmpty(contexts.reader, contexts.a, endpoint, artifacts);
  await checkReviewed(analyst, artifacts);
  await checkOlderNote(contexts.b, analyst, endpoint, artifacts);
  const authorB = await checkFigures(contexts.b, endpoint, artifacts);
  await checkWithdrawn(authorB, artifacts);
} finally {
  for (const guard of guards) guard.assertOffline();
}
