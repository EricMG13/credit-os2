// Helpers shared by the IQ browser proofs (`iq-proof-*.mjs`): one copy of each page-reading step,
// so a proof's assertions are the same wherever they are made.
import assert from "node:assert/strict";

export const EMPTY = "No analyst has commented yet";
export const PUBLIC_TICK = "This note holds only public information";
export const NOTHING_WAITS = "No analyst input is waiting to be matched";
export const FIELD = /Analyst view/u;
export const JUNE = "30 June 2025";
export const SEPTEMBER = "30 September 2025";
export const dated = /^Analyst [AB] reviewed this run on \d{1,2} [A-Z][a-z]+ \d{4}$/u;
export const submitPath = /^\/api\/submissions\/[^/]+\/submit$/u;
export const summaryPath = /\/api\/submissions\/[^/]+\/summary$/u;
export const filing = new URL("../../proof/northbridge-filing.txt", import.meta.url);

// Headless Chromium leaves the pointer at (0,0), which hovers the navigation rail open over the
// page: park it clear of the rail before every click and capture.
export async function park(page) {
  const viewport = page.viewportSize();
  const [x, y] = viewport ? [Math.max(0, viewport.width - 2), 2] : [800, 400];
  await page.mouse.move(x, y);
  const rail = page.locator("nav.cs-rail");
  if ((await rail.count()) > 0) {
    await page.locator("nav.cs-rail[data-expanded='false']").waitFor();
  }
}

export async function capture(artifacts, page, step) {
  await park(page);
  await artifacts.capture(page, step);
}

/**
 * Brings the block into the viewport, checks that its whole bounding box is inside the area the
 * capture will cover, and captures the viewport: a block below the fold would be captured absent.
 */
export async function captureBlock(artifacts, page, block, step) {
  await block.scrollIntoViewIfNeeded();
  await park(page);
  const box = await block.boundingBox();
  const viewport = page.viewportSize();
  assert.ok(box, `${step}: the block is drawn`);
  assert.ok(
    box.x >= 0 &&
      box.y >= 0 &&
      box.x + box.width <= viewport.width &&
      box.y + box.height <= viewport.height,
    `${step}: the block is inside the captured viewport`,
  );
  await artifacts.capture(page, step);
}

export const button = (scope, name) => scope.getByRole("button", { name, exact: true });
export const item = (block, text) => block.getByRole("listitem").filter({ hasText: text });

export async function addNote(page, block, text) {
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

export const mark = (text, outline, icon) => ({ text, outline, icon });

export async function readMark(scope) {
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

export const issuer = (page, name) => page.getByRole("rowheader").filter({ hasText: name });
export const runLine = (page, date) => page.getByRole("listitem").filter({ hasText: date });

export async function expectRow(page, name, expected) {
  assert.deepEqual(await readMark(issuer(page, name)), expected, `${name}'s row`);
}

export async function expectLine(page, name, date, expected) {
  await button(page, `Show runs of ${name}`).click();
  // Anchor on the line itself so an expected `null` cannot pass because the line is not drawn.
  await runLine(page, date).waitFor();
  assert.equal(await runLine(page, date).count(), 1, `${name}, ${date}: one run line`);
  assert.deepEqual(await readMark(runLine(page, date)), expected, `${name}, ${date}`);
  await button(page, `Hide runs of ${name}`).click();
}

export async function choose(page, choice) {
  await page.getByRole("button", { name: FIELD }).click();
  await page.getByRole("option", { name: choice, exact: true }).click();
}

export async function listed(page, name, yes, view) {
  const row = issuer(page, name).first();
  await row.waitFor({ state: yes ? "visible" : "detached" });
  assert.equal(await issuer(page, name).count(), yes ? 1 : 0, `${name} under ${view}`);
}

/** The issuer is in the named choice or not; the choice is then put back to All. */
export async function inChoice(page, name, view, yes) {
  await choose(page, view);
  await listed(page, name, yes, view);
  await choose(page, "All");
  await listed(page, name, true, "All");
}

/**
 * Runs the journey, then checks every offline guard. The journey's own error is never replaced by
 * a guard error: when both fail, both are thrown together.
 */
export async function runGuarded(journey, guards) {
  let journeyError;
  let journeyFailed = false;
  try {
    await journey();
  } catch (error) {
    journeyError = error;
    journeyFailed = true;
  }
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
}
